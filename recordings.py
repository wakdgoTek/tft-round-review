import base64
import contextlib
import errno
import hashlib
import json
import math
import os
import re
import shutil
import threading
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
import cloud_coach
import recognition_stats
import beta_stats
from review_archive import Archive, ARCHIVE_ERRORS
from game_lifecycle import MatchLifecycle


MATCH_ID = re.compile(r'[0-9a-f]{32}')
MAX_GROUPS = 48
MAX_IMAGE_BYTES = 5 * 1024 * 1024
FRAME_NAMES = ('first', 'planning', 'opening', 'opening-alt', 'opening-late', 'middle', 'last', 'before-bars', 'both-bars', 'combat-sample')
RECONNECT_GRACE = 20
SIGNAL_WARNING = 8
SIGNAL_REOPEN = 18
# A standalone TFT window can show the launcher before the first lobby event.
# Keep the time-based fallback when neither the log nor stage OCR is available.
STARTUP_GRACE = 45
LOW_SPACE_BYTES = 512_000_000
ANALYSIS_ERRORS = {
    401: 'OpenAI API 키가 만료되었거나 잘못되었습니다. 새 키를 입력해 주세요.',
    403: '이 OpenAI API 키에 모델 사용 권한이 없습니다.',
    404: '이 OpenAI 프로젝트에서 분석 모델을 사용할 수 없습니다.',
    429: 'OpenAI 요청이 제한됐습니다(429). 잠시 후 다시 시도하거나 분석 설정에서 로컬 AI를 선택하세요.',
}


def analysis_error(error):
    if error.code == 429:
        try:
            body = json.loads(error.read(8192))
            reason = body.get('error') if isinstance(body, dict) else None
            code = (reason.get('code') or reason.get('type')) if isinstance(reason, dict) else None
            if not code and isinstance(body, dict):
                code = body.get('code') or body.get('type')
        except (OSError, ValueError, AttributeError):
            code = None
        if code in ('insufficient_quota', 'billing_hard_limit_reached'):
            return 'OpenAI 프로젝트의 API 사용 한도가 소진되었습니다. 결제 설정과 사용 한도를 확인한 뒤 다시 시도해 주세요.'
        if code == 'rate_limit_exceeded':
            return 'OpenAI의 분당 요청 한도에 도달했습니다. 잠시 기다린 뒤 이 라운드를 다시 분석해 주세요.'
    return ANALYSIS_ERRORS.get(error.code, f'OpenAI가 분석 요청을 처리하지 못했습니다 (HTTP {error.code}).')


# Windows can deny a replacement while another thread holds the old
# file open, and a concurrent open can fail during the rename. Keep the
# lock pool bounded, and parse JSON / decode images after closing the file.
_FILE_LOCKS = tuple(threading.Lock() for _ in range(64))


def _file_lock(path):
    return _FILE_LOCKS[hash(path) % len(_FILE_LOCKS)]


def read_json(path, fallback):
    try:
        with _file_lock(path):
            text = path.read_text(encoding='utf-8')
        return json.loads(text)
    except (OSError, ValueError, RecursionError):
        return fallback


import session_store
import meta_research


def write_json(path, data):
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    if isinstance(path, session_store.Entry):
        path.store(text.encode('utf-8'))
        return
    temp = path.with_suffix('.tmp')
    with _file_lock(path):
        temp.write_text(text, encoding='utf-8')
        temp.replace(path)


def capture_failure(error):
    # Keep paths and OS exception text out of the local client response.
    if getattr(error, 'errno', None) == errno.ENOSPC or getattr(error, 'winerror', None) in (39, 112):
        return '저장 공간이 부족해 기록이 중단됐습니다. 공간을 확보하면 자동으로 다시 시도합니다.'
    if isinstance(error, PermissionError) and error.filename:
        return '기록 파일에 접근하지 못했습니다. 저장 폴더의 쓰기 권한과 파일 잠금을 확인해 주세요.'
    return 'TFT 창을 기록하지 못했습니다. Windows 화면 캡처 권한과 게임 창 상태를 확인해 주세요.'


