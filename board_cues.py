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


def economy_reason(start, end, state):
    """Distinguish the opening streak from the result. No forecast from a missing end."""
    result = transition(start, end)
    if not start:
        flow = ''
    elif not result:
        flow = f'교전 전 {label(start)} 추정 · 종료 흐름은 확인되지 않았어요. '
    elif start * end < 0 and abs(start) >= 2:
        flow = f'이번 {result}로 {label(start)}{"이" if start > 0 else "가"} 끊겼을 가능성이 있어요. '
    else:
        flow = f'교전 전 {label(start)} → 종료 무렵 {label(end)} 추정. '
    hp = str(state.get('health', '')).strip()
    if state.get('healthSource') == 'partial':
        return flow + '일부 화면에서만 체력이 보였어요. 실제 남은 체력을 확인한 뒤 다음 이자와 즉시 보강할 기물을 비교하세요.'
    if state.get('healthSource') == 'combat' and re.fullmatch(r'[1-9]|1[0-9]|20', hp):
        return flow + f'교전 중 체력 {hp} 추정. 종료 체력도 낮았다면 이자보다 바로 만들 수 있는 전열 2성과 추가 투입할 탱커를 먼저 비교하세요.'
    if not result:
        return flow + '남은 체력과 대기석을 확인하세요. 레벨을 올려도 넣을 기물이 없다면 경험치 구매를 미룰 수 있어요.'
    if start >= 2 and end < 0:
        return flow + '연승 보너스를 지키려는 지출은 멈추고, 앞줄이 먼저 무너졌다면 탱커를 한 장 더 살 때 2성이 되는지 확인하세요.'
    if start <= -2 and end > 0:
        return flow + '다음 이자 구간까지 부족한 골드와 바로 투입할 기물의 가치를 비교하세요. 연패 수입은 빼고 계산하세요.'
    if end <= -2:
        return flow + '체력 여유가 적다면 핵심 기물 2성을 완성할 기회와 레벨업으로 즉시 더할 전열 한 자리를 비교하세요.'
    if end >= 2:
        return flow + '추가 기물로 특성을 바로 켜거나 앞줄을 늘릴 수 있다면 레벨업 비용과 잃는 이자를 비교하세요. 빈자리만 늘리면 전력은 그대로예요.'
    return flow + '한 판만으로 방향을 정하기는 어려워요. 대기석의 페어와 바로 투입할 기물부터 확인하세요.'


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
            value = None if capture.get('_skipStreak') else counter(image)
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


def _streak_number(text):
    match = re.fullmatch(r'([1-9])연([승패])', str(text))
    if match:
        return int(match[1]) * (1 if match[2] == '승' else -1)


def _start(group):
    """A corroborated reading on a real, correctly numbered player fight."""
    report = group.get('review')
    if (not isinstance(report, dict) or report.get('analysisProvider') not in ('cloud', 'local')
            or report.get('viewBlocked') or group.get('error') or group.get('viewBreaks') or group.get('captureGaps')
            or group.get('unreadableFrames') or group.get('reviewFailed') or group.get('captureUnavailable')
            or not re.fullmatch(r'[2-9]-[12356]', str(group.get('stage')))):
        return None
    start = _streak_number(report.get('streak'))
    if not start:
        return None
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
    # A different combat image cannot validate a post-combat selection.
    state = report.get('state')
    if ((report.get('factors') and combat_slot(group) in (None, 'last'))
            or (isinstance(state, dict) and re.fullmatch(r'[1-9]-[1-9]', str(state.get('stage')))
                and state['stage'] != group['stage'])
            or any(k != 'last' and (v.get('view') == '내 결과 화면' or
                                    str(v.get('basis')).startswith('종료 무렵 연속 기록 표시'))
                   for k,v in zip(slots,views))):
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
    if 'last' in slots and times['last'] != max(stamps):
        return None
    # In older saved reviews, a higher-priority board slot can have the
    # same timestamp as a deduplicated last image. Check actual votes only.
    if 'last' in times and 'last' not in slots:
        end = times['last']
        votes = readings if 'streakReadings' in report else slots
        if (type(end) not in (int, float) or not 0 <= end < math.inf
                or any(times[k] >= end for k in votes if k != 'last')):
            return None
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
    if not isinstance(report, dict):
        return group
    if not report.get('viewBlocked') and (report.get('analysisProvider') not in ('cloud', 'local')
                                         or not (report.get('factors') or report.get('gear'))):
        return group
    if combat_slot(group):
        gear = report.get('gear')
        if not gear or (isinstance(gear, dict) and gear.get('capture') == report['factors'][0]['captureNumber']):
            return group
        # Keep the report but ask the local reader to inspect the correct slot.
        return dict(group, review={k: v for k, v in report.items() if k != 'gear'})
    reason = '교전 근거와 저장된 시점 표시가 맞지 않아 승패와 기물 판정을 보류했습니다. 원본 캡처를 확인하세요.'
    conflict = '같은 순간의 시점이나 라운드 정보가 서로 달라 이 장면을 제외하고 승패와 기물 판정을 보류했어요.'
    if report.get('viewBlocked') and report.get('viewBlockedReason') == conflict:
        reason = conflict
    elif report.get('viewBlocked') and group.get('compactShopFrames') and not group.get('reviewFrames'):
        reason = '상점이 접혀 있어 정찰 또는 공동 선택 화면일 수 있습니다. 자동 판단을 보류했습니다.'
    factors, slots = report.get('factors'), group.get('reviewFrames')
    if (isinstance(factors, list) and factors and isinstance(factors[0], dict) and isinstance(slots, list)):
        n = factors[0].get('captureNumber')
        if type(n) is int and 1 <= n <= len(slots) and isinstance(slots[n-1], str) and slots[n-1] in conflicting_frames(group):
            reason = conflict
    # Older reviews can retain HUD values and advice even after losing their
    # combat reference. Replace both on the display copy, including stale estimates.
    economy = {key: dict.fromkeys(('benefit', 'risk', 'when'), '판단 보류')
               for key in ('save', 'reroll', 'level')}
    economy.update(best='판단 보류', reason='내 교전 화면을 확인할 수 없어 골드 운용 판단을 보류했습니다.')
    held = dict(report, viewBlocked=True, viewBlockedReason=reason, summary=reason, analysisModel='시점 확인',
                factors=[], adjustments=[], evidence=[], decks=[], unknowns=[], streak='', endStreak='',
                verdict='판단 보류', confidence='낮음', coachFocus=False,
                state=dict(stage=group.get('stage') or '미확인', health='미확인', gold='미확인', level='미확인'),
                economy=economy,
                boards={team: dict(coverage='미확인', units=[]) for team in ('own', 'opponent')})
    held.pop('gear', None)
    held.pop('streakReadings', None)
    # Keep camera flags for the timeline without replaying a rejected counter.
    if isinstance(report.get('perspectives'), list):
        held['perspectives'] = [dict(v, basis='판단 보류') for v in report['perspectives'] if isinstance(v, dict)]
    display = dict(group, review=held)
    display.pop('streakEstimate', None)
    return display


