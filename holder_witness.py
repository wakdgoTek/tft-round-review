"""Cross-check opposing item wearers independently of the combat log.

A repeated icon alone is not a player identifier. Match two independent,
disjoint builds to directly observed wearers in the same later opening.
Only return votes. The caller resolves collisions before assigning names.
"""
from collections import Counter
from itertools import combinations

from lineup_review import GLOVES, _direct_score, _opening_part, fits, items_of, lane


SUFFIX = ' 장비 착용자 교차 확인 추정'
# Exclude historical rematch guesses and final inventory alignment. No
# appearance inferred here may serve as a witness for a later proposal.
_DIRECT = {'기물 외형 추정', '외형·시작 마나 대조', '상대 외형 AI 추정', '장비 착용자 AI 추정'}


def _rack(slot, minimum):
    if (slot.direct_score < minimum or len(slot.items) > 3
            or any('Component_' in k for k in slot.items)):
        return Counter()
    return Counter(slot.items)


def _partial(slot, gear, minimum):
    """Recheck only the visible icons, leaving the original strip intact for ties."""
    holder = slot.holder
    if not holder or slot.name or holder.get('unitId') or holder.get('unitSource'):
        return ()
    strip = holder.get('items', ())
    if (len(strip) not in (2, 3)
            or any(m.get('fromResult') or m['id'] in GLOVES for m in strip)):
        return ()
    seen = [m for m in strip if not m.get('recovered')]
    if len(strip) - len(seen) != 1:
        return ()
    visible = dict(holder, items=seen)
    ids = items_of(visible)
    if (len(set(ids)) != len(seen) or any('Component_' in k for k in ids)
            or _direct_score(visible, gear) < minimum):
        return ()
    return seen


def _observed(slot, gear):
    """An incomplete rack can be checked twice later.

    Never reinstate a suppressed name or count a reconstructed icon.
    Only the two visible items can support the double-match check.
    """
    if slot.items:
        return _rack(slot, .76)
    if slot.rank not in (2, 3):
        return Counter()
    seen = _partial(slot, gear, .76)
    if len(seen) != 2 or not any(m['similarity'] >= .9 for m in seen):
        return Counter()
    return Counter(m['id'] for m in seen)


def _portrait_score(mark, minimum):
    score = mark.get('similarity')
    return type(score) in (float, int) and minimum <= score <= 1


def _direct(row, fight, slot, roster):
    uid = slot.name
    if (not uid or fight.units.get(uid) is not slot or not slot.holder
            or slot.holder.get('unitId') != uid or slot.holder.get('unitSource') not in _DIRECT
            or not fits(uid, lane(slot.point), roster) or slot.hints - {uid}
            or sum(u['id'] == uid for u in row['teams'][1]) > 1):
        return False
    # A holder without the corresponding opening portrait is not an
    # independent reference (for instance an edited or delayed reading).
    marks = [m for m in row.get('bodyMatches', ()) if m['team'] == 1 and m['id'] == uid]
    if len(marks) != 1:
        return False
    mark = marks[0]
    return (_opening_part(mark, row['gear']) and not mark.get('behindBanner') and mark.get('equipped')
            and mark.get('source', slot.holder['unitSource']) == slot.holder['unitSource']
            and _portrait_score(mark, .35)
            and abs(mark['x'] - slot.point['x']) * fight.aspect < .006
            and abs(mark['y'] - slot.point['y']) < .006)


def _score(row, slot):
    return next(m['similarity'] for m in row['bodyMatches'] if m['team'] == 1 and m['id'] == slot.name)


def _intact(row, fight):
    """An orphan strip or missing opening bar could hide another owner."""
    bars = row.get('bars') or ()
    holders = (h for h in row['gear']['holders'] if h['team'] == 1 and not h.get('frame'))
    return (len(bars) == 2 and bars[1] == len(fight.slots)
            and sum(1 for _ in holders) == sum(s.holder is not None for s in fight.slots))


def _recorded(slot):
    return Counter(m['id'] for m in (slot.holder or {}).get('items', ()))


def _match(a, b, s, need):
    # A conflicting wearer can veto a match even if the icons cannot support it.
    targets = [t for t in b.units.values() if t.holder and t.holder.get('unitSource') in _DIRECT
               and not need - _recorded(t)]
    if len(targets) != 1:
        return
    t = targets[0]
    if (not b.unique(t, need) or lane(s.point) != lane(t.point)
            or s.hints - {t.name} or s.name not in (None, t.name)
            or (s.rank and t.rank and s.rank > t.rank)
            or (not s.name and t.name in a.occupied)
            or any(x is not s and t.name in x.hints for x in a.slots)):
        return
    return t


def _isolated(a, b, s, t):
    return (s.near(t, a.aspect)
            and sum(s.near(x, a.aspect) for x in b.slots) == 1
            and sum(t.near(x, a.aspect) for x in a.slots) == 1)


