"""Post-match UI cues. No player names, images or game logs leave the PC."""
import math
import re
from collections import Counter

import numpy as np
from PIL import Image

from recordings import FRAME_NAMES, combat_slot, compact_shop_button, conflicting_frames, excluded_frames


# Small binary digit shapes in the streak counter. Reject ambiguous matches.
DIGITS = (
    '01110 11011 11011 11011 11011 11011 01110',
    '00110 01110 10110 00110 00110 00110 00110',
    '01110 11011 10011 00110 01100 11000 11111',
    '11111 00011 00110 00111 00011 10011 01110',
    '00011 00111 01111 11011 11111 00011 00011',
    '11111 11000 11110 00011 00011 10011 01110',
    '01110 11000 11000 11110 11011 11011 01110',
    '11111 00011 00110 00110 01100 01100 01100',
    '01110 11011 11011 01110 11011 11011 01110',
    '01110 11011 11011 01111 00011 00011 01110',
)


def counter(image):
    w, h = image.size
    if h < 500 or w < h:
        return None
    # Offsets are proportional to viewport height, including ultrawide monitors.
    box = (round(w/2 + h*53/804), round(h*650/804), round(w/2 + h*105/804), round(h*677/804))
    patch = np.asarray(image.crop(box).resize((52, 27)), dtype=np.int16)
    red, _, blue = patch[5:22, 6:19].transpose(2, 0, 1)
    hot = ((red - blue > 68) & (red > 126)).sum()
    cold = ((blue - red > 56) & (blue > 90)).sum()
    if max(hot, cold) < 16 or min(hot, cold) > 6:
        return None
    bits = patch[:, 29:].mean(axis=2) > 150
    y, x = np.where(bits)
    if not len(y) or not 9 <= np.ptp(y) <= 14 or not 3 <= np.ptp(x) <= 10:
        return None
    glyph = bits[y.min():y.max()+1, x.min():x.max()+1]
    if glyph.shape[1] <= 6:
        digit = 1
    else:
        small = np.asarray(Image.fromarray(glyph.astype('uint8')*255).resize((5, 7), Image.Resampling.BOX)) >= 112
        scores = sorted((int((small.flatten() != np.array(list(pattern.replace(' ', '')), dtype=int)).sum()), i)
                        for i, pattern in enumerate(DIGITS) if i != 1)
        if scores[0][0] > 9 or scores[1][0] == scores[0][0]:
            return None
        digit = scores[0][1]
    return (digit if hot > cold else -digit) or None


def label(value):
    return f'{abs(value)}연{"승" if value > 0 else "패"}' if value else '미확인'


def transition(start, end):
    if not start or not end:
        return None
    if end == (start + 1 if start > 0 else 1):
        return '승리'
    if end == (start - 1 if start < 0 else -1):
        return '패배'
    return None


def markers(image, equipment=False):
    """Find red/green horizontal runs enclosed by dark health bar borders."""
    w, h = image.size
    left = max(0, int(w/2 - h*.45))
    pix = np.asarray(image.crop((left, 0, w-left, int(h*.60))), dtype=np.int16)
    red, green, blue = pix.transpose(2, 0, 1)
    dark = pix.mean(axis=2) < 48

    def find(channel, other):
        mask = (channel-other > 54) & (channel > 91) & (channel-blue > 30)
        points = []
        for y in range(max(7, int(h*(.045 if equipment else .08))), len(mask)-2, 2):
            edges = np.flatnonzero(np.diff(mask[y], prepend=False, append=False))
            for start, end in zip(edges[::2], edges[1::2]):
                if not max(10, h*.027) < end-start < h*.08:
                    continue
                x = (start+end)//2
                if not mask[y+1, x]:
                    continue
                # A player HP bar is taller than a unit's red/green stripe.
                # A reddish arena edge just under an item rack is also too tall.
                if equipment and y < h*.145:
                    tail = y + max(4, round(h * .0075))
                    head = max(0, y - round(h*.006))
                    band = mask[head:tail+1, start:end].mean(axis=1)
                    if (band >= .67).sum() >= max(5, round(h*.0075)):
                        continue
                    if any(abs(px-x-left) < h*.015 and h*.022 < y-py < h*.043
                           for px, py in points):
                        continue
                inset = (end-start)//4 if equipment else 4
                probes = [start+inset, x, end-1-inset]
                required = 2 if equipment else 3
                if not any(sum(dark[k, probes]) >= required for k in range(y-7, y)):
                    continue
                if not any(sum(dark[k, probes]) >= required for k in range(y+2, min(len(mask), y+9))):
                    continue
                if any(abs(px-x-left) < h*.04 and abs(py-y) < h*.012 for px, py in points):
                    continue
                points.append((int(x+left), y))
        return points
    return find(green, red), find(red, green)