def _legacy_economy(group):
    """Replace only old automatic templates, on the read-only display copy."""
    review = group.get('review')
    if (not isinstance(review, dict) or review.get('viewBlocked')
            or review.get('analysisProvider') not in ('local', 'cloud')):
        return group
    economy = review.get('economy')
    if (not isinstance(economy, dict) or economy.get('best') != '판단 보류'
            or not str(economy.get('reason')).startswith(('연승 중입니다.', '연패 중입니다.'))):
        return group
    start = _start(group)
    end = _streak_number(review.get('endStreak'))
    if not start or transition(start, end) != review.get('verdict'):
        end = None
    elif 'streakReadings' in review and review['streakReadings'].get('last') != end:
        end = None
    state = review.get('state')
    reason = economy_reason(start, end, state if isinstance(state, dict) and start else {})
    return dict(group, review=dict(review, economy=dict(economy, reason=reason)))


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


def _observed_end(group, start):
    """A directly read end, never a verdict inferred from the next round."""
    report = group['review']
    end = _streak_number(report.get('endStreak'))
    if (not start or not end or group.get('streakEstimate') or 'last' not in group['reviewFrames']
            or report.get('verdict') not in ('승리', '패배') or transition(start, end) != report['verdict']):
        return None
    readings = report.get('streakReadings', {})
    if 'streakReadings' in report and (type(readings.get('last')) is not int or readings['last'] != end):
        return None
    return end


def _conflicting_start(group, start):
    """Retain both observations for inspection. Only rewrite automatic advice."""
    shown = dict(group, streakConflict=True)
    shown.pop('streakEstimate', None)
    report = group['review']
    economy = report.get('economy')
    state = report.get('state') if isinstance(report.get('state'), dict) else {}
    if (isinstance(economy, dict) and economy.get('best') == '판단 보류'
            and economy.get('reason') in (economy_reason(start, None, state),
                                           economy_reason(start, _streak_number(report.get('endStreak')), state))):
        reason = '직전 교전 결과와 시작 표시가 달라 연속 기록은 제외했어요. ' + economy_reason(None, None, state)
        shown['review'] = dict(report, economy=dict(economy, reason=reason))
    return shown


def for_display(match):
    """Resolve missing end readings only on the local detail response.

    Both starting streaks must already exist independently. Never chain an
    estimate, overwrite a report, or use this for training, coaching or sync.
    """
    groups = match.get('groups')
    if not isinstance(groups, list) or not all(isinstance(g, dict) and type(g.get('index')) is int
                                               and isinstance(g.get('stage'), (str, type(None))) for g in groups):
        return match
    groups = [_legacy_economy(checked_group(g)) for g in groups]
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
        if not following.get('review') or display[i].get('streakConflict'):
            continue
        report = current.get('review')
        if not isinstance(report, dict):
            continue
        start = _before_neutral(current) if bridge else _start(current)
        next_start = _start(following)
        if not start or not next_start:
            continue
        if report.get('verdict') != '판단 보류' or report.get('endStreak'):
            end = _observed_end(current, start)
            if end and end != next_start:
                display[i + (2 if bridge else 1)] = _conflicting_start(following, next_start)
            continue
        outcome = transition(start, next_start)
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