def _fixed(a, b, s, t):
    # Strictly inside one cell and no second bar near either endpoint.
    if (not s.items or abs(s.point['x'] - t.point['x']) * a.aspect >= .012
            or abs(s.point['y'] - t.point['y']) >= .016 or not _isolated(a, b, s, t)):
        return False
    if len(s.items) == 1:
        return bool(s.rank == t.rank and s.rank in (2, 3) and _rack(s, .9) and _rack(t, .9))
    return bool(len(set(s.items)) >= 2 and _rack(s, .85) and _rack(t, .85))


def _shifted(a, s, t):
    # Allow a ranked unit to move a column within the same line.
    return (len(set(t.items)) == 3
            and s.rank == t.rank and s.rank in (2, 3)
            and abs(s.point['x'] - t.point['x']) * a.aspect < .14
            and abs(s.point['y'] - t.point['y']) < .03)


def _pair(rows, fights, refs, i, first, one, second, two):
    a = fights[i]
    if (one.keys() & two.keys() or len(one) + len(two) < 3
            or not a.unique(first, one) or not a.unique(second, two)):
        return
    witnesses = []
    uncertain = set()
    for j in range(i+1, len(fights)):
        b = fights[j]
        if b.step - a.step > 7:
            break
        if not refs[j] or abs(a.aspect-b.aspect) > .01:
            continue
        x = _match(a, b, first, one)
        y = _match(a, b, second, two)
        if not x or not y or x is y or set(x.items).intersection(y.items):
            continue
        known = [u['id'] for u in rows[i]['teams'][1]]
        if (any(known.count(k) > 1 for k in (x.name, y.name))
                or (1 in rows[i].get('confirmed', ()) and {x.name, y.name} - set(known))):
            continue
        if x not in refs[j] or y not in refs[j] or not _rack(x, .8) or not _rack(y, .8):
            uncertain.add((x.name, y.name))
            continue
        links = ((first, x), (second, y))
        if (all(_fixed(a, b, s, t) and _score(rows[j], t) >= .7 for s, t in links)
                and any(s.rank == t.rank and s.rank in (2, 3) for s, t in links)):
            witnesses.append((j, x, y, True))
        elif (len(one) >= 2 and len(two) >= 2 and any(
                _shifted(a, s, t) and len(set(w.items)) == 3 and _isolated(a, b, v, w) and _rack(v, .85)
                for (s, t), (v, w) in (links, links[::-1]))):
            witnesses.append((j, x, y, False))
    if not witnesses or len(uncertain | {(x.name, y.name) for _, x, y, _ in witnesses}) != 1:
        return
    # A shifted or imperfectly read rack must agree with *two* later
    # openings, including the stationary partner.
    if not any(fixed for _, _, _, fixed in witnesses):
        if len(witnesses) < 2:
            return
        for side in (1, 2):
            owners = [record[side] for record in witnesses]
            ranks = [s.rank for s in owners if s.rank]
            if (len({s.items for s in owners}) != 1 or sorted(ranks) != ranks
                    or max(_score(rows[r[0]], r[side]) for r in witnesses) < .6):
                return
    _, x, y, _ = witnesses[0]
    source = '·'.join(rows[j]['stage'] for j, *_ in witnesses[:2]) + SUFFIX
    for slot, uid in ((first, x.name), (second, y.name)):
        if not slot.name:
            yield i, slot, uid, source


def _clear_followup(group, row, mark):
    from recordings import combat_slot, reviewed_combat_span
    frame = mark['frame']
    if (not group or group.get('viewBreaks') or group.get('captureGaps')
            or frame not in ('before-bars', 'both-bars', 'opening', 'opening-alt', 'opening-late')
            or (mark.get('capture') is not None and combat_slot(group, mark['capture']) != frame)
            or frame not in group.get('frames', ())):
        return False
    start = combat_slot(group, row['gear']['capture'])
    times = group.get('frameTimes', {})
    if not start or start not in times or frame not in times or not 0 < times[frame]-times[start] <= 3.5:
        return False
    end = min((k for k in group.get('reviewFrames', ()) if k in times and times[k] >= times[frame]),
              key=times.get, default=None)
    return (end is not None and times[end]-times[frame] <= 3.5 and reviewed_combat_span(group, start, end)
            and not any(k not in times or times[start] <= times[k] <= times[end]
                        for field in ('compactShopFrames', 'unreadableFrames') for k in group.get(field, ())))


