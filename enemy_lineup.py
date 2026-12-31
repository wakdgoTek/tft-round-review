"""Confirm bare opposing units from frozen, verified combat openings.

Archived matches use casts, two nearby teammates and a fixed inventory. Fresh
reviews can also check the existing in-memory body crops. No new frame access,
item ownership changes, persistence of features, or promotion into training data.
"""
from collections import Counter

from carry_links import Fight
from lineup_review import _opening_part, fits, lane, markers
from opening_links import _mutual
from opening_mana import expected, same_point


PREFIXES = ('재대결 전열·', '재대결 후열·', '교전 전열·', '교전 후열·')
MAX_CROPS = 32


def _eligible(row, capture):
    if (capture.get('error') or capture.get('captureGaps') or capture.get('viewBreaks')
            or capture.get('reviewFailed') or capture.get('captureUnavailable')
            or capture.get('unreadableFrames')):
        return False
    # lineup_review already verifies the entire opening window. A shop view
    # in preparation, long before that window, does not invalidate combat.
    if capture.get('compactShopFrames'):
        from recordings import combat_slot
        from unit_evidence import verified_opening
        slot = combat_slot(capture, row['gear'].get('capture'))
        if not slot or not verified_opening(capture, slot):
            return False
    review = capture.get('review') or {}
    if review.get('viewBlocked') or any(
            '정찰' in (p.get('view') or '') or (p.get('visibleStage') and p['visibleStage'] != row['stage'])
            for p in review.get('perspectives', ())):
        return False
    # An estimate must not become a witness, even through exclusion.
    sources = [h.get('unitSource') or '' for h in row['gear']['holders']]
    sources += [m.get('source') or '' for k in ('bodyMatches', 'positionMatches') for m in row.get(k, ())]
    return not any(s.startswith(PREFIXES) or s.endswith('장비 착용자 교차 확인 추정') for s in sources)


def _observed(row, slot):
    marks = [m for m in row.get('bodyMatches', ()) if m['team'] == 1 and m['id'] == slot.name]
    if slot.holder or len(marks) != 1:
        return False
    m = marks[0]
    source = m.get('source') or ''
    return (_opening_part(m, row['gear']) and not slot.point.get('bannerOverlap')
            and not m.get('bannerOverlap') and not m.get('behindBanner') and not m.get('equipped')
            and '재대결' not in source and ('외형' in source or '윤곽' in source or not source)
            and same_point(m, slot.point['x'], slot.point['y'], row['gear']['aspect']))


def _pairs(a, b):
    """Match disjoint, completed, unique inventories, never their inferred owners."""
    for x in a.slots:
        need = a.gear(x)
        if (not need or x.holder.get('manualGear') or not a.unique(x, need)):
            continue
        for y in b.slots:
            if (need - b.gear(y) or y.holder.get('manualGear') or not b.unique(y, need)
                    or (x.name and y.name and x.name != y.name)
                    or not x.near(y, a.aspect) or (x.rank and y.rank and x.rank > y.rank)):
                continue
            yield x, y, need


def _linked(a, b, x, y):
    if a.step > b.step:
        a, b, x, y = b, a, y, x
    return (0 < b.step - a.step <= 7 and abs(a.aspect - b.aspect) < .01
            and abs(x.point['x'] - y.point['x']) * a.aspect < .012
            and abs(x.point['y'] - y.point['y']) < .018 and _mutual(a, b, x, y))


def _rematch(a, s, other, roster):
    """Independently positioned caster, or a stationary strip plus another build."""
    pending = a.casts - a.occupied
    only = (len(pending) == 1 and sum(not v.name and lane(v.point) == lane(s.point)
                                       for v in a.slots) == 1)
    # One empty bar is usable only with a complete, unambiguous headcount.
    # A cast alone doesn't identify the lane or prove the same enemy.
    last_slot = (only and len(a.slots) >= 4 and len(a.units) == len(a.slots)-1
                 and a.occupied == a.units.keys() and not s.hints - pending)
    for row, b in other:
        if a is b or abs(b.step - a.step) > 7:
            continue
        for uid, t in b.units.items():
            if (uid in a.occupied or not _linked(a, b, s, t) or not _observed(row, t)
                    or not fits(uid, lane(s.point), roster) or (s.hints | t.hints) - {uid}
                    or any(v is not s and uid in v.hints for v in a.slots)):
                continue
            first, last = (a, b) if a.step < b.step else (b, a)
            if (last_slot and pending == {uid} and uid in b.casts
                    and len(b.casts | b.occupied) <= len(b.slots)):
                peers = (a.units.keys() & b.units.keys()) & (a.casts & b.casts)
                fixed = [k for k in peers if _mutual(first, last, first.units[k], last.units[k])]
                if len(peers) >= 3 and len(fixed) >= 2:
                    yield uid, '남은 기물·반복 스킬·동료 배치 대조 추정'
            pairs = list(_pairs(first, last))
            for x, y, need in pairs:
                if len(need) < 2 or not _mutual(first, last, x, y):
                    continue
                if (only and pending == {uid} and uid in b.casts and x.name and x.name == y.name
                        and x.name in a.casts & b.casts and any(
                            k != x.name and _mutual(first, last, first.units[k], last.units[k])
                            for k in first.units.keys() & last.units.keys())):
                    yield uid, '스킬·동료 배치·장비 대조 추정'
                elif any(z is not x and w is not y and not need.keys() & items.keys()
                         for z, w, items in pairs):
                    yield uid, None  # Still requires visual support at this exact bar.