def has_frame_content(frame):
    # An illuminated RGB pixel inside the original crop proves it is not
    # blank. Preserve the full check for dark scenes and other pixel modes.
    w, h = frame.size
    if frame.mode == 'RGB' and min(w, h) >= 4 and any(frame.getpixel((w // 2, h // 2))):
        return True
    return bool(frame.crop((w // 4, h // 4, w * 3 // 4, h * 3 // 4)).getbbox())


def now_label():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def valid_recording(match, identifier):
    """Reject damaged manifests before they can block other games in the queue."""
    return (isinstance(match, dict) and match.get('id') == identifier
            and isinstance(match.get('started'), str) and isinstance(match.get('patch'), str)
            and isinstance(match.get('groups'), list) and bool(match['groups'])
            and isinstance(match.get('analysisError', ''), str)
            and isinstance(match.get('autoPending', False), bool)
            and all(isinstance(group, dict) and type(group.get('index')) is int
                    and group['index'] > 0 and isinstance(group.get('frames'), list)
                    and all(isinstance(slot, str) for slot in group['frames'])
                    and isinstance(group.get('stage', False), (str, type(None)))
                    and isinstance(group.get('review', False), (dict, type(None)))
                    for group in match['groups']))


def _turn_pair(groups, index):
    # Preserve source order. An unknown group, duplicate or neutral stage
    # between fights must not be skipped to manufacture a reversal.
    positions = [i for i,g in enumerate(groups) if g['index'] in (index,index+1)]
    if len(positions) != 2 or positions[1] != positions[0]+1:
        return
    first, second = pair = [groups[i] for i in positions]
    stage = first['stage'] or ''
    if (first['index'] != index or not re.fullmatch(r'[2-9]-[125]', stage)
            or second['stage'] != stage[:2]+str(int(stage[2])+1)):
        return
    for g in pair:
        if (sum(row['stage'] == g['stage'] for row in groups) != 1
                or any(g.get(k) for k in ('streakEstimate','viewBreaks','captureGaps','captureUnavailable',
                                          'reviewFailed','unreadableFrames','error'))
                or not combat_slot(g)):
            return
        views = g['review'].get('perspectives')
        if (not views or len(views) != len(g['reviewFrames']) or len(views) > 5
                or any(not isinstance(v, dict) or type(v.get('number')) is not int or v['number'] != i
                       or v.get('view') == '정찰' or v.get('visibleStage') not in (None, '', g['stage'])
                       for i, v in enumerate(views, 1))):
            return
    if {g['review'].get('verdict') for g in pair} == {'승리','패배'}:
        return pair


def midgame_results(groups):
    # Count only unambiguous PvP slots, once. Do not estimate wins from streaks.
    outcomes = {}
    indices = Counter(g['index'] for g in groups if type(g.get('index')) is int)
    for group in groups:
        stage = group.get('stage') or ''
        if not re.fullmatch(r'[34]-[12356]', stage):
            continue
        report = group.get('review') or {}
        index = group.get('index')
        if (stage in outcomes or report.get('viewBlocked') or group.get('captureGaps')
                or group.get('error') or group.get('reviewFailed')
                or (index is not None and (type(index) is not int or index < 1 or indices[index] != 1))
                or group.get('captureUnavailable') or group.get('streakEstimate')
                or (report.get('analysisProvider') in ('local','cloud') and not combat_slot(group))):
            outcomes[stage] = None
        else:
            outcomes[stage] = report.get('verdict')
    return ''.join('W' if v == '승리' else 'L' if v == '패배' else '-'
                   for v in (outcomes.get(f'{s}-{n}') for s in (3,4) for n in (1,2,3,5,6)))


def summarize_match(match):
    groups = match['groups']
    return {'id': match['id'], 'started': match['started'], 'patch': match['patch'], 'rounds': len(groups),
            'midgame': midgame_results(groups),
            'captures': sum(len(group['frames']) for group in groups),
            'analyzed': sum(bool(group['review']) for group in groups),
            'identified': sum(bool(group['stage']) for group in groups),
            'autoPending': match.get('autoPending', False), 'analysisError': match.get('analysisError', ''),
            'recoveredEnd': match.get('recoveredEnd') is True}


def partial_timeline(match, directory):
    """Keep useful timing when analysis fails, never a lobby or a lone OCR hit."""
    if match.get('autoPending') or match.get('recoveredEnd'):
        return None
    starts={}
    stages=[]
    for group in match['groups']:
        stamps=group.get('captureTimes') or {}
        times=[t for slot in group['frames'] if type(t:=stamps.get(slot)) in (int,float) and math.isfinite(t)]
        if not times:
            continue
        starts[group['index']]=min(times)
        stage=group.get('stage') or ''
        if re.fullmatch('[1-9]-[1-7]',stage):
            stages.append(int(stage[0])*7+int(stage[2]))
    if len(starts)<2 or max(starts.values())-min(starts.values())<30:
        return None
    if not any(a+1==b and b>=15 for a,b in zip(stages,stages[1:])):
        # The existing result reader already verifies match time and length.
        # Use only its presence as evidence, never upload the eight players.
        boards=read_json(directory/'end-boards.json',[])
        if not isinstance(boards,list) or not any(isinstance(team,list) and team for team in boards):
            return None
    origin=min(starts.values())
    groups=[dict(g,elapsedSeconds=round(starts[g['index']]-origin)) if g['index'] in starts else g
            for g in match['groups']]
    return dict(match,partialReview=True,groups=groups)


def opposing_bar_candidate(image):
    # Pixel cues only select evidence. They cannot establish who is fighting.
    from PIL import ImageChops
    width, height = image.size
    board = image.crop((int(width * .25), int(height * .16), int(width * .76), int(height * .71)))
    board.thumbnail((800, 350))
    luma = board.convert('L').tobytes()
    red, green, blue = board.split()
    def has_bar(channel, other, top, bottom):
        contrast = ImageChops.subtract(channel, ImageChops.lighter(other, blue))
        mask = contrast.point(BAR_THRESHOLD)
        w, h = mask.size
        rows = mask.tobytes()
        for y in range(max(4, int(h * top)), min(h - 4, int(h * bottom)), 2):
            for match in BAR_RUN.finditer(rows, y * w, (y + 1) * w):
                x = (match.start() + match.end()) // 2
                if not rows[x + w] or luma[x] < 60:
                    continue
                probes = (match.start() + 2, x, match.end() - 3)
                if any(all(luma[i - a*w] < 53 and luma[i + b*w] < 53 for i in probes)
                       for a in (1, 2, 3, 4) for b in (2, 3, 4)):
                    return True
        return False
    return has_bar(red, green, 0, .64) and has_bar(green, red, .33, 1)


BAR_THRESHOLD = [0 if value < 58 else 255 for value in range(256)]
BAR_RUN = re.compile(b'(?<!\xff)\xff{8,48}(?!\xff)')


def compact_shop_button(image):
    # A collapsed shop/return control is shared by scouting and shared selection.
    # Its presence lowers evidential priority and cannot identify a player.
    width, height = image.size
    if image.mode not in ('RGB', 'RGBA') or min(width, height) < 32 or width < height * .24:
        return False
    def pixel(x, y):
        return image.getpixel((round(width / 2 + x * height), round(y * height)))[:3]
    for y in (.90, .93):
        for x in (-.08, .08):
            red, green, blue = pixel(x, y)
            if not (25 <= red <= 55 and 48 <= green <= 85 and 75 <= blue <= 113 and blue > green > red):
                return False
    for x in (-.113, .113):
        red, green, blue = pixel(x, .91)
        if not (green - red > 48 and blue - red > 64):
            return False
    return True


def temporary_frame_read_error(exc):
    # A discarded session, corrupt image, or invalid selection cannot
    # recover by reading it again. Windows sharing/lock violations can.
    return (isinstance(exc, (BlockingIOError, InterruptedError, TimeoutError))
            or isinstance(exc, OSError) and (exc.errno == errno.EBUSY
                                             or getattr(exc, 'winerror', None) in (32, 33)))


def _read_frame_jpeg(path):
    # Release the file and its lock before a single fresh open. Never repeat
    # a decoder, a recognition pass or a provider request for a read error.
    for attempt in range(2):
        try:
            with _file_lock(path), path.open('rb') as stream:
                data = stream.read(MAX_IMAGE_BYTES + 1)
            break
        except OSError as exc:
            if attempt or not temporary_frame_read_error(exc):
                raise
    if len(data) > MAX_IMAGE_BYTES or not data.endswith(b'\xff\xd9'):
        raise ValueError('Invalid capture')
    return data


def _capture_pixels(path, *, same_as=None):
    from PIL import Image
    try:
        data = _read_frame_jpeg(path)
        # Slots saved on the same tick usually contain identical JPEGs.
        # Compare the bounded bytes before spending another RGB decode.
        if same_as is not None and same_as[0] == data:
            return same_as
        with Image.open(BytesIO(data), formats=['JPEG']) as image:
            if min(image.size) < 160 or image.width > 1920 or image.height > 1080:
                return None
            image.load()
            frame = image if image.mode == 'RGB' else image.convert('RGB')
            return data, frame, compact_shop_button(frame)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def saved_compact_views(directory, group):
    # A failed legacy view check is not evidence of a clear arena. Exclude
    # the slot and let excluded_frames also suppress same-time aliases.
    limited, missing = [], []
    for slot in group['frames']:
        if slot not in FRAME_NAMES:
            continue
        check = _capture_pixels(directory / f"{group['index']}-{slot}.jpg")
        if check is None:
            missing.append(slot)
        if check is None or check[2]:
            limited.append(slot)
        del check
    if missing:
        group['unreadableFrames'] = missing
        if not set(group['frames']).difference(excluded_frames(dict(group, compactShopFrames=limited))):
            # Don't persist an all-scout verdict for an unreadable legacy
            # round. A later explicit retry can re-check the original views.
            group['captureUnavailable'] = True
            raise CaptureUnavailable('저장된 캡처의 시점을 확인하지 못했어요. 이 구간만 다시 시도해 주세요.')
    return limited


def excluded_frames(group, extra=()):
    # Two slots can refer to one screenshot. A duplicate must not sneak back
    # into an automatic review under a different name.
    times = group.get('frameTimes', {})
    blocked = set(group.get('compactShopFrames', ())).union(extra)
    stamps = {times[k] for k in blocked if k in times and type(times[k]) in (int, float)}
    return blocked | {k for k in group['frames'] if times.get(k) in stamps}


def gap_boundaries(group):
    gaps = group.get('captureGaps', [])
    if not isinstance(gaps, list) or len(gaps) > 96:
        return []
    cuts = []
    for gap in gaps:
        if (not isinstance(gap, dict) or type(gap.get('after')) not in (float, int)
                or not 0 <= gap['after'] < math.inf):
            return []
        cuts.append(gap['after'])
    return cuts


def conflicting_frames(group):
    """Review aliases for a single group. Times restart at each group_started."""
    slots = group.get('reviewFrames')
    times = group.get('frameTimes', {})
    report = group.get('review')
    views = report.get('perspectives') if isinstance(report, dict) else None
    if not isinstance(slots, list) or not isinstance(times, dict) or not isinstance(views, list):
        return set()

    def moment(name):
        t = times.get(name)
        # Missing timestamps must not group unrelated legacy slots together.
        return t if type(t) in (float, int) and 0 <= t < math.inf else name

    combat, other = set(), set()
    for view in views:
        n = view.get('number') if isinstance(view, dict) else None
        if type(n) is not int or not 1 <= n <= len(slots) or not isinstance(slots[n-1], str):
            continue
        key = moment(slots[n-1])
        if view.get('view') == '내 실제 교전':
            combat.add(key)
        elif view.get('view') in ('정찰', '내 준비 화면', '내 결과 화면'):
            other.add(key)
        stage = view.get('visibleStage')
        if (isinstance(stage, str) and re.fullmatch('[1-9]-[1-9]', stage)
                and group.get('stage') and stage != group['stage']):
            other.add(key)
    conflicts = combat & other
    if not conflicts:
        return set()
    return {name for name in FRAME_NAMES if moment(name) in conflicts}


def combat_slot(group, number=None):
    """Resolve a recorded combat reference only if all saved viewpoint flags agree."""
    report = group.get('review') or {}
    slots = group.get('reviewFrames')
    frames = group.get('frames')
    flags = group.get('compactShopFrames', [])
    missing = group.get('unreadableFrames', [])
    times = group.get('frameTimes', {})
    views = report.get('perspectives', [])
    if number is None:
        factors = report.get('factors')
        if not isinstance(factors, list) or not factors or not isinstance(factors[0], dict):
            return None
        number = factors[0].get('captureNumber')
    if (report.get('viewBlocked') or group.get('captureUnavailable') or type(number) is not int
            or not all(isinstance(names, list) and all(isinstance(k, str) for k in names)
                       for names in (slots, frames, flags, missing))
            or not isinstance(views, list) or not 1 <= number <= len(slots)
            or not isinstance(times, dict) or not all(type(t) in (float, int) and 0 <= t < math.inf
                                                       for t in times.values())):
        return None
    if group.get('captureGaps'):
        # Never revive a stored report that mixed frames across an outage.
        cuts = gap_boundaries(group)
        if (not cuts or not all(k in times for k in slots)
                or any(min(times[k] for k in slots) <= t < max(times[k] for k in slots) for t in cuts)):
            return None
    slot = slots[number-1]
    if slot not in FRAME_NAMES or slot not in frames or slot in missing or slot in excluded_frames(group):
        return None
    breaks = group.get('viewBreaks', [])
    if not isinstance(breaks, list) or times.get(slot) in breaks:
        return None
    state = report.get('state')
    if (isinstance(state, dict) and re.fullmatch(r'[1-9]-[1-9]', str(state.get('stage')))
            and state['stage'] != group.get('stage')):
        return None
    if views:
        candidates = [v for v in views if isinstance(v, dict) and type(v.get('number')) is int
                      and v['number'] == number]
        if (slot in conflicting_frames(group) or len(candidates) != 1 or candidates[0].get('view') != '내 실제 교전'
                or candidates[0].get('visibleStage') not in (None, '', group.get('stage'))):
            return None
    return slot


def unique_rounds(groups):
    """A correction refers to one frame index. OCR stages may legitimately repeat."""
    result = {}
    for group in groups:
        index = group.get('index') if isinstance(group, dict) else None
        if type(index) is int and index > 0:
            result[index] = None if index in result else group
    return {index: group for index, group in result.items() if group is not None}


def valid_opening_link(group, row):
    """Verify a declared retry against its original opening before reusing gear."""
    if (not isinstance(row, dict) or type(row.get('index', group.get('index'))) is not int
            or row.get('index', group.get('index')) != group.get('index')
            or row.get('stage', group.get('stage')) != group.get('stage')):
        return False
    if 'recoveredFrom' not in row:
        return True  # Ordinary and older boards make no cross-frame claim.
    number = row['recoveredFrom']
    gear = row.get('gear')
    if (type(number) is not int or not isinstance(gear, dict) or type(gear.get('capture')) is not int
            or not isinstance(group.get('review'), dict) or group.get('error') or group.get('reviewFailed')):
        return False
    first = combat_slot(group)
    other = combat_slot(group, gear['capture'])
    if (not first or number != group['review']['factors'][0]['captureNumber']
            or other == first or other not in ('both-bars','opening-alt','opening-late')
            or not reviewed_combat_span(group, first, other)):
        return False
    times = group.get('frameTimes', {})
    cuts = view_breaks(group) + [times.get(k) for k in group.get('compactShopFrames', ())]
    if first not in times or other not in times:
        return not cuts  # Undated legacy frames cannot rule out a known interruption.
    start, end = times[first], times[other]
    return (.25 <= round(end-start, 3) <= 4.6
            and not any(t is None or start <= t <= end for t in cuts))


def verified_opening_link(group, row):
    """Replacement requires the actual primary capture or a verified retry.

    Older rows without that proof can still open in the historical viewer.
    """
    if not valid_opening_link(group, row):
        return False
    if 'recoveredFrom' in row:
        return True
    gear = row.get('gear')
    return (isinstance(gear, dict) and type(gear.get('capture')) is int
            and bool(combat_slot(group))
            and gear['capture'] == group['review']['factors'][0]['captureNumber'])


def _restored_boards(match, stored):
    # Older boards only carried the map key. Explicit references must agree
    # with that key and the selected capture before exposing edit anchors.
    jump = isolated_jump(match['groups'])
    current = _recognition_key(match, jump)
    legacy = bool(stored.get('evidenceKey')) and stored['evidenceKey'] != current
    if legacy and (jump is None or stored['evidenceKey'] != _recognition_key(match, None)):
        return {}
    rows = stored['groups']
    verified = {}
    for index, group in unique_rounds(match['groups']).items():
        key = str(index)
        row = rows.get(key)
        if (group.get('captureUnavailable') or group.get('reviewFailed')
                or (group.get('review') or {}).get('viewBlocked')
                or not valid_opening_link(group, row)):
            continue
        gear = row.get('gear')
        # Only the isolated-jump marker was absent in this older format.
        # Neither occurrence of that stage can prove a historical link.
        if legacy and ('index' not in row or not row.get('stage') or row['stage'] == jump
                       or not combat_slot(group)
                       or not isinstance(gear, dict) or 'capture' not in gear):
            continue
        if isinstance(gear, dict) and 'capture' in gear:
            number = gear['capture']
            if type(number) is not int or not combat_slot(group, number):
                continue
        verified[key] = row
    result = dict(stored, groups=verified)
    if legacy:
        if not verified:
            return {}
        # Match the detail response without modifying the saved packet.
        result['evidenceKey'] = current
    return result


def verified_jump_detail(match, stored, original, samples=()):
    """Allow a detail/list key difference only for a proven pre-jump packet."""
    groups = match['groups']
    jump = isolated_jump(groups)
    if (not jump or not isinstance(stored, dict) or stored.get('evidenceKey') != original
            or not isinstance(stored.get('groups'), dict) or match.get('recoveredEnd')
            or match.get('archived') is not True or match.get('status') != 'complete'
            or not match.get('ended') or match.get('partialReview') or match.get('autoPending')):
        return False
    checked = _restored_boards(match, stored)
    if not checked.get('groups') or checked.get('evidenceKey') == original:
        return False
    # A partly salvageable board may still be opened, but it cannot extend
    # display during an outage. Only the ambiguous stage may be absent.
    ignored = {str(g['index']) for g in groups if g.get('stage') == jump}
    if set(stored['groups']) - set(checked['groups']) - ignored:
        return False
    for group in groups:
        report = group.get('review') or {}
        slot = combat_slot(group)
        key = str(group['index'])
        if (group.get('reviewFailed') or group.get('captureUnavailable')
                or any(p.get('view') == '정찰' for p in report.get('perspectives', ()))
                or blocked_followup(group, slot)):
            return False
        if report.get('viewBlocked'):
            # A blank placeholder has no combat information to carry over.
            # Any actual observation on a blocked round disqualifies the retry.
            boards = report.get('boards') or {}
            def placeholder(board):
                return (isinstance(board, dict) and board.get('coverage') == '미확인'
                        and board.get('units') == [] and board.get('captureNumber', 0) == 0
                        and isinstance(board.get('source', ''), str)
                        and not set(board) - {'coverage', 'units', 'source', 'captureNumber'})
            if (report.get('viewBlocked') is not True or key in stored['groups']
                    or set(boards) != {'own', 'opponent'} or not all(map(placeholder, boards.values()))
                    or any(s[0] == group['index'] for s in samples)
                    or any(report.get(field) for field in ('perspectives','factors','gear','followup'))):
                return False
            continue
        if key in stored['groups']:
            row = stored['groups'][key]
            capture = row.get('gear', {}).get('capture')
            if (not slot or type(row.get('index')) is not int or row['index'] != group['index']
                    or row.get('stage') != group['stage'] or type(capture) is not int
                    or capture != report['factors'][0]['captureNumber']):
                return False
    return True


def _check_coach_focus(groups):
    """The cloud only sees a batch of numbers. Check its pick against the full match."""
    stages = Counter(g['stage'] for g in groups)
    indices = Counter(g['index'] for g in groups)
    for group in groups:
        report = group.get('review')
        if not report or not report.get('coachFocus'):
            continue
        stage = group['stage']
        # Keep the round and its drill, including fights without a verdict.
        # Never transfer an unsafe pick to another round the coach didn't pick.
        if (not re.fullmatch(r'[2-9]-[12356]', stage or '') or stages[stage] != 1
                or indices[group['index']] != 1 or group.get('reviewFailed') or group.get('error')
                or group.get('captureGaps') or not combat_slot(group)
                or not report.get('perspectives') or any(
                    not isinstance(view, dict) or view.get('view') == '정찰'
                    or view.get('visibleStage') not in (None, '', stage)
                    for view in report['perspectives'])):
            report['coachFocus'] = False


def reviewed_combat_span(group, first, last):
    """Reject a follow-up even if the scout timestamp has a different filename."""
    times = group.get('frameTimes', {})
    slots = group.get('reviewFrames', [])
    if not isinstance(times, dict) or not isinstance(slots, list):
        return False
    if not slots:
        return True
    if not all(isinstance(k, str) for k in slots):
        return False
    a, b = times.get(first), times.get(last)
    for n, key in enumerate(slots, 1):
        t = times.get(key)
        if key not in (first, last):
            # Review order is not time order. An undated scout could be
            # anywhere in the interval, even when both endpoints are safe.
            dated = all(type(v) in (int, float) and 0 <= v < math.inf for v in (t, a, b))
            if dated and not min(a, b) <= t <= max(a, b):
                continue
            if not dated and not (group.get('review') or {}).get('perspectives'):
                return False
        if combat_slot(group, n) != key:
            return False
    return True


def blocked_followup(group, slot):
    """An older cache could include an unsafe secondary view of a safe opening."""
    times = group.get('frameTimes', {})
    if not slot or slot not in times:
        return False
    # Only names used by the opening readers can contribute another crop.
    candidates = [k for k in ('before-bars', 'both-bars', 'opening', 'opening-alt', 'opening-late', 'planning')
                  if k in times and k in group['frames'] and 0 < times[k] - times[slot] <= 4.65]
    if not candidates:
        return False
    return not reviewed_combat_span(group, slot, max(candidates, key=times.get))


def stage_ordinal(label):
    """Stage one ends at 1-4. Later stages contain seven rounds."""
    major, minor = map(int, label.split('-'))
    return (major-1)*7 + minor - (3 if major > 1 else 0)


def isolated_jump(timeline):
    """Find one unsupported future label before an OCR timeout, if any.

    Both occurrences of that label remain ineligible. Only its effect on
    the ordering of *other* fights may be removed. Never relabel a capture.
    """
    known = []
    last_index = 0
    for i, group in enumerate(timeline):
        index, stage = group.get('index'), group.get('stage')
        if type(index) is not int or index <= last_index:
            return
        last_index = index
        if stage is None:
            continue
        if not isinstance(stage, str) or not re.fullmatch('1-[1-4]|[2-9]-[1-7]', stage):
            return
        known.append((i, stage_ordinal(stage)))
    drops = [j for j in range(len(known)-1) if known[j][1] >= known[j+1][1]]
    if len(drops) != 1 or not 0 < drops[0] < len(known)-2:
        return
    j = drops[0]
    (prev, p), (i, high), (a, low), (b, following) = known[j-1:j+3]
    # A single unnumbered interval, then two consecutive labels that pick
    # up where the recorder left off. No other reversals or ties allowed.
    if (i != prev+1 or a != i+2 or b != a+1 or low-p not in (1,2)
            or following != low+1 or following >= high or timeline[i+1].get('review')):
        return
    candidate = timeline[i]
    stage = candidate['stage']
    if not re.fullmatch('[2-9]-[12356]', stage):
        return
    for g in timeline[prev:b+1]:
        if any(g.get(k) for k in ('error','captureUnavailable','reviewFailed','captureGaps',
                                 'compactShopFrames','viewBreaks','unreadableFrames')):
            return
    report = candidate.get('review') or {}
    views, slots = report.get('perspectives'), candidate.get('reviewFrames')
    if (report.get('analysisProvider') not in ('local','cloud') or report.get('verdict') != '판단 보류'
            or report.get('factors') != [] or report.get('gear') or report.get('viewBlocked')
            or report.get('streakReadings') or candidate.get('streakEstimate')
            or not isinstance(report.get('state'), dict) or report['state'].get('stage') != stage
            or not isinstance(views, list) or not isinstance(slots, list) or len(slots) != len(views)
            or len(set(slot for slot in slots if isinstance(slot, str))) != len(slots)
            or not all(slot in FRAME_NAMES and slot in candidate.get('frames', ()) for slot in slots)
            or not 2 <= len(views) <= 5 or any(
                not isinstance(v, dict) or type(v.get('number')) is not int or v['number'] != k or v.get('visibleStage')
                or v.get('view') != '판별 불가' for k, v in enumerate(views,1))):
        return
    # Require the same number to recur in order with independent combat
    # evidence. A lone jump or a second ambiguous reading stays unresolved.
    later = next((timeline[k] for k, n in known[j+3:] if n == high), None)
    if not later or later.get('error') or later.get('reviewFailed') or later.get('captureGaps'):
        return
    views = (later.get('review') or {}).get('perspectives')
    if views and combat_slot(later) and all(isinstance(v, dict) and v.get('view') != '정찰'
            and v.get('visibleStage') in (None, '', stage) for v in views):
        return stage


def recognition_key(match):
    """Version the inputs to the whole-match pass, never the advice or account."""
    return _recognition_key(match, isolated_jump(match['groups']))


def _recognition_key(match, jump):
    def entries(report, field):
        values = report.get(field)
        return (v for v in values if isinstance(v, dict)) if isinstance(values, list) else ()
    rows = []
    for group in match['groups']:
        report = group.get('review') or {}
        slot = combat_slot(group)
        rows.append([[group.get(k) for k in ('index', 'stage', 'frames', 'reviewFrames', 'frameTimes',
                                          'compactShopFrames', 'viewBreaks', 'unreadableFrames', 'captureUnavailable')],
                     [report.get(k) for k in ('analysisProvider', 'viewBlocked', 'gear')],
                     slot,
                     [f.get('captureNumber') for f in entries(report, 'factors')],
                     [[p.get('number'), p.get('view'), p.get('visibleStage')]
                      for p in entries(report, 'perspectives')]])
        # Keep old keys stable for matches recorded without interruption.
        if group.get('captureGaps'):
            rows[-1].append(group['captureGaps'])
        # Invalidate a cached secondary crop even if the primary slot is safe.
        if blocked_followup(group, slot):
            rows[-1].append('blocked-followup')
    values = [match.get(k) for k in ('started', 'ended', 'patch', 'recoveredEnd')]
    # Only a change in eligibility should invalidate cached witness links.
    # Keep existing keys stable for ordinary recordings and edits to advice.
    if jump is not None:
        values.append(['isolated-jump', jump])
    encoded = json.dumps([values, rows], sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def view_breaks(group):
    switches = [t for t in group.get('viewBreaks', ()) if type(t) in (int, float) and math.isfinite(t) and t >= 0]
    return switches + gap_boundaries(group)


class CaptureUnavailable(ValueError):
    """A single round has no readable evidence. Other rounds can proceed."""


def auto_targets(match):
    # A failed frame read is retried explicitly, never in a tight worker loop.
    return [g['index'] for g in match['groups']
            if g['stage'] and not g['review'] and not g.get('captureUnavailable') and not g.get('reviewFailed')]


def validate_report(result):
    # Reject bad model output before it can corrupt the entire match file.
    if not isinstance(result, dict) or not result:
        raise ValueError('분석 결과를 읽지 못했습니다.')
    try:
        json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')
    except (ValueError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('분석 결과를 저장할 수 없습니다.') from error


def missing_notice(match):
    count = sum(bool(g.get('captureUnavailable')) for g in match['groups'])
    failed = sum(bool(g.get('reviewFailed')) for g in match['groups'])
    reasons = []
    if count:
        reasons.append(f'캡처를 읽지 못한 {count}개 구간')
    if failed:
        reasons.append(f'복기를 만들지 못한 {failed}개 구간')
    return ' · '.join(reasons) + '이 있습니다. 해당 구간에서 다시 시도할 수 있어요.' if reasons else ''


def frame_signature(path):
    with _file_lock(path):
        info = path.stat()
    return info.st_ino, info.st_size, info.st_mtime_ns


def listed_frames(path, identifier, signature):
    # Only keep the per-match allowlist, never the reports or raw frames.
    # The signature in the cache key changes on every atomic replacement.
    record = read_json(path, None)
    if (not isinstance(record, dict) or record.get('id') != identifier
            or not isinstance(record.get('groups'), list)):
        return frozenset()
    return frozenset((g['index'], name) for g in record['groups']
                     if isinstance(g, dict) and type(g.get('index')) is int and isinstance(g.get('frames'), list)
                     for name in g['frames'] if name in FRAME_NAMES)


def frame_preview(path, signature):
    '''Decode at a reduced JPEG resolution. Do not create preview files.'''
    from PIL import Image
    try:
        data = _read_frame_jpeg(path)
        with Image.open(BytesIO(data), formats=['JPEG']) as image:
            if image.width > 1920 or image.height > 1080:
                return None
            image.draft('RGB', (320, 180))
            image.thumbnail((320, 180), Image.Resampling.BILINEAR)
            out = BytesIO()
            image.convert('RGB').save(out, 'JPEG', quality=78)
            return out.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def load_capture(path, slot, *, encoded, aliases=(), scouts=None):
    # MatchCapture writes bounded JPEGs. Decode once before assigning a
    # capture number, so a corrupt image can be replaced without shifting
    # references in the resulting report. Only the remote image API needs
    # base64. Local review and the numeric coach can reuse the loaded RGB.
    # Metadata can predate a replacement. Verify the pixels actually
    # selected for this report, including before base64 encoding.
    pixels = _capture_pixels(path)
    if pixels is None:
        return None
    data, frame, compact = pixels
    if not compact:
        for alias in aliases:
            other = _capture_pixels(alias, same_as=pixels)
            if other and other[2]:
                compact = True
                break
    if compact:
        if scouts is not None:
            scouts.add(slot)
        return None
    capture = dict(phase='미지정', slot=slot, compactShop=False)
    if encoded:
        capture['data'] = 'data:image/jpeg;base64,' + base64.b64encode(data).decode('ascii')
    else:
        capture['_frame'] = frame
    return capture


def _aliases(directory, group, slot, missing):
    """Only check alternate names for the exact exposure in this group."""
    times = group.get('frameTimes', {})
    if slot in times:
        for name in group['frames']:
            if (name != slot and name in FRAME_NAMES and name not in missing
                    and times.get(name) == times[slot]):
                yield directory / f"{group['index']}-{name}.jpg"


def earlier_frames(directory, group, selected):
    """Lazy local-only fallback, at most two additional planning images."""
    times = group.get('frameTimes', {})
    if group.get('viewBreaks') or group.get('captureGaps') or any(name not in times for name in selected):
        return
    used = {times[name] for name in selected}
    cutoff = min([24] + [times[k] for k in ('both-bars', 'opening', 'combat-sample', 'last') if k in times])
    blocked = excluded_frames(group).union(group.get('unreadableFrames', ()))
    for name in ('middle', 'first'):
        if (name not in group['frames'] or name in blocked or name not in times
                or times[name] in used or times[name] >= cutoff):
            continue
        used.add(times[name])
        capture = load_capture(directory / f"{group['index']}-{name}.jpg", name, encoded=False,
                               aliases=_aliases(directory, group, name, blocked))
        if capture:
            yield name, capture['_frame']


def review_frames(group, unavailable=()):
    chronological = ('first', 'middle', 'planning', 'opening', 'opening-alt', 'opening-late', 'combat-sample', 'last')
    times = group.get('frameTimes', {})
    prep = 'planning'
    if 'before-bars' in times and ('planning' not in times or 0 <= times['planning'] - times['before-bars'] <= 6):
        prep = 'before-bars'
    limited = excluded_frames(group).union(unavailable)
    if prep in limited:
        prep = next((name for name in ('middle', 'first', 'planning', 'before-bars')
                     if name in group['frames'] and name not in limited), prep)
    # A player can travel to the other arena a few seconds after the first bar
    # cue. Keep that transition even when several slot names hold the same image.
    priority = (prep, 'both-bars', 'opening-alt', 'combat-sample', 'last',
                'opening-late', 'planning', 'opening', 'before-bars', 'middle', 'first')
    if group.get('captureGaps'):
        # Pick the continuous interval with the strongest remaining combat
        # cue, even if an earlier preparation slot or later recap exists.
        cuts = gap_boundaries(group)
        anchors = ('both-bars', 'opening-alt', 'opening-late', 'combat-sample', 'opening', *priority)

        def interval(name):
            t = times.get(name)
            if type(t) in (int, float) and 0 <= t < math.inf:
                return sum(t > cut for cut in cuts)

        anchor = next((name for name in anchors if name in group['frames']
                       and name not in limited and interval(name) is not None), None)
        if not cuts or not anchor:
            return []
        segment = interval(anchor)
        limited.update(name for name in group['frames'] if interval(name) != segment)
    chosen = []
    used = set()
    for name in priority:
        if name in limited:
            continue
        sample = times.get(name, name)
        if name in group['frames'] and sample not in used:
            chosen.append(name)
            used.add(sample)
            if len(chosen) == 5:
                break
    return sorted(chosen, key=lambda name: times.get(name, chronological.index(name) if name in chronological else 0))


class MatchCapture:
    def __init__(self, root, patch, session=None, previous=None):
        self.id = previous['id'] if previous else uuid.uuid4().hex
        if isinstance(root, session_store.SessionRoot):
            self.directory = root.begin(self.id)
        else:
            self.directory = root / self.id
            self.directory.mkdir(parents=True, exist_ok=True)
        self.manifest = previous or {'id': self.id, 'started': now_label(), 'ended': None, 'patch': patch,
                                     'captureSession': session, 'groups': []}
        self.groups = self.manifest['groups']
        if isinstance(root, session_store.SessionRoot):
            self.manifest['inMemory'] = True
        self.group_started = self.manifest.get('roundStarted', 0.0)
        self.last_known = self.manifest.get('lastKnown', 0.0)
        self.last_sample = None
        # Wall time for event logs, monotonic time for frame intervals. A
        # deferred first/opening frame may be encoded several seconds later.
        self.clock_origin = time.time() - time.monotonic()
        self.candidate = None
        self.missing_sample = None
        self.view_changed = False
        self.previous_sample = None
        self.compact = False
        self.opening_at = None
        self.clock_seen = False

    def _group(self, stage, stamp):
        current = self.groups[-1] if self.groups else None
        if not current or current['stage'] != stage or (not stage and stamp - self.group_started >= 42):
            if len(self.groups) >= MAX_GROUPS:
                return None
            current = {'index': len(self.groups) + 1, 'stage': stage, 'frames': [],
                       'frameTimes': {}, 'review': None, 'error': ''}
            self.groups.append(current)
            self.group_started = stamp
            self.previous_sample = None
            self.compact = False
            self.opening_at = None
            self.clock_seen = False
        return current

    def _save(self, group, name, stamp, image):
        index = group['index']
        path = self.directory / f'{index}-{name}.jpg'
        if isinstance(path, session_store.Entry):
            if self.manifest.get('frameLimit'):
                return
            stream = BytesIO()
            image.save(stream, 'JPEG', quality=88)
            try:
                path.store(stream.getvalue())
            except session_store.SessionFull:
                self.manifest['frameLimit'] = True
                return
        else:
            temporary = path.with_suffix('.tmp')
            image.save(temporary, 'JPEG', quality=88)
            with _file_lock(path):
                temporary.replace(path)
        if isinstance(path, session_store.Entry):
            group.setdefault('captureTimes', {})[name] = round(self.clock_origin + stamp, 3)
        group['frameTimes'][name] = round(stamp - self.group_started, 1)
        if name not in group['frames']:
            group['frames'].append(name)
        limited = group.setdefault('compactShopFrames', [])
        if compact_shop_button(image):
            if name not in limited:
                limited.append(name)
        elif name in limited:
            limited.remove(name)

    def _observe_view(self, group, stamp, compact):
        if compact:
            self.previous_sample = None
            if not self.compact and group:
                breaks = group.setdefault('viewBreaks', [])
                if len(breaks) < 96:
                    breaks.append(round(stamp - self.group_started, 1))
                    self.view_changed = True
        self.compact = compact

    def _resolve_candidate(self):
        # A short scout switch can coincide with a provisional OCR result.
        # Assign the switch to the right interval even if no JPEG was retained.
        if self.candidate:
            group = self.groups[-1] if self.groups else None
            _, stamp, image = self.candidate
            self._observe_view(group, stamp, compact_shop_button(image))
            if self.missing_sample:
                self._observe_view(group, *self.missing_sample)
        self.candidate = self.missing_sample = None

    def signal_gap(self, previous, stamp):
        # Use actual samples, never the irregular spacing between saved JPEGs.
        if not self.groups or stamp - previous < SIGNAL_WARNING or previous < self.group_started:
            return
        self._resolve_candidate()
        self.previous_sample = None
        gaps = self.groups[-1].setdefault('captureGaps', [])
        if len(gaps) < 96:
            gaps.append({'after': round(previous - self.group_started, 1), 'seconds': round(stamp - previous, 1)})
            self.view_changed = True

    def frame(self, stage, stamp, image, remaining=None):
        if self.last_sample is None:
            # A new capture source resets Recorder.signal_received. Use the
            # previous source's last sample only for this resumed session.
            after = self.manifest.pop('resumeAfter', None)
            if (self.manifest.get('captureSession') and type(after) in (int, float)
                    and 0 <= after <= 10800 and 0 <= stamp-self.group_started <= 10800):
                self.signal_gap(self.group_started + after, stamp)
        self.last_sample = stamp
        current = self.groups[-1]['stage'] if self.groups else None
        # Two identical OCR errors can otherwise lock out real rounds for 65s.
        # Recheck a multi-round leap on the smaller HUD, only while the
        # previous stage is fresh. Never synthesize an expected round.
        if stage and current and stage != current and 0 <= stamp - self.last_known < 20:
            if stage_ordinal(stage) - stage_ordinal(current) > 1:
                import round_hud
                fallback = round_hud.stage_number(image)
                stage = fallback if fallback and 0 <= stage_ordinal(fallback)-stage_ordinal(current) <= 1 else None
                remaining = None
        # The round-HUD scroller can show past rounds while the actual game keeps moving.
        if stage and current and tuple(map(int, stage.split('-'))) < tuple(map(int, current.split('-'))):
            self._resolve_candidate()
            stage, remaining = None, None
        image.thumbnail((1920, 1080))
        if self.candidate:
            expected, first_stamp, _ = self.candidate
            age = stamp - first_stamp
            # Keep one missing reading as metadata only. Still require two
            # distinct, matching readings and never bridge a conflicting label.
            if not stage and not self.missing_sample and 0 < age <= 4:
                self.missing_sample = (stamp, compact_shop_button(image))
                return
            if (stage != expected or not 0 < age <= (6 if self.missing_sample else 8)
                    or (self.missing_sample and self.missing_sample[0] >= stamp)):
                self._resolve_candidate()
        if stage and stage != current:
            if not self.candidate:
                self.candidate = (stage, stamp, image)
                if self.view_changed:
                    self.write()
                return
            _, first_stamp, first_image = self.candidate
            group = self._group(stage, first_stamp)
            self.last_known = stamp
            if group:
                self._save(group, 'first', first_stamp, first_image)
                if self.missing_sample:
                    group['stageRechecked'] = True
            self._resolve_candidate()
        else:
            if stage:
                self.last_known = stamp
            if not stage and stamp - self.last_known > 65:
                current = None
            group = self._group(stage or current, stamp)
        if not group:
            return
        frames = group['frameTimes']
        elapsed = stamp - self.group_started
        # Six HUD pixels on the existing sample. Retain only the time of a
        # transition, even if the rolling JPEG slot is overwritten later.
        compact = compact_shop_button(image)
        self._observe_view(group, stamp, compact)
        if 'first' not in frames:
            self._save(group, 'first', stamp, image)
            self.write()
            return
        if 'opening' not in frames and elapsed >= 5 and remaining is not None and 0 <= remaining <= 70:
            if remaining > 0:
                estimate = stamp + remaining
                if not self.clock_seen or abs(self.opening_at - estimate) <= 5:
                    self.opening_at = estimate
                    self.clock_seen = True
            elif self.opening_at is not None and abs(self.opening_at - stamp) < 4:
                self.opening_at = min(self.opening_at, stamp)
        opening = self.opening_at if self.clock_seen else self.group_started + 28
        offset = stamp - opening
        extra_saved = False
        if not compact and group['stage'] and 'both-bars' not in frames and -6 <= offset <= 21:
            previous = self.previous_sample
            if opposing_bar_candidate(image):
                if previous and 0 < stamp - previous[0] <= 3:
                    self._save(group, 'before-bars', *previous)
                self._save(group, 'both-bars', stamp, image)
                self.previous_sample = None
                extra_saved = True
            else:
                self.previous_sample = stamp, image
        else:
            self.previous_sample = None
        if not compact and 'combat-sample' not in frames and 10 <= offset <= 21:
            self._save(group, 'combat-sample', stamp, image)
            extra_saved = True
        if 'opening' not in frames and -8 <= offset < -0.7:
            if elapsed - frames.get('planning', -5) >= 1.8:
                self._save(group, 'planning', stamp, image)
        elif offset >= -0.7 and 'opening' not in frames:
            self._save(group, 'opening', stamp, image)
        elif 'opening' in frames and elapsed - frames['opening'] >= 2.2 and 'opening-alt' not in frames:
            self._save(group, 'opening-alt', stamp, image)
        elif 'opening-alt' in frames and elapsed - frames['opening-alt'] >= 2.2 and 'opening-late' not in frames:
            self._save(group, 'opening-late', stamp, image)
        elif elapsed >= 14 and elapsed < 26 and 'middle' not in frames:
            self._save(group, 'middle', stamp, image)
        elif elapsed - frames.get('last', -3) >= 3 and (stage or not current or stamp - self.last_known <= 9):
            self._save(group, 'last', stamp, image)
        elif not extra_saved and not self.view_changed:
            return
        self.write()

    def finish(self, complete, auto_analyze=False):
        if not self.groups and self.candidate:
            _, stamp, image = self.candidate
            self._save(self._group(None, stamp), 'first', stamp, image)
        self._resolve_candidate()
        if not self.groups:
            return
        self.manifest['ended'] = now_label() if complete else None
        if complete:
            self.manifest.pop('resumeAfter', None)
        elif self.last_sample is not None and self.manifest.get('captureSession'):
            self.manifest['resumeAfter'] = self.last_sample - self.group_started
        self.manifest['autoPending'] = complete and auto_analyze and any(group['stage'] for group in self.groups)
        self.write()

    def write(self):
        self.manifest.update(roundStarted=self.group_started, lastKnown=self.last_known)
        write_json(self.directory / 'match.json', self.manifest)
        self.view_changed = False
        if self.manifest['ended']:
            write_json(self.directory / 'summary.json', summarize_match(self.manifest))


class Recorder:
    def __init__(self, data_dir, get_patch, analyze, credentials=None, *, volatile=False, vault_credentials=None):
        self.root = Path(data_dir) / 'recordings'
        self.vault = None
        if vault_credentials is not None:
            from cloud_archive import CloudArchive
            self.root = session_store.SessionRoot(self.root,legacy=False)
            self.archive = self.vault = CloudArchive(self,vault_credentials)
        elif volatile:
            self.root = session_store.SessionRoot(self.root)
            self.archive = Archive(data_dir)
        else:
            self.archive = None
        self.settings = Path(data_dir) / 'recorder.json'
        self.get_patch = get_patch
        self.analyze = analyze
        self.credentials = credentials
        self.lock = threading.Lock()
        self._index_lock = threading.Lock()
        self._summaries = {}
        self._frame_lock = threading.Lock()
        self._preview_lock = threading.Lock()
        self._comparison_lock = threading.Lock()
        self._listed = lru_cache(maxsize=2)(listed_frames)
        self._preview = lru_cache(maxsize=24)(frame_preview)
        self.shutdown = threading.Event()
        self.wake = threading.Event()
        saved = read_json(self.settings, {})
        saved = saved if isinstance(saved, dict) else {}
        fresh = not self.settings.exists()
        self.enabled = saved.get('enabled', fresh) is True
        self.provider = saved.get('provider', 'builtin' if fresh else 'openai')
        if self.provider not in ('builtin', 'local', 'cloud', 'openai'):
            self.provider = 'builtin'
        self.auto_analyze = saved.get('autoAnalyze', fresh) is True
        # Account builds use beta-1 diagnostics exclusively. Never promote an
        # old machine-wide opt-in to the account, or send a second counter.
        since = None if self.vault else saved.get('shareSince')
        self.share_since = since if type(since) in (float, int) and 0 < since <= time.time() else 0
        study = saved.get('studyConsentV1')
        self.study_since = study if type(study) in (float,int) and 0<study<=time.time() else 0
        self.beta_path = Path(data_dir) / 'beta-consent.json'
        # Device-wide consent cannot identify which Google account opted in.
        beta = {} if self.vault else read_json(self.beta_path, {})
        consent = beta.get('betaV1') if isinstance(beta,dict) else 0
        self.beta = beta_stats.Beta(consent if type(consent) in (float,int) and 0<consent<=time.time() else 0)
        self.study = meta_research.Study(self.root.parent.parent/'TFT'/'Saved'/'Logs')
        self.key = ''
        self.saved_key = False
        self.message = ''
        if credentials is not None:
            try:
                self.key = credentials.load()
                self.saved_key = bool(self.key)
            except (OSError, UnicodeError):
                self.message = 'Windows에 저장한 OpenAI API 키를 읽지 못했습니다.'
        self.active = False
        self.capture_error = ''
        self.low_space = False
        self.next_space_check = 0
        self.signal_since = None
        self.signal_received = False
        self.reconnecting = False
        self.current_match_id = None
        self.lifecycle = None
        self.checked_result = None
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.analysis_wake = threading.Event()
        self.analysis_worker = threading.Thread(target=self._review_queue, daemon=True)
        self.pending = {}
        self.builtin_runs = set()
        self.processing = None
        self._capture_generation = 0
        self._snapshots = {}
        self._unit_phase = None
        # One analysis worker consumes a finished review before starting
        # the next one. Persist only its local match ID and evidence version.
        self._resume_path = self.root / 'unit-resume.json'
        ticket = read_json(self._resume_path, None)
        self._unit_resume = ticket if (isinstance(ticket, list) and len(ticket) == 2
                                      and all(isinstance(v, str) for v in ticket)
                                      and MATCH_ID.fullmatch(ticket[0])
                                      and re.fullmatch('[a-f0-9]{64}', ticket[1])) else None

    def start(self):
        if self.worker.ident is None:
            if self.vault:
                threading.Thread(target=self.vault.restore,daemon=True).start()
            self.worker.start()
            self.analysis_worker.start()

    def stop(self):
        self.shutdown.set()
        if self.vault:
            self.vault.restore_stop.set()
            self.vault.cancel.set()
        self.wake.set()
        self.analysis_wake.set()
        if self.worker.ident is not None:
            self.worker.join(timeout=4)

    @property
    def local_ai(self):
        return self.provider in ('local', 'builtin')

    def get_key(self):
        return self.key or os.environ.get('OPENAI_API_KEY', '').strip()

    def _check_space(self):
        if isinstance(self.root, session_store.SessionRoot):
            return
        # Run on the existing recorder loop, never in the frame callback or
        # HTTP request. Low space is advisory and does not delete or stop anything.
        now = time.monotonic()
        if now < self.next_space_check:
            return
        self.next_space_check = now + 60
        try:
            usage = shutil.disk_usage(self.root if self.root.exists() else self.root.parent)
        except OSError:
            return
        with self.lock:
            self.low_space = usage.free < LOW_SPACE_BYTES

    def _signal(self):
        # Called under self.lock. Never persist timing or expose game state.
        if not self.active or self.signal_since is None:
            return None
        age = max(0, int(time.monotonic() - self.signal_since))
        if self.reconnecting:
            state = 'reconnecting'
        elif age >= SIGNAL_WARNING:
            state = 'stalled'
        else:
            state = 'receiving' if self.signal_received else 'waiting'
        return {'state': state, 'seconds': age, 'received': self.signal_received}

    def review_busy(self,*,include_unclaimed=True,include_upload=True):
        # Called with the recorder lock held. Include work between capture,
        # review and archive writes, even before the worker picks it up.
        if (self.processing or self._unit_resume or self.pending or self._snapshots
                or (include_upload and getattr(self.vault,'pending',None))):
            return True
        if (include_unclaimed and self.vault and isinstance(self.root,session_store.SessionRoot)
                and self.root.active and self.auto_analyze and (self.provider!='openai' or self.get_key())):
            record=read_json(self.root / self.root.active / 'match.json',{})
            return bool(valid_recording(record,self.root.active) and record.get('ended') and record.get('autoPending')
                        and (not record.get('recoveredEnd') or self.provider=='builtin'))
        return False

    def close_warning(self):
        # Never hold the recorder lock across a dialog. Analysis and the
        # second (board) upload can finish while the player reads it.
        with self.lock:
            if self.active or self.current_match_id:
                return '경기를 기록하고 있어요. 지금 종료하면 이 판의 복기가 남지 않을 수 있어요.'
            if getattr(self.vault,'pending',None):
                return '서버 저장을 확인하지 못한 복기가 한 판 있어요. 지금 종료하면 메모리에만 남은 복기와 기물 배치가 사라집니다.'
            busy = self.review_busy()
            current = self.root.active if isinstance(self.root, session_store.SessionRoot) else None
            auto = self.auto_analyze
        if not busy and current and auto:
            # A brief gap exists after the result snapshot, before the
            # analysis worker claims this job. Only inspect the RAM manifest.
            record = read_json(self.root / current / 'match.json', {})
            busy = isinstance(record, dict) and record.get('ended') and record.get('autoPending')
        if busy:
            return '복기를 처리하고 있어요. 지금 종료하면 아직 저장하지 못한 라운드나 기물 배치가 사라질 수 있어요.'
        return ''

    def overlay_signal(self):
        # Do not scan history, read credentials or block the Tk event loop.
        if not self.lock.acquire(blocking=False):
            return None
        try:
            if self.archive and self.archive.problem:
                return 'archive'
            if self.enabled and self.capture_error:
                return 'error'
            if self.active and self.enabled:
                signal = self._signal()
                if signal and signal['state'] in ('stalled', 'reconnecting'):
                    return signal['state']
                if signal and signal['received'] and self.current_match_id:
                    return 'live'
                return 'waiting'
            if self.review_busy(include_unclaimed=False):
                return 'review'
            return 'idle' if self.enabled and (not self.vault or self.vault.available) else 'off'
        finally:
            self.lock.release()

    def beta_consent(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('베타 통계 설정을 확인하세요.')
        if self.vault:
            return self.vault.beta_consent(enabled)
        with self.lock:
            since = (self.beta.since or time.time()) if enabled else 0
            self.beta_path.parent.mkdir(parents=True, exist_ok=True)
            write_json(self.beta_path, {'betaV1': since})
            self.beta.reset(since)
        return {'betaConsent': bool(since)}

    def status(self):
        with self.lock:
            return {'available': True, 'enabled': self.enabled, 'active': self.active, 'autoAnalyze': self.auto_analyze,
                    'vault': self.vault.snapshot() if self.vault else None,
                    'volatile': isinstance(self.root, session_store.SessionRoot),
                    'archiveNotice': self.archive.problem if self.archive else '',
                    'studyConsent': bool(self.study_since),
                    'betaConsent': bool(self.beta.since), 'betaNotice': self.beta.notice,
                    'studyNotice': self.study.notice if self.study_since else '',
                    'provider': self.provider, 'shareStats': bool(self.share_since),
                    'keyReady': bool(self.get_key()), 'localKey': bool(self.key), 'savedKey': self.saved_key,
                    'message': self.message, 'captureSignal': self._signal(),
                    'lowSpace': self.low_space, 'captureError': self.capture_error,
                    'unitPending': self._unit_resume[0] if self._unit_resume else None,
                    'analysis': {'match': self.processing[0], 'round': self.processing[1],
                                 'phase': self._unit_phase or 'round',
                                 'builtin': self.processing[0] in self.builtin_runs or self.provider == 'builtin'}
                                if self.processing else None,
                    'queued': list(self.pending)}

    def configure(self, enabled, auto_analyze, key, remember=False, forget=False, provider=None, share_stats=None,
                  study_consent=None):
        with self.lock:
            study = self.study_since
            if study_consent is not None:
                if type(study_consent) is not bool:
                    raise ValueError('메타 연구 참여 설정을 확인해 주세요.')
                study = (study or time.time()) if study_consent else 0
            if self.vault and share_stats is True:
                raise ValueError('보관함의 앱 개선 참여에서 익명 통계를 설정해 주세요.')
            if share_stats is not None and type(share_stats) is not bool:
                raise ValueError('통계 참여 설정을 확인해 주세요.')
            since = self.share_since
            if share_stats is not None:
                since = (since or time.time()) if share_stats else 0
            if provider not in (None, 'builtin', 'local', 'openai', 'cloud'):
                raise ValueError('분석 방식을 다시 선택해 주세요.')
            provider = provider or ('openai' if key else self.provider)
            if self.provider != provider and (self.processing or self.pending):
                raise ValueError('진행 중인 분석이 끝난 뒤 방식을 변경해 주세요.')
            if remember and not key:
                raise ValueError('저장할 OpenAI API 키를 입력해 주세요.')
            if (remember or forget) and self.credentials is None:
                raise ValueError('Windows 앱에서 API 키 저장을 사용할 수 있습니다.')
            try:
                if remember:
                    self.credentials.save(key)
                    self.saved_key = True
                elif forget:
                    self.credentials.remove()
                    self.saved_key = False
                    self.key = ''
            except OSError as error:
                raise ValueError('Windows 자격 증명 관리자에서 API 키 설정을 저장하지 못했습니다.') from error
            self.settings.parent.mkdir(parents=True, exist_ok=True)
            write_json(self.settings, {'enabled': enabled, 'autoAnalyze': auto_analyze,
                                       'provider': provider, 'shareSince': since,
                                       **({'studyConsentV1': study} if study else {})})
            if self.study_since != study:
                self.study.notice = ''
            self.study_since = study
            self.share_since = since
            self.provider = provider
            self.enabled = enabled
            if not enabled:
                self.capture_error = ''
            self.auto_analyze = auto_analyze
            if key:
                self.key = key
            self.message = ''
        self.wake.set()
        self.analysis_wake.set()
        return self.status()

    def _archive_after_round(self, match):
        # Cloud clients have one volatile session. Successful rounds are
        # committed by the whole-match board pass (including its fallback).
        if not self.vault or not any(g.get('review') for g in match['groups']):
            self._archive_review(match)

    def _archive_review(self, match, units=None, catalog=None):
        if not self.archive or not match or not match.get('inMemory') or not match.get('ended'):
            return
        try:
            if self.vault:
                # An expired token clears the frame store. Never contact /save
                # for a provisional round, including a concurrent UI /units read.
                identifier=match['id']
                if match.get('autoPending') or identifier in self.pending:
                    return
                if (self.processing and self.processing[0]==identifier and self._unit_phase!='units'
                        and any(g.get('review') for g in match['groups'])):
                    return
            summary=summarize_match(match)
            if self.vault and not summary['analyzed']:
                if not self.auto_analyze or units or self.root.active!=match['id']:
                    return
                match=partial_timeline(match,self.root/match['id'])
                if not match:
                    return
            self.archive.save(match,summary,recognition_key(match),units,catalog)
        except ARCHIVE_ERRORS:
            self.archive.problem = '복기를 보관하지 못했어요. 앱을 닫기 전 저장 공간과 권한을 확인해 주세요.'

    def _stored(self, identifier, *, boards=False, detail=False):
        if self.archive:
            try:
                if detail and self.vault:
                    return self.vault.load(identifier,detail=True)
                return self.archive.load(identifier,boards=boards)
            except ARCHIVE_ERRORS:
                self.archive.problem = '저장된 복기를 읽지 못했습니다. 기존 파일은 유지됩니다.'
        return None

    def match(self, identifier, *, detail=False):
        if self.vault and not self.vault.token:
            return None
        if not MATCH_ID.fullmatch(identifier):
            return None
        match = read_json(self.root / identifier / 'match.json', {})
        if not match and self.archive:
            return self._stored(identifier,detail=detail)
        if (not isinstance(match, dict) or match.get('id') != identifier
                or not isinstance(match.get('groups'), list) or not match['groups']):
            return None
        if match.get('ended'):
            status = 'complete'
        else:
            with self.lock:
                status = 'recording' if self.current_match_id == identifier else 'interrupted'
        return {**match, 'status': status}

    def history(self, limit=20):
        if self.vault and not self.vault.token:
            return dict(matches=[],total=0,unreadable=0)
        # Recording and review both replace match.json atomically. Keep only
        # small summaries, never frames, review bodies or volatile live status.
        with self._index_lock:
            try:
                directories = list(self.root.iterdir())
            except FileNotFoundError:
                directories = []
            except OSError:
                return dict(matches=[], total=0, unreadable=0, historyUnavailable=True)
            entries = {}
            unreadable = 0
            for directory in directories:
                identifier = directory.name
                if not MATCH_ID.fullmatch(identifier):
                    continue
                path = directory / 'match.json'
                try:
                    signature = frame_signature(path)
                except FileNotFoundError:
                    # The capture folder is created before the first frame.
                    continue
                except OSError:
                    unreadable += 1
                    continue
                cached = self._summaries.get(identifier)
                if not cached or cached[0] != signature:
                    record = read_json(path, None)
                    if not valid_recording(record, identifier):
                        unreadable += 1
                        continue
                    session = record.get('captureSession')
                    summary = summarize_match(record)
                    if record.get('ended'):
                        summary['evidenceKey'] = recognition_key(record)
                    cached = (signature, summary, bool(record.get('ended')),
                              session if isinstance(session, str) and len(session) <= 160 else None)
                entries[identifier] = cached
            self._summaries = entries
        with self.lock:
            current = self.current_match_id
        ordered = sorted(entries.values(), key=lambda entry: entry[1]['started'], reverse=True)
        rows = [{**row, 'status': 'complete' if ended else
                 'recording' if row['id'] == current else 'interrupted'}
                for _, row, ended, _ in ordered[:limit]]
        total = len(ordered)
        if self.archive:
            try:
                active = self.root.active
                saved,count = self.archive.history(limit,active if active in entries else None)
                upload = self.vault.pending if self.vault else None
                for row in rows:
                    if upload and upload.ident == row['id']:
                        row['uploadPending'] = True
                        continue
                    if row['id']==self.archive.saved:
                        if self.vault:
                            stored = self.vault.rows.get(row['id'])
                            if not stored or stored['expires'] <= time.time():
                                continue
                            if row.get('analyzed') and stored.get('evidenceKey') != row.get('evidenceKey'):
                                if stored.get('hasBoards'):
                                    row.update(previousReview=True,expires=stored['expires'])
                                continue
                            row.update(expires=stored['expires'], sampleCount=stored.get('sampleCount',0))
                            if stored.get('partialReview'):
                                row.update(partialReview=True, analysisError=stored.get('analysisError',''))
                            if stored.get('boardUnavailable'):
                                row['boardUnavailable'] = True
                        row['savedReview'] = True
                        row['hasBoards'] = self.archive.units_saved == (row['id'],row.get('evidenceKey'))
                rows = sorted(rows+saved,key=lambda row:row['started'],reverse=True)[:limit]
                total += count
            except ARCHIVE_ERRORS:
                self.archive.problem = '복기 보관함을 열 수 없어요. 기존 파일은 유지됩니다.'
                unreadable += 1
        return dict(matches=rows,total=total,unreadable=unreadable)

    def matches(self):
        return self.history()['matches']

    def turn_readings(self, identifier, index, disconnected):
        """A single bounded, read-only pass. Never fetch archived data or queue work."""
        if (not MATCH_ID.fullmatch(identifier) or type(index) is not int or index < 1
                or not self._comparison_lock.acquire(blocking=False)):
            return None
        try:
            from game_window import find_tft_window, window_session
            from hud_values import missing_in_combat
            deadline = time.monotonic() + 3
            token = self.vault.token if self.vault else None
            lifecycle = MatchLifecycle(self.root.parent.parent / 'TFT' / 'Saved' / 'Logs' / 'TFT.log')

            def idle():
                # The standalone client remains open after a match. Recheck
                # the log before returning, even inside the usual poll delay.
                if stopped():
                    return False
                window = find_tft_window()
                if window is None:
                    return not stopped()
                session = window_session(window)
                return (session and lifecycle.poll(session, force=True)[0] == 'lobby'
                        and lifecycle.lobby_phase != b'Matchmaking' and not stopped())

            def stopped():
                return (self.active or self.current_match_id or self.shutdown.is_set()
                        or (self.vault and (not token or token != self.vault.token))
                        or time.monotonic() >= deadline or disconnected())

            if not idle():
                return None
            directory = self.root / identifier
            match = read_json(directory / 'match.json', {})
            if (not valid_recording(match, identifier) or not match.get('ended') or match.get('archived')
                    or match.get('autoPending') or match.get('recoveredEnd')):
                return None
            pair = _turn_pair(match['groups'], index)
            if not pair:
                return None
            output = []
            for g in pair:
                if stopped():
                    return None
                values = missing_in_combat(g, directory, stopped)
                output.append(dict(index=g['index'], stage=g['stage'], verdict=g['review']['verdict'], values=values))
            return output if idle() else None
        except (OSError, AttributeError, TypeError, KeyError, ImportError, ValueError, RuntimeError):
            return None
        finally:
            self._comparison_lock.release()

    def image(self, identifier, group_index, name, *, preview=False):
        if self.vault and not self.vault.token:
            return None
        if (not MATCH_ID.fullmatch(identifier) or type(group_index) is not int
                or group_index < 1 or name not in FRAME_NAMES):
            return None
        directory = self.root / identifier
        manifest = directory / 'match.json'
        path = directory / f'{group_index}-{name}.jpg'
        try:
            with self._frame_lock:
                if (group_index, name) not in self._listed(manifest, identifier, frame_signature(manifest)):
                    return None
            if preview:
                # A burst of strip requests should never run ten decoders
                # at once or hold up a full-resolution board request.
                with self._preview_lock:
                    return self._preview(path, frame_signature(path))
            with _file_lock(path):
                return path.read_bytes()
        except OSError:
            return None

    def _wait(self, timeout):
        self.wake.wait(timeout)
        self.wake.clear()

    def _run(self):
        backend = None
        while not self.shutdown.is_set():
            # Retry even when TFT has exited or capture has been switched off.
            # The next SessionRoot.begin must not erase the unconfirmed game.
            if self.vault and self.vault.pending:
                self.vault.retry_if_due()
                if self.vault.pending:
                    self._wait(3)
                    continue
            if self.study_since:
                self.study.check(self)
            if not self.enabled:
                self._wait(3)
                continue
            try:
                attempt = time.time()
                self._check_space()
                if backend is None:
                    import capture_windows as backend
                    self.lifecycle = MatchLifecycle(self.root.parent.parent / 'TFT' / 'Saved' / 'Logs' / 'TFT.log')
                hwnd = backend.find_tft_window()
                if hwnd is None:
                    self._wait(3)
                    continue
                if self.vault and not self.vault.permitted():
                    self._wait(5)
                    continue
                self._capture(backend, hwnd)
                self._wait(2)
            except (ImportError, OSError, RuntimeError, ValueError, TypeError) as error:
                with self.lock:
                    self.active = False
                    self.capture_error = capture_failure(error) if self.enabled else ''
                if self.vault:
                    self.vault.incident(1 if '저장' in self.capture_error else 0)
                self.beta.schedule(self,event='storage' if '저장' in self.capture_error else 'capture',started=attempt)
                self.next_space_check = 0
                self._wait(8)

    def _start_signal(self, stamp, reader):
        # Do not move into capture between the last round, board analysis and
        # server ACK. The archive mutex comes first, outside the UI lock.
        with self.vault.mutex if self.vault else contextlib.nullcontext(), self.lock:
            if self.vault:
                if self.review_busy() or not self.vault.token or not self.vault.available:
                    self.analysis_wake.set()
                    return False
            self.active = True
            self._capture_generation += 1
            self.signal_since = stamp
            self.signal_received = self.reconnecting = False
            self.message = '' if reader.engine else 'Windows 문자 인식을 사용할 수 없어 내장 숫자 인식으로 기록합니다. 읽기 어려운 장면은 시간 구간으로 남깁니다.'
            return True

    def _capture(self, backend, hwnd):
        if self.vault and not self.vault.permitted():
            return
        stage_reader = None
        source = None
        match = None
        complete = False
        capture_started = time.time()
        try:
            session = backend.window_session(hwnd)
            phase, game_start = self.lifecycle.poll(session) if self.lifecycle else (None, None)
            # Unknown transitions can invalidate lobby safety for the updater
            # while retaining the previous game's start for result recovery.
            # That timestamp is not evidence of another game.
            if phase == 'lobby' or (phase is None and game_start):
                self._recover_result(session, game_start, getattr(self.lifecycle, 'result', None))
                return
            source = backend.WindowFrames(hwnd)
            stage_reader = backend.StageReader()
            start = time.monotonic()
            last_frame = start
            probing = bool(self.lifecycle and phase is None)
            if not probing and not self._start_signal(start, stage_reader):
                return
            while self.enabled and not self.shutdown.is_set():
                if self.vault and not self.vault.token:
                    break
                if self.lifecycle:
                    phase, observed_start = self.lifecycle.poll(session)
                    if (phase == 'lobby' or (phase is None and observed_start)
                            or (game_start and observed_start and game_start != observed_start)):
                        complete = True
                        break
                    if match and session and observed_start and not game_start:
                        # The first capture may precede the first readable log line.
                        match.manifest['captureSession'] = f'{session}/{observed_start}'
                    game_start = observed_start or game_start
                    if probing and phase == 'game':
                        if not self._start_signal(time.monotonic(), stage_reader):
                            return
                        probing = False
                self._check_space()
                sample = source.read(timeout=1)
                if sample:
                    stamp, frame = sample
                    if has_frame_content(frame):
                        last_frame = stamp
                        stage, remaining = stage_reader.read(frame)
                        if probing:
                            # Creating a capture replaces the previous in-memory match.
                            # Wait for evidence of play before touching that session.
                            if not stage and stamp - start < STARTUP_GRACE:
                                if source.closed():
                                    break
                                continue
                            if not self._start_signal(stamp, stage_reader):
                                return
                            probing = False
                        if match is None:
                            record_session = f'{session}/{game_start}' if session and game_start else session
                            previous = self._unfinished_session(record_session)
                            if isinstance(self.root, session_store.SessionRoot):
                                if previous and previous['id'] != self.root.active:
                                    previous = None
                                self._preview.cache_clear()
                                self._listed.cache_clear()
                            with self.lock:
                                if previous and (previous['id'] in self.pending or
                                                 (self.processing and self.processing[0] == previous['id'])):
                                    previous = None
                                match = MatchCapture(self.root, self.get_patch(), record_session, previous)
                                match.manifest['resumeReview'] = ('builtin' if self.auto_analyze
                                                                  and self.provider == 'builtin' else 'manual')
                                if self.vault and not previous:
                                    self.vault.start_diagnostics(match.id)
                                self.current_match_id = match.id
                        if self.signal_received:
                            match.signal_gap(self.signal_since, stamp)
                        match.frame(stage, stamp, frame, remaining)
                        with self.lock:
                            if match.manifest.get('frameLimit'):
                                self.capture_error = '한 경기의 임시 메모리 한도에 도달해 추가 캡처를 중지했어요.'
                            elif match.groups:
                                self.capture_error = ''
                            self.signal_since = stamp
                            self.signal_received = True
                            self.reconnecting = False
                # An invisible standalone window or a stalled capture also needs recovery.
                if source.closed() or time.monotonic() - last_frame >= SIGNAL_REOPEN:
                    with self.lock:
                        self.reconnecting = True
                    with contextlib.suppress(OSError, RuntimeError):
                        source.close()
                    replacement = self._reopen(backend, session)
                    if replacement is None:
                        current = backend.find_tft_window()
                        complete = self.enabled and not self.shutdown.is_set() and (
                            current is None or bool(session and backend.window_session(current) != session))
                        break
                    source = replacement
                    last_frame = time.monotonic()
        finally:
            try:
                # Persist the ending before releasing capture and OCR handles.
                if match:
                    if complete or not self.enabled:
                        match.manifest.pop('resumeReview', None)
                    match.finish(complete, self.auto_analyze)
            finally:
                if source:
                    with contextlib.suppress(OSError, RuntimeError):
                        source.close()
                if stage_reader:
                    with contextlib.suppress(OSError, RuntimeError):
                        stage_reader.close()
                with self.lock:
                    self.active = False
                    self.signal_since = None
                    self.signal_received = self.reconnecting = False
                    self.current_match_id = None
                    # Never wait on the vision lock or read TFT logs on
                    # the capture thread while the next game can start.
                    if match and complete:
                        self._snapshots[match.id] = None
                self.analysis_wake.set()
        if self.vault and complete and not probing and (not match or not match.groups):
            self.vault.incident(3)
        elif self.vault and not complete and match and self.enabled:
            self.vault.incident(2,match.id)
        if self.beta.since and complete and not probing and (not match or not match.groups):
            self.beta.schedule(self,event='no_frames',started=capture_started)
        elif self.beta.since and not complete and match and self.enabled:
            self.beta.schedule(self,event='interrupted',started=capture_started)

    def unit_review(self, identifier, snapshot_only=False):
        # Optional enrichment must never interrupt capture or the review queue.
        try:
            if self.archive and identifier!=self.root.active:
                stored = self._stored(identifier,boards=True)
                if stored is not None:
                    import lineup_review
                    if stored.get('groups'):
                        match = self.match(identifier)
                        if not match:
                            return {}
                        stored = _restored_boards(match, stored)
                        if stored.get('groups') and stored.get('lineupRevision') != lineup_review.REVISION:
                            return lineup_review.archived(match, stored)
                    return stored
            import catalog
            import unit_evidence
            data = catalog.load()
            result = unit_evidence.cached(self, identifier, data, snapshot_only)
            if self.archive and result.get('groups') and not snapshot_only:
                self._archive_review(self.match(identifier),result,data)
            result.pop('_study', None)
            if self.share_since and not snapshot_only and result.get('groups'):
                recognition_stats.schedule(self, identifier, result['groups'])
            return result
        except Exception:
            # A native vision error must not stop the capture or review worker.
            if not snapshot_only:
                with self.lock:
                    self.message = '기물 인식을 마치지 못했습니다. 저장된 라운드와 원본 캡처는 그대로 확인할 수 있어요.'
            return {}

    def _recover_result(self, session, game_start, result):
        # Only the same, still-open client and a matching explicit game result
        # can seal an interrupted recording. Never guess the end from file dates.
        if not session or not isinstance(game_start, str) or not game_start or not isinstance(result, str):
            return
        key = f'{session}/{game_start}'
        if self.checked_result == key:
            return
        match = self._unfinished_session(key)
        if not match or match.get('resumeReview') not in ('builtin', 'manual'):
            self.checked_result = key
            return
        try:
            start = datetime.strptime(game_start, '%Y.%m.%d-%H.%M.%S:%f').replace(tzinfo=timezone.utc)
            end = datetime.strptime(result, '%Y.%m.%d-%H.%M.%S:%f').replace(tzinfo=timezone.utc)
            recorded = datetime.fromisoformat(match['started'])
            if (not recorded.tzinfo or not 0 < (end-start).total_seconds() <= 10800
                    or (recorded-start).total_seconds() < -30 or recorded > end
                    or not -5 <= time.time()-end.timestamp() <= 21600):
                return
        except (ValueError, OverflowError, OSError):
            return
        identifier = match['id']
        directory = self.root / identifier
        with self.lock:
            if (not self.enabled or self.shutdown.is_set() or identifier in self.pending
                    or (self.processing and self.processing[0] == identifier)):
                return
            # A manual review could have finished while looking up the session.
            if read_json(directory / 'match.json', None) != match:
                return
            auto = (match.pop('resumeReview') == 'builtin' and self.auto_analyze
                    and self.provider == 'builtin' and bool(auto_targets(match)) and not match.get('analysisError'))
            match.pop('resumeAfter', None)
            match.update(ended=end.astimezone().isoformat(), recoveredEnd=True, autoPending=auto)
            write_json(directory / 'match.json', match)
            self.checked_result = key
            write_json(directory / 'summary.json', summarize_match(match))
        self.analysis_wake.set()

    def _unfinished_session(self, session):
        if not session:
            return None
        recent = self.matches()
        # Never resume an arbitrary fragment when two folders claim a game.
        # Retain the session key only in the private in-memory index.
        with self._index_lock:
            ids = [key for key, entry in self._summaries.items() if entry[3] == session]
        if len(ids) != 1 or not any(r['id'] == ids[0] and r['status'] == 'interrupted' for r in recent):
            return None
        match = read_json(self.root / ids[0] / 'match.json', {})
        if valid_recording(match, ids[0]) and not match.get('ended') and match.get('captureSession') == session:
            return match

    def _reopen(self, backend, session):
        deadline = time.monotonic() + RECONNECT_GRACE
        while self.enabled and not self.shutdown.is_set():
            self._wait(2)
            hwnd = backend.find_tft_window()
            if hwnd:
                if session and backend.window_session(hwnd) != session:
                    return None
                with contextlib.suppress(OSError, RuntimeError):
                    return backend.WindowFrames(hwnd)
            if time.monotonic() >= deadline:
                return None
        return None

    def queue_builtin(self, identifier):
        '''Explicit one-match local recovery, without switching the configured provider.'''
        if not MATCH_ID.fullmatch(identifier):
            raise ValueError('경기 기록을 확인해 주세요.')
        with self.lock:
            if identifier in self.pending or (self.processing and self.processing[0] == identifier):
                raise ValueError('이미 이 경기의 복기를 진행하고 있습니다.')
            directory = self.root / identifier
            match = read_json(directory / 'match.json', None)
            if (not valid_recording(match, identifier) or not match.get('ended')
                    or self.current_match_id == identifier):
                raise ValueError('기록이 끝난 경기를 선택해 주세요.')
            targets = [g['index'] for g in match['groups'] if g['stage'] and not g['review']]
            if not targets:
                raise ValueError('복기할 라운드가 없습니다.')
            # A job waiting for an API key must not later resume as a paid
            # request, even if the app closes before the first local result.
            if match.get('autoPending'):
                match['autoPending'] = False
                try:
                    write_json(directory / 'match.json', match)
                    write_json(directory / 'summary.json', summarize_match(match))
                except OSError as error:
                    raise ValueError('기록 폴더에 복기 상태를 저장하지 못했습니다. 디스크 공간을 확인해 주세요.') from error
            self.pending[identifier] = dict.fromkeys(targets, '')
            self.builtin_runs.add(identifier)
        self.analysis_wake.set()

    def queue_review(self, identifier, index, key):
        if self.provider == 'openai' and not self.get_key() and not key:
            raise ValueError('OpenAI API 키를 입력한 뒤 AI 분석을 시작해 주세요.')
        match = self.match(identifier)
        if match and match.get('archived'):
            raise ValueError('원본 사진이 없는 보관 복기는 다시 분석할 수 없습니다.')
        if not match or match['status'] == 'recording':
            raise ValueError('기록이 끝난 경기를 선택해 주세요.')
        targets = [group['index'] for group in match['groups'] if not group['review'] and
                   (group['index'] == index if index is not None else group['stage'])]
        if not targets:
            raise ValueError('분석할 라운드가 없습니다.')
        with self.lock:
            if self.current_match_id == identifier:
                raise ValueError('기록이 끝난 경기를 선택해 주세요.')
            if identifier in self.builtin_runs:
                raise ValueError('이 경기의 기본 복기가 끝난 뒤 다시 시도해 주세요.')
            queued = self.pending.setdefault(identifier, {})
            queued.update({target: key for target in targets if self.processing != (identifier, target)})
            if not queued:
                self.pending.pop(identifier, None)
        self.analysis_wake.set()

    def _set_unit_resume(self, ticket):
        # Called only by the review worker. Do not hold the capture lock
        # while writing. A stale ticket is checked against the match on read.
        with self.lock:
            self._unit_resume = ticket
        if self.vault:
            # This session never resumes across launches. In particular, do
            # not recreate a ticket after a 401 has purged the frame store.
            return
        try:
            write_json(self._resume_path, ticket)
        except OSError:
            if ticket:
                with self.lock:
                    self.message = '기물 분석 대기 상태를 저장하지 못했습니다. 앱을 닫으면 해당 경기를 다시 열어 주세요.'

    def _run_unit_task(self):
        with self.lock:
            if self.active or self.shutdown.is_set():
                return False
            identifier = next(iter(self._snapshots), None)
            snapshot = identifier is not None
            if snapshot:
                self._snapshots.pop(identifier)
            elif self._unit_resume:
                identifier, expected = self._unit_resume
            else:
                return False
            generation = self._capture_generation
            self.processing = identifier, None
            self._unit_phase = 'snapshot' if snapshot else 'units'
        result = None
        retry = False
        board_attempt = False
        try:
            if snapshot:
                self.unit_review(identifier, snapshot_only=True)
                if self.vault and self.auto_analyze:
                    finished=self.match(identifier)
                    if (finished and not finished.get('autoPending') and not finished.get('archived')
                            and not any(g.get('stage') for g in finished['groups'])):
                        self._archive_review(finished)
            else:
                match = self.match(identifier)
                if (valid_recording(match, identifier) and match['status'] == 'complete'
                        and not match.get('autoPending') and recognition_key(match) == expected):
                    board_attempt = True
                    result = self.unit_review(identifier)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # A malformed or obsolete local reference must not stall later games.
            with self.lock:
                self.message = '기물 분석을 재개하지 못했습니다. 저장된 경기를 다시 확인해 주세요.'
        finally:
            # The board pass normally saves the single completed packet.
            # A missing vision result or an exception must still preserve
            # every completed review. Do this before releasing the busy gate.
            if board_attempt and self.vault and not self.active and not self.shutdown.is_set():
                latest=self.match(identifier)
                if (latest and not latest.get('archived') and not latest.get('autoPending')
                        and recognition_key(latest)==expected):
                    self._archive_review(latest)
            with self.lock:
                # Empty results can mean either a voluntary yield or a
                # permanent miss. Never spin on a match with no usable bars.
                retry = not result and (self.active or self.shutdown.is_set()
                                        or self._capture_generation != generation)
                if snapshot and retry:
                    self._snapshots[identifier] = None
                self.processing = self._unit_phase = None
            if not snapshot and not retry:
                self._set_unit_resume(None)
                if self.beta.since:
                    self.beta.schedule(self, identifier, (result or {}).get('groups'))
            elif snapshot and not retry and self.beta.since:
                # No automatic review targets, e.g. every stage label was unreadable.
                finished = self.match(identifier)
                if finished and not finished.get('autoPending') and not any(g.get('stage') for g in finished['groups']):
                    self.beta.schedule(self, identifier)
        return True

    def _review_queue(self):
        while not self.shutdown.is_set():
            if self._run_unit_task():
                continue
            with self.lock:
                # Capture may have finished between the two lock acquisitions.
                if not self.active and (self._snapshots or self._unit_resume):
                    continue
                identifier = next(iter(self.pending), None)
                provider = 'builtin' if identifier in self.builtin_runs else self.provider
                paused = self.active and provider != 'openai'
                if identifier and not paused:
                    targets = self.pending[identifier]
                    index = next(iter(targets))
                    if provider == 'cloud':
                        batch = list(targets)
                        targets.clear()
                        key = ''
                    else:
                        key = targets.pop(index)
                    if not targets:
                        del self.pending[identifier]
                    self.processing = identifier, index
            if paused:
                self.analysis_wake.wait(3)
                self.analysis_wake.clear()
                continue
            if not identifier and self.auto_analyze and (provider != 'openai' or self.get_key()):
                identifier = next((row['id'] for row in reversed(self.matches())
                                   if row['autoPending'] and row['status'] == 'complete'
                                   and (not row.get('recoveredEnd') or provider == 'builtin')), None)
                if identifier:
                    match = self.match(identifier)
                    if not valid_recording(match, identifier) or match['status'] != 'complete':
                        self.shutdown.wait(0.1)
                        continue
                    batch = auto_targets(match)
                    index = batch[0] if batch else None
                    key = ''
                    with self.lock:
                        if (self.shutdown.is_set() or not self.auto_analyze or self.provider != provider
                                or identifier in self.pending or (self.active and provider != 'openai')
                                or not match.get('autoPending') or (match.get('recoveredEnd') and provider != 'builtin')):
                            continue
                        self.processing = identifier, index
            if not identifier:
                self.analysis_wake.wait(3)
                self.analysis_wake.clear()
                continue
            try:
                if provider == 'cloud':
                    self._cloud_batch(identifier, batch)
                else:
                    api_key = (key or self.get_key()) if provider == 'openai' else ''
                    self._review_saved(identifier, index, api_key, provider=provider)
                finished = self.match(identifier)
                if ((provider in ('cloud', 'local', 'builtin') or self.archive) and finished and not finished.get('archived') and finished['status'] == 'complete'
                        and not finished.get('autoPending') and identifier not in self.pending
                        and any(g.get('review') for g in finished['groups'])):
                    self._set_unit_resume([identifier, recognition_key(finished)])
                elif finished and finished.get('analysisError') and identifier not in self.pending:
                    if self.vault:
                        self.vault.incident(4,identifier)
                    if self.beta.since:
                        self.beta.schedule(self,identifier)
            except OSError:
                if self.vault:
                    self.vault.incident(5,identifier)
                self.beta.schedule(self,identifier,event='analysis')
                with self.lock:
                    if isinstance(self.root, session_store.SessionRoot):
                        self.message = ('다음 기록으로 넘어가 이전 경기의 분석을 저장하지 못했어요.'
                                        if self.root.active and self.root.active != identifier else
                                        '분석을 저장하지 못했어요. 앱을 닫기 전에 복기 보관함을 확인해 주세요.')
                    else:
                        self.message = '분석 진행 상황을 저장하지 못했습니다. 기록 폴더와 디스크 공간을 확인해 주세요.'
                self.shutdown.wait(3)
            finally:
                with self.lock:
                    self.processing = None
                    if identifier not in self.pending:
                        self.builtin_runs.discard(identifier)

    def _prepare_group(self, identifier, match, group, key, *, provider=None):
        provider = provider or self.provider
        directory = self.root / identifier
        group.pop('captureUnavailable', None)
        group.pop('reviewFailed', None)
        group.pop('unreadableFrames', None)
        # Reject malformed evidence metadata for this group alone. Treating
        # unknown perspective flags as empty could admit a scout screenshot.
        flags = group.get('compactShopFrames', [])
        times = group.get('frameTimes', {})
        if ((group.get('captureGaps') and not gap_boundaries(group))
                or not isinstance(flags, list) or not all(isinstance(s, str) for s in flags)
                or not isinstance(times, dict) or not all(
                    (type(t) is int or type(t) is float and math.isfinite(t)) and t >= 0 for t in times.values())):
            group['captureUnavailable'] = True
            raise CaptureUnavailable('이 구간의 캡처 시각이나 시점 표시를 읽지 못해 자동 분석을 건너뛰었습니다.')
        if 'compactShopFrames' not in group:
            group['compactShopFrames'] = saved_compact_views(directory, group)
        blocked = excluded_frames(group)
        group['compactShopFrames'] = [name for name in group['frames'] if name in blocked]
        selected = review_frames(group)
        ready, missing, scouts = {}, [], set()
        while selected:
            for name in selected:
                if name in ready:
                    continue
                path = directory / f"{group['index']}-{name}.jpg"
                frame = load_capture(path, name, encoded=provider == 'openai', scouts=scouts,
                                     aliases=_aliases(directory, group, name, missing)) if name in FRAME_NAMES else None
                if name in scouts:
                    continue
                if frame is None:
                    missing.append(name)
                else:
                    ready[name] = frame
            if all(name in ready for name in selected):
                break
            if scouts:
                # A compact shop is evidence about the camera at this time.
                # A broken JPEG only invalidates that file, not a clean copy.
                blocked = excluded_frames(group, scouts)
                group['compactShopFrames'] = [name for name in group['frames'] if name in blocked]
                scouts.clear()
            selected = review_frames(group, missing)
        if not selected and blocked and not missing:
            # A hold needs no photo upload, even with an online provider.
            report = self.analyze({'captures': [], 'recorded': True, 'local': True, 'builtin': True,
                                   'cloud': False, 'viewBlocked': True,
                                   'details': {'stage': group['stage'] or '', 'patch': match['patch']}}, '')
            return report, []
        if missing:
            group['unreadableFrames'] = missing
        if not selected:
            group['captureUnavailable'] = True
            raise CaptureUnavailable('저장된 캡처를 읽지 못했습니다. 파일을 확인한 뒤 이 구간만 다시 시도해 주세요.')
        captures = [ready[name] for name in selected]
        payload = {'captures': captures, 'recorded': True, 'local': provider in ('builtin', 'local'),
                   'cloud': provider == 'cloud', 'builtin': provider == 'builtin',
                   'details': {'stage': group['stage'] or '', 'patch': match['patch']}}
        if payload['local'] or payload['cloud']:
            # review_frames keeps the board slot when it aliases the last
            # image. Keep its markers, but do not count its final HUD as
            # independent evidence of a pre-fight streak.
            if 'last' in times:
                for capture in captures:
                    slot = capture['slot']
                    if slot != 'last' and slot in times and times[slot] >= times['last']:
                        capture['_skipStreak'] = True
            payload['_earlier'] = earlier_frames(directory, group, selected)
        result = self.analyze(payload, key)
        return result, [capture['slot'] for capture in captures]

    def _cloud_batch(self, identifier, targets):
        directory = self.root / identifier
        match = read_json(directory / 'match.json', {})
        if not valid_recording(match, identifier):
            return
        groups = [g for g in match['groups'] if not g['review'] and g['index'] in targets]
        if not groups:
            if match.get('autoPending') and not auto_targets(match):
                match['autoPending'] = False
                write_json(directory / 'match.json', match)
                write_json(directory / 'summary.json', summarize_match(match))
            return
        prepared = []
        match['analysisError'] = ''
        try:
            for group in groups:
                if self.shutdown.is_set():
                    return
                if self.active:
                    with self.lock:
                        self.pending.setdefault(identifier, {}).update(dict.fromkeys(targets, ''))
                    return
                with self.lock:
                    self.processing = identifier, group['index']
                try:
                    report, names = self._prepare_group(identifier, match, group, '')
                    validate_report(report)
                    prepared.append((group, report, names))
                except CaptureUnavailable as error:
                    group['error'] = str(error)
                except Exception:
                    # Only the local preparation failed. Do not send a partial
                    # observation or discard the rest of this batch.
                    group.update(reviewFailed=True, error='이 구간의 복기 자료를 만들지 못했습니다. 해당 구간에서 다시 시도해 주세요.')
            if prepared:
                import board_cues
                reports = cloud_coach.finish_recording(
                    [report for _,report,_ in prepared],
                    volatile_auto=bool(self.vault and match.get('inMemory') and match.get('autoPending')
                                       and self.auto_analyze and self.root.active == identifier))
                for (group, _, names), report in zip(prepared, reports):
                    # Online picks add a frame reference after the first
                    # viewpoint check. Recheck the exact selected slot.
                    checked = board_cues.checked_group(dict(group, review=report, reviewFrames=names))
                    group.update(review=checked['review'], reviewFrames=names, error='')
            _check_coach_focus(match['groups'])
        except Exception as error:
            match['analysisError'] = (str(error) if isinstance(error, (ValueError, RuntimeError))
                                      else '복기 결과를 읽지 못했어요. 다시 시도해 주세요.')
            for group, _, _ in prepared:
                group['error'] = match['analysisError']
        if match['analysisError'] or not auto_targets(match):
            match['autoPending'] = False
        match['analysisError'] = match['analysisError'] or missing_notice(match)
        write_json(directory / 'match.json', match)
        self._archive_after_round(match)
        write_json(directory / 'summary.json', summarize_match(match))

    def _review_saved(self, identifier, index, api_key, *, provider=None):
        provider = provider or self.provider
        directory = self.root / identifier
        match = read_json(directory / 'match.json', {})
        if not valid_recording(match, identifier):
            return
        group = next((group for group in match['groups'] if group['index'] == index), None)
        match['analysisError'] = ''
        if group and not group['review']:
            try:
                result, names = self._prepare_group(identifier, match, group, api_key, provider=provider)
                validate_report(result)
                group.update(review=result, reviewFrames=names, error='')
            except CaptureUnavailable as error:
                group['error'] = str(error)
            except Exception as error:
                # A single local vision error must not terminate the worker.
                # Remote/model errors still stop the batch to avoid repeated requests.
                if provider == 'builtin':
                    group.update(reviewFailed=True, error='이 구간의 기본 복기를 만들지 못했습니다. 원본 캡처를 확인한 뒤 다시 시도해 주세요.')
                elif isinstance(error, HTTPError):
                    message = analysis_error(error)
                elif isinstance(error, (URLError, TimeoutError)):
                    message = 'OpenAI에 연결하지 못했습니다. 다시 시도해 주세요.'
                else:
                    message = str(error) if isinstance(error, (ValueError, RuntimeError)) else '라운드 분석을 저장하지 못했습니다.'
                if provider != 'builtin':
                    group['error'] = match['analysisError'] = message
                    match['autoPending'] = False
                    with self.lock:
                        self.pending.pop(identifier, None)
        match['analysisError'] = match['analysisError'] or missing_notice(match)
        if not auto_targets(match):
            match['autoPending'] = False
        write_json(directory / 'match.json', match)
        if match.get('ended'):
            self._archive_after_round(match)
            write_json(directory / 'summary.json', summarize_match(match))