def recover_start(readings, earlier):
    # Never break a tie with extra images. The two votes must be independent.
    before = [v for name, v in readings.items() if name != 'last']
    if len(set(before)) > 1:
        return None
    for name, image in earlier:
        value = counter(image)
        if value:
            readings[name] = value
            before.append(value)
    return before[0] if len(before) >= 2 and len(set(before)) == 1 else None


def inspect(images, captures, stage, *, readings=None):
    frames, values, candidates = [], [], []
    neutral = stage.startswith('1-') or stage.endswith(('-4', '-7'))
    for i, (image, capture) in enumerate(zip(images, captures), 1):
        slot = capture.get('slot')
        view, basis = '판별 불가', '교전 시점이나 양 진영을 확인하기 어렵습니다.'
        if capture.get('compactShop') or compact_shop_button(image):
            basis = '상점이 접혀 있어 정찰·공동 선택 가능성이 있습니다.'
        elif neutral:
            basis = '공동 선택 또는 몬스터 라운드 가능성이 있어 대인전 분석에서 제외했습니다.'
        else:
            value = counter(image)
            if value and readings is not None and slot:
                readings[slot] = value
            if slot == 'last' or capture.get('phase') == '전투 후':
                if value:
                    values.append((True, value))
                    basis = '종료 무렵 연속 기록 표시 · ' + label(value)
            else:
                if value:
                    values.append((False, value))
                own, enemy = markers(image)
                if len(own) >= 2 and len(enemy) >= 2 and capture.get('phase') != '전투 전':
                    view = '내 실제 교전'
                    basis = f'교전 후보 · 초록 막대 {len(own)}개, 빨간 막대 {len(enemy)}개'
                    candidates.append((i, own, enemy))
                elif own and not enemy:
                    view, basis = '내 준비 화면', f'초록 막대 {len(own)}개 감지 · 상대 진영 미확인'
        frames.append(dict(number=i, view=view, basis=basis, visibleStage='', beforeMovement=False))
    before = [v for last, v in values if not last]
    after = [v for last, v in values if last]
    start = before[0] if len(before) >= 2 and len(set(before)) == 1 else None
    end = after[0] if len(after) == 1 else None
    best = candidates[0] if candidates else None
    return frames, best, start, end


def _start(group):
    """A corroborated reading on a real, correctly numbered player fight."""
    report = group.get('review')
    if (not isinstance(report, dict) or report.get('analysisProvider') not in ('cloud', 'local')
            or report.get('viewBlocked') or group.get('error') or group.get('viewBreaks') or group.get('captureGaps')
            or group.get('unreadableFrames') or group.get('reviewFailed') or group.get('captureUnavailable')
            or not re.fullmatch(r'[2-9]-[12356]', str(group.get('stage')))):
        return None
    value = re.fullmatch(r'([1-9])연([승패])', str(report.get('streak')))
    if not value:
        return None
    start = int(value[1]) * (1 if value[2] == '승' else -1)
    slots, views = group.get('reviewFrames'), report.get('perspectives')
    times = group.get('frameTimes')
    if (not isinstance(slots, list) or not isinstance(views, list) or len(views) != len(slots)
            or not isinstance(times, dict) or not isinstance(group.get('frames'), list)
            or not isinstance(group.get('compactShopFrames', []), list)
            or not all(isinstance(k, str) for k in group['frames'] + group.get('compactShopFrames', []))
            or not all(isinstance(v, dict) and v.get('number') == i and v.get('view') != '정찰'
                       and v.get('visibleStage') in ('', group['stage']) for i, v in enumerate(views, 1))
            or not any(v.get('view') == '내 실제 교전' and name != 'last' for name, v in zip(slots, views))):
        return None
    readings = report.get('streakReadings', {})
    if not isinstance(readings, dict) or not all(k in ('middle', 'first') or k in slots for k in readings):
        return None
    blocked = excluded_frames(group)
    stamps = set()
    for name in slots + [k for k in readings if k not in slots]:
        if name not in FRAME_NAMES or name not in group['frames'] or name in blocked:
            return None
        stamp = times.get(name)
        if type(stamp) not in (int, float) or not 0 <= stamp < math.inf or stamp in stamps:
            return None
        stamps.add(stamp)
    if 'streakReadings' in report:
        before = [v for k, v in readings.items() if k != 'last']
        if len(before) < 2 or not all(type(v) is int and v == start for v in before):
            return None
    elif len([k for k in slots if k != 'last']) < 2:
        return None
    return start