def _shape(pixels, bank, model):
    """Check two pre-existing shape models and sensitivity to a 3px crop error."""
    import appearance_bank as appearance
    import formation_model
    import numpy as np

    name, shape, colour, margin, _ = next(appearance.classify(bank, [appearance.features(pixels)]))
    if shape < .6 or margin < .45 or colour < .10:
        return
    scores = formation_model.scores(np.stack([formation_model.describe(pixels)]), model, 1)
    if not scores or len(scores[0]) < 2:
        return
    values = scores[0]
    if (values.get(name, 0) < .50 or values[name] - max(v for k, v in values.items() if k != name) < .08):
        return
    # A vertical offset must not expose the equipment strip to the classifier.
    visible = pixels.copy()
    visible[:23] = pixels[23]
    offsets = [appearance.features(np.roll(visible, d, axis=a)) for a in (0, 1) for d in (-3, 3)]
    if all(v[0] == name for v in appearance.classify(bank, offsets)):
        return name


def _visual(row, a, s, others, roster, observations, rematches):
    import cv2
    import appearance_bank
    import formation_model
    import local_parts

    if not hasattr(cv2, 'SIFT_create'):
        return
    textures, data, context, gauges = observations
    key, point = str(row['index']), s.point
    tiles = [p for side, x, y, p in textures.get(key, ())
             if side == 1 and same_point(point, x, y, a.aspect)]
    if len(tiles) != 1 or tiles[0].shape != (80, 76, 3):
        return
    pixels = tiles[0]
    evidence = context.get(key, {}).get((1, point['x'], point['y']))
    reading = [v for side, x, y, v in gauges.get(key, ())
               if side == 1 and same_point(point, x, y, a.aspect)]
    if len(reading) != 1:
        return
    season = (data.get('set'), data.get('dataVersion'))
    banks = appearance_bank.load(*season)
    formation = formation_model.load(*season)
    if not banks or not formation or not set(banks[1][0]) <= roster.keys():
        return
    name = _shape(pixels, banks[1], formation)
    reason = '윤곽·부분 외형 반복 확인 추정'
    if name:
        # Confirm the same champion has a visible body in another actual fight.
        if not any(b is not a and name in b.units and _observed(r, b.units[name])
                   and lane(b.units[name].point) == lane(point) for r, b in others):
            return
    elif len(rematches) == 1:
        parts = local_parts.load(*season)
        if not parts:
            return
        votes = local_parts.compare(local_parts.encode(pixels, parts), parts.vectors, parts.colours)
        scores = local_parts.maxima(parts.ids, votes)
        name = next(iter(rematches))
        if (len(scores) < 2 or scores.get(name, 0) < .45
                or scores[name] - max(v for k, v in scores.items() if k != name) < .25):
            return
        reason = '국소 외형·두 동료 장비 대조 추정'
    if (not name or (evidence and name not in evidence) or (rematches and rematches != {name})
            or not fits(name, lane(point), roster)):
        return
    fill = expected(roster[name]['stats'])
    if reading[0] is not None and fill is not None and abs(fill - reading[0]) > .11:
        return
    return name, reason


def _isolated(row, a, s):
    if s.name or s.holder or not lane(s.point) or sum(s.near(v, a.aspect) for v in a.slots) != 1:
        return False
    # A delayed appearance could be an entirely different unit moving through
    # the same hex. Never project that late evidence back to the opening.
    for marks in (row['gear']['holders'], row.get('bodyMatches', ()), row.get('positionMatches', ())):
        if any(m['team'] == 1 and m.get('frame') and same_point(s.point, m['x'], m['y'], a.aspect)
               for m in marks):
            return False
    return True


def complete(rows, roster, paused, *, captures=None, observations=None):
    """Only fill previously empty bar positions. Collect all votes before writing."""
    frozen = []
    for row in rows:
        if paused():
            return False
        if not _eligible(row, (captures or {}).get(row['index'], {})):
            continue
        gear = row['gear']
        slots = markers(dict(row, gear=dict(gear, points=list(gear['points']))), 1)
        if len(slots) == row['bars'][1]:
            frozen.append((row, Fight.read(row, slots)))

    pending, crops = [], 0
    for row, a in frozen:
        if row['stage'][0] not in '34':
            continue
        for s in a.slots:
            if paused():
                return False
            if not _isolated(row, a, s):
                continue
            votes = list(_rematch(a, s, frozen, roster))
            names = {uid for uid, _ in votes}
            reason = next((why for _, why in votes if why), None)
            if len(names) > 1:
                continue
            origin = '재대결'
            if reason:
                uid = next(iter(names))
            elif observations and not s.point.get('bannerOverlap') and crops < MAX_CROPS:
                import cv2
                crops += 1
                try:
                    match = _visual(row, a, s, frozen, roster, observations, names)
                except (cv2.error, AttributeError, IndexError, KeyError, TypeError, ValueError):
                    # A failed optional model must not discard earlier results.
                    continue
                if not match:
                    continue
                uid, reason = match
                if not names:
                    origin = '교전'
            else:
                continue
            known = [u['id'] for u in row['teams'][1]]
            if (uid in a.occupied or known.count(uid) > 1 or (1 in row.get('confirmed', ()) and uid not in known)
                    or s.hints - {uid} or any(v is not s and uid in v.hints for v in a.slots)):
                continue
            band = '전열' if lane(s.point) == 'front' else '후열'
            pending.append((row, s, uid, f'{origin} {band}·{reason}'))
    if paused():
        return False
    counts = Counter((r['index'], uid) for r, _, uid, _ in pending)
    for row, s, uid, source in pending:
        if counts[row['index'], uid] == 1:
            row.setdefault('bodyMatches', []).append(dict(
                team=1, id=uid, x=s.point['x'], y=s.point['y'], source=source, equipped=False))
    return True