def _late_portrait(rows, fights, refs, i, group):
    """Link a stationary portrait to a partly obscured opening item strip.

    Require a second, independent opening portrait on the same gear.
    Reconstructed icons never count, even when they agree.
    """
    from opening_links import STATIONARY
    row, a = rows[i], fights[i]
    marks = [m for m in row.get('bodyMatches', ()) if m['team'] == 1]
    for mark in marks:
        uid = mark['id']
        if (not mark.get('frame') or mark.get('equipped') or mark.get('behindBanner')
                or not _portrait_score(mark, .7) or sum(m['id'] == uid for m in marks) != 1
                or any(m['team'] == 1 and m['id'] == uid for m in row.get('positionMatches', ()))
                or any(h['team'] == 1 and h.get('unitId') == uid for h in row['gear']['holders'])
                or not any(u['id'] == uid and u.get('source') == '배너 후 외형 추정' for u in row['teams'][1])
                or not _clear_followup(group, row, mark)):
            continue
        near = [s for s in a.slots if abs(s.point['x']-mark['x'])*a.aspect < .022
                and abs(s.point['y']-mark['y']) < .031]
        if len(near) != 1:
            continue
        s = near[0]
        if (s.hints - {uid} or any(t is not s and uid in t.hints for t in a.slots)
                or lane(s.point) != 'rear' or abs(s.point['x']-.5)*a.aspect <= .21
                or abs(s.point['x']-mark['x'])*a.aspect >= .004 or abs(s.point['y']-mark['y']) >= .01):
            continue
        need = Counter(m['id'] for m in _partial(s, row['gear'], .85))
        if not need or not a.unique(s, need):
            continue
        # One shared icon additionally requires a ranked unit and a
        # portrait at the same bar within the last stage (5 PvP slots).
        owners = set()
        for j, b in enumerate(fights):
            if not 0 < abs(b.step-a.step) <= 7 or abs(a.aspect-b.aspect) > .01:
                continue
            for t in refs[j]:
                if (need - b.gear(t) or not b.unique(t, need) or not _isolated(a, b, s, t)
                        or lane(t.point) != 'rear' or _score(rows[j], t) < .55
                        or abs(s.point['x']-t.point['x'])*a.aspect >= .012
                        or abs(s.point['y']-t.point['y']) >= .016
                        or (s.rank and t.rank and (s.rank-t.rank)*(i-j) < 0)):
                    continue
                if len(need) == 1 and (j > i or a.step-b.step > 5 or s.rank not in (2, 3) or need != b.gear(t)
                                       or abs(mark['x']-t.point['x'])*a.aspect >= .004
                                       or abs(mark['y']-t.point['y']) >= .006):
                    continue
                owners.add(t.name)
        if owners == {uid}:
            yield i, s, uid, STATIONARY


def _caster_builds(rows, fights, i, roster):
    """A spell pins the name to this fight. Another fight pins it to a build.

    Require two distinct retained items, a unique same-position match and
    separate team evidence. Never propagate previous rematch predictions.
    """
    a = fights[i]
    if rows[i]['stage'][0] not in '34':
        return
    allies = {u['id'] for u in rows[i]['teams'][0]}
    actors = a.casts - a.occupied - allies
    if not actors or len(a.casts | a.occupied) > len(a.slots):
        return
    for s in a.slots:
        need = _rack(s, .80)
        if (s.name or len(need) < 2 or not a.unique(s, need)
                or s.holder.get('unitId') or s.holder.get('unitSource')):
            continue
        matches, alternatives = [], set()
        for j, b in enumerate(fights):
            if (not 0 < abs(a.step-b.step) <= 8 or abs(a.aspect-b.aspect) > .01
                    or len(b.casts | b.occupied) > len(b.slots)):
                continue
            for uid, t in b.units.items():
                if not t.holder or not _isolated(a, b, s, t) or len(need & _recorded(t)) < 2:
                    continue
                alternatives.add(uid)
                other = _rack(t, .80)
                if not other:
                    continue
                earlier, later = (s, t) if i < j else (t, s)
                if (uid not in actors or (s.hints | t.hints) - {uid} or not _intact(rows[j], b)
                        or lane(s.point) != lane(t.point) or not fits(uid, lane(s.point), roster)
                        or not b.unique(t, need & other) or Counter(earlier.items) - Counter(later.items)
                        or (earlier.rank and later.rank and earlier.rank > later.rank)
                        or any(v is not s and uid in v.hints for v in a.slots)
                        or t.holder.get('unitId') != uid
                        or (t.holder.get('unitSource') not in ('교전 장비·결과 대조','결과 장비 대조')
                            and not _direct(rows[j], b, t, roster))):
                    continue
                peers = (a.units.keys() & b.units.keys()) | ((a.casts & b.casts) - {uid})
                if len(peers) >= 2 or (peers and uid in b.casts and len(need & other) == 3):
                    matches.append((uid, rows[j]['stage']))
        if matches and len(alternatives) == 1:
            uid, stage = matches[0]
            yield i, s, uid, stage + ' 스킬·완성 장비·동료' + SUFFIX


def proposals(rows, fights, roster, paused, *, captures=None):
    refs = []
    for row, fight in zip(rows, fights):
        if paused():
            return
        refs.append([s for s in fight.slots if _direct(row, fight, s, roster)]
                    if _intact(row, fight) else [])
    for i, a in enumerate(fights):
        if paused():
            return
        if not _intact(rows[i], a):
            continue
        yield from _caster_builds(rows, fights, i, roster)
        if captures:
            yield from _late_portrait(rows, fights, refs, i, captures.get(rows[i]['index']))
        slots = []
        for s in a.slots:
            if not s.name or s in refs[i]:
                need = _observed(s, rows[i]['gear'])
                if need:
                    slots.append((s, need))
        for (first, one), (second, two) in combinations(slots, 2):
            if not (first.name and second.name):
                yield from _pair(rows, fights, refs, i, first, one, second, two)