def checked_group(group):
    """A legacy report may predate the scout flag or point at another slot."""
    report = group.get('review')
    if (not isinstance(report, dict) or report.get('analysisProvider') not in ('cloud', 'local')
            or not (report.get('factors') or report.get('gear'))):
        return group
    if combat_slot(group):
        gear = report.get('gear')
        if not gear or (isinstance(gear, dict) and gear.get('capture') == report['factors'][0]['captureNumber']):
            return group
        # Keep the report but ask the local reader to inspect the correct slot.
        return dict(group, review={k: v for k, v in report.items() if k != 'gear'})
    reason = '교전 근거와 저장된 시점 표시가 맞지 않아 승패와 기물 판정을 보류했습니다. 원본 캡처를 확인하세요.'
    factors, slots = report.get('factors'), group.get('reviewFrames')
    if (isinstance(factors, list) and factors and isinstance(factors[0], dict) and isinstance(slots, list)):
        n = factors[0].get('captureNumber')
        if type(n) is int and 1 <= n <= len(slots) and isinstance(slots[n-1], str) and slots[n-1] in conflicting_frames(group):
            reason = '같은 순간의 시점이나 라운드 정보가 서로 달라 이 장면을 제외하고 승패와 기물 판정을 보류했어요.'
    held = dict(report, viewBlocked=True, viewBlockedReason=reason, summary=reason, analysisModel='시점 확인',
                factors=[], adjustments=[], evidence=[], decks=[], unknowns=[], streak='', endStreak='',
                verdict='판단 보류', confidence='낮음', coachFocus=False,
                boards={team: dict(coverage='미확인', units=[]) for team in ('own', 'opponent')})
    held.pop('gear', None)
    held.pop('streakReadings', None)
    return dict(group, review=held)


def _before_neutral(group):
    cuts = group.get('viewBreaks')
    if not cuts:
        return _start(group)
    readings = group['review'].get('streakReadings')
    slots = group.get('reviewFrames')
    if (not isinstance(cuts,list) or not isinstance(readings,dict) or len(readings)<3
            or not isinstance(slots,list) or 'last' in slots or 'last' in readings):
        return
    value = _start(dict(group,viewBreaks=[]))
    if value and all(type(t) in (float,int) and max(group['frameTimes'][k] for k in [*slots,*readings])+2<t<math.inf
                     for t in cuts):
        return value


def for_display(match):
    """Resolve missing end readings only on the local detail response.

    Both starting streaks must already exist independently. Never chain an
    estimate, overwrite a report, or use this for training, coaching or sync.
    """
    groups = match.get('groups')
    if not isinstance(groups, list) or not all(isinstance(g, dict) and type(g.get('index')) is int
                                               and isinstance(g.get('stage'), (str, type(None))) for g in groups):
        return match
    groups = [checked_group(g) for g in groups]
    if match.get('status') != 'complete' or match.get('autoPending') or match.get('recoveredEnd'):
        return dict(match, groups=groups)
    counts = Counter(g['stage'] for g in groups if g.get('stage'))
    indexes = Counter(g['index'] for g in groups)
    display = list(groups)
    for i, (current, following) in enumerate(zip(groups, groups[1:])):
        stage, other = current.get('stage'), following.get('stage')
        if (not stage or not re.fullmatch(r'[2-9]-[12356]', stage) or other != stage[:2] + str(int(stage[2]) + 1)
                or following['index'] != current['index'] + 1 or counts[stage] != 1 or counts[other] != 1
                or indexes[current['index']] != 1 or indexes[following['index']] != 1):
            continue
        bridge = stage[-1] in '36'
        if bridge:
            neutral = following.get('review')
            if (i+2>=len(groups) or not isinstance(neutral,dict) or neutral.get('factors') or neutral.get('gear')
                    or neutral.get('verdict')!='판단 보류' or following.get('error') or following.get('captureGaps')
                    or following.get('captureUnavailable') or following.get('reviewFailed')):
                continue
            following = groups[i+2]
            other = stage[:2]+'5' if stage[-1]=='3' else str(int(stage[0])+1)+'-1'
            if (following['index']!=current['index']+2 or following.get('stage')!=other
                    or counts[other]!=1 or indexes[following['index']]!=1):
                continue
        if not following.get('review'):
            continue
        report = current.get('review')
        if not isinstance(report, dict) or report.get('verdict') != '판단 보류' or report.get('endStreak'):
            continue
        outcome = transition(_before_neutral(current) if bridge else _start(current), _start(following))
        if not outcome:
            continue
        # Legacy local reviews predate the structured per-slot readings.
        # An unchanged or contradictory end mark is not a missing mark.
        if ('last' in report.get('streakReadings', {}) or
                any(str(p.get('basis')).startswith('종료 무렵 연속 기록 표시') for p in report['perspectives'])):
            continue
        display[i] = dict(current, streakEstimate=dict(verdict=outcome, stage=other, index=following['index'],
                                                       streak=following['review']['streak']))
    return dict(match, groups=display)
