"""Link existing observations after combat. Never inspect pixels or infer items."""
from collections import Counter

from carry_links import _mana
from holder_continuity import _stable
from lineup_review import lane


STATIONARY = '개전 연속 화면·고정 후열 장비 대조 추정'
CAST = '후열 스킬·시작 마나·동료 착용자 대조 추정'


def opening_estimate(source):
    return source in (STATIONARY, CAST) or (source or '').endswith((
        ' 반복 스킬·같은 위치·동료 장비 대조 추정',
        ' 재대결 장비 추가·동료 배치 대조 추정',
        ' 재대결 상징·동료 장비 대조 추정'))


def _visible(slot, minimum=.8):
    # items_of already excludes recovered icons and random gloves.
    return (bool(slot.items) and not slot.holder.get('manualGear')
            and all(not m.get('fromResult') and m.get('similarity', 0) >= minimum
                    for m in slot.holder['items']))


def _mutual(a, b, s, t):
    return (_stable(s, t, a.aspect)
            and sum(s.near(v, a.aspect) for v in b.slots) == 1
            and sum(t.near(v, a.aspect) for v in a.slots) == 1)


def _upgrade(past, fight, slot, uid):
    """For a weaker portrait require a star upgrade AND a second inventory."""
    if slot.rank != 3 or not fight.gear(slot):
        return False
    for a in past:
        if fight.step - a.step > 7 or abs(fight.aspect - a.aspect) > .01:
            continue
        first = a.units.get(uid)
        if (not first or first.rank != 2 or not _visible(first, .78)
                or first.holder.get('unitSource') != '기물 외형 추정'
                or not _mutual(a, fight, first, slot) or first.items != slot.items
                or not all(f.unique(s, Counter(s.items)) for f,s in ((a, first), (fight, slot)))):
            continue
        for k in a.units.keys() & fight.units.keys():
            x, y = a.units[k], fight.units[k]
            if (k != uid and x.rank == y.rank == 2 and _mutual(a, fight, x, y)
                    and _visible(x, .9) and _visible(y, .9) and x.items == y.items
                    and not set(x.items).intersection(slot.items)
                    and a.unique(x, Counter(x.items)) and fight.unique(y, Counter(y.items))):
                return True
    return False


def _stationary(row, group, fight, slot, past):
    from recordings import combat_slot, reviewed_combat_span
    # A pose from another frame normally blocks reuse of that name. Only
    # combine it with an exact, isolated opening position in the same view.
    if (lane(slot.point) != 'rear' or not fight.gear(slot) or not _visible(slot)
            or group.get('viewBreaks') or group.get('captureGaps')
            or abs(slot.point['x']-.5)*fight.aspect <= .21):
        return
    marks = [m for m in row.get('bodyMatches', ()) if m['team'] == 1]
    refs = [m for m in marks if m.get('frame') and
            abs(m['x']-slot.point['x'])*fight.aspect < .004 and abs(m['y']-slot.point['y']) < .005]
    if len(refs) != 1:
        return
    mark = refs[0]
    uid, frame = mark['id'], mark['frame']
    if (mark.get('equipped') or mark.get('behindBanner') or slot.hints - {uid}
            or frame not in ('before-bars', 'both-bars', 'opening', 'opening-alt')
            or sum(s.near(slot, fight.aspect) for s in fight.slots) != 1
            or sum(m['id'] == uid for m in marks) != 1
            or any(m['team'] == 1 and m['id'] == uid for m in row.get('positionMatches', ()))
            or any(h['team'] == 1 and h.get('unitId') == uid for h in row['gear']['holders'])
            or not any(u['id'] == uid and u.get('source') == '배너 후 외형 추정' for u in row['teams'][1])):
        return
    start = combat_slot(group, row['gear']['capture'])
    times = group.get('frameTimes', {})
    if (not start or frame not in group['frames'] or frame not in times or start not in times
            or frame in group.get('compactShopFrames', ()) or frame in group.get('unreadableFrames', ())
            or not 0 < times[frame] - times[start] <= 3.5):
        return
    end = min((k for k in group['reviewFrames'] if k in times and times[k] >= times[frame]),
              key=times.get, default=None)
    if (end is None or times[end] - times[frame] > 3.5 or not reviewed_combat_span(group, start, end)
            or any(k not in times or times[start] <= times[k] <= times[end]
                   for k in group.get('compactShopFrames', ()))):
        return
    score = mark.get('similarity', 0)
    if score >= .85 and len(fight.gear(slot)) >= 2 and fight.unique(slot, fight.gear(slot)):
        return uid
    if score >= .65 and _upgrade(past, fight, slot, uid):
        return uid


def _cast(fight, s):
    if (s.rank not in (2, 3) or lane(s.point) != 'rear' or len(s.hints) != 1
            or len(fight.gear(s)) < 2 or not _visible(s, .88) or not fight.unique(s, fight.gear(s))):
        return
    uid = next(iter(s.hints))
    if (uid not in fight.casts or not _mana(s, uid)
            or any(v is not s and (uid in v.hints or
                   (not v.name and v.holder and lane(v.point) == 'rear')) for v in fight.slots)):
        return
    peers = fight.casts & fight.units.keys()
    if len(peers) >= 2 and any(len(fight.gear(fight.units[k])) >= 2 and
                               fight.units[k].holder.get('unitSource') == '교전 장비·결과 대조'
                               for k in peers):
        return uid


def _repeated_cast(rows, fights, i):
    """A second cast can anchor a bare square or a newly equipped caster."""
    a = fights[i]
    pending = a.casts - a.occupied
    holes = [s for s in a.slots if not s.name]
    if (len(pending) != 1 or len(holes) != 1 or len(a.slots) != rows[i]['bars'][1]
            or not a.casts & a.units.keys()):
        return
    uid, s = next(iter(pending)), holes[0]
    if (s.hints - {uid} or any(uid in v.hints for v in a.slots if v is not s)
            or (s.holder and not (_mana(s, uid) and a.gear(s) and _visible(s, .85)))):
        return
    for j, b in enumerate(fights):
        if (not 0 < abs(b.step-a.step) <= 7 or abs(a.aspect-b.aspect) > .01
                or uid not in b.casts or uid not in b.units or len(b.casts) < 2):
            continue
        t = b.units[uid]
        earlier, later = (a, b) if i < j else (b, a)
        left, right = (s, t) if i < j else (t, s)
        peers = a.units.keys() & b.units.keys()
        if (t.holder or t.hints - {uid} or len(peers) < 2 or not _mutual(earlier, later, left, right)
                or abs(s.point['x'] - t.point['x']) * a.aspect >= .01
                or abs(s.point['y'] - t.point['y']) >= .015):
            continue
        if s.holder:
            if i < j or not _mana(t, uid) or sum(uid in v.hints for v in b.slots) != 1:
                continue
        elif not any(m['team'] == 1 and m['id'] == uid and not m.get('frame')
                     and '외형' in (m.get('source') or '') and '교전 명단' in m['source']
                     for m in rows[j].get('bodyMatches', ())):
            continue
        for k in peers:
            x, y = a.units[k], b.units[k]
            items = a.gear(x) & b.gear(y)
            if (len(items) < (1 if s.holder else 2)
                    or items.keys() & a.gear(s).keys() or not a.unique(x, items) or not b.unique(y, items)):
                continue
            first, last = (x, y) if i < j else (y, x)
            if _mutual(earlier, later, first, last):
                yield i, s, uid, f"{rows[j]['stage']} 반복 스킬·같은 위치·동료 장비 대조 추정"
                break


def _growing_build(a, b, s, t):
    # A single item is insufficient. Look for an additional completed item
    # on the same caster, and a separately equipped caster that stayed put.
    items = a.gear(s)
    if (not items or not _visible(t) or t.name not in b.casts or items - b.gear(t) or len(b.gear(t)) <= len(items)
            or not a.unique(s, items) or not b.unique(t, items)):
        return False
    peers = a.units.keys() & b.units.keys()
    fixed = [k for k in peers if _mutual(a, b, a.units[k], b.units[k])]
    if len(peers) < 3 or len(fixed) < 2:
        return False
    for k in fixed:
        x, y = a.units[k], b.units[k]
        if (k not in b.casts or not _visible(x, .9) or not _visible(y)
                or x.rank != y.rank or x.rank not in (2, 3) or len(b.gear(y)) < 2
                or set(y.items).intersection(t.items)):
            continue
        retained = Counter(x.items)
        strong = Counter(m['id'] for m in y.holder['items'] if m['similarity'] >= .9)
        if not retained - strong and a.unique(x, retained) and b.unique(y, retained):
            return True
    return False


def _emblem_build(a, b, s, t):
    # A stable emblem and a second permanent item can be corroborated by
    # two stationary teammates plus a distinct equipped caster who moved.
    if (not _visible(s) or not _visible(t, .76) or s.items != t.items
            or len(a.gear(s)) < 2 or not a.unique(s, a.gear(s)) or not b.unique(t, a.gear(s))
            or not all(any(m['id'].endswith('_Emblem') and m['similarity'] >= .9
                           for m in v.holder['items']) for v in (s,t))):
        return False
    fixed = {k for k in a.units.keys() & b.units.keys() if _mutual(a, b, a.units[k], b.units[k])}
    if len(fixed) < 2 or not fixed & b.casts:
        return False
    for k in b.casts - fixed - {t.name}:
        y = b.units.get(k)
        if not y or not _visible(y, .76) or y.holder.get('unitSource') != '교전 장비·결과 대조':
            continue
        for x in a.slots:
            need = a.gear(x)
            if (x is s or not need or need.keys() & set(s.items) or x.name not in (None, k)
                    or x.hints - {k} or (x.rank and y.rank and x.rank > y.rank)):
                continue
            strong = Counter(m['id'] for m in y.holder['items'] if m['similarity'] >= .85)
            if not need - strong and a.unique(x, need) and b.unique(y, need):
                return True
    return False


def opening_votes(rows, fights, captures, paused):
    for i, a in enumerate(fights):
        if paused():
            return
        yield from _repeated_cast(rows, fights, i)
        for s in a.slots:
            if s.name or not a.gear(s) or not _visible(s):
                continue
            uid = _stationary(rows[i], captures[rows[i]['index']], a, s, fights[:i])
            if uid:
                yield i, s, uid, STATIONARY
            uid = _cast(a, s)
            if uid:
                yield i, s, uid, CAST
            for j in range(i+1, len(fights)):
                b = fights[j]
                if b.step - a.step > 7:
                    break
                if abs(a.aspect - b.aspect) > .01:
                    continue
                for t in b.units.values():
                    if (not t.holder or t.holder.get('unitSource') != '교전 장비·결과 대조'
                            or s.hints - {t.name} or not _mutual(a, b, s, t)):
                        continue
                    if _growing_build(a, b, s, t):
                        yield i, s, t.name, f"{rows[j]['stage']} 재대결 장비 추가·동료 배치 대조 추정"
                    elif _emblem_build(a, b, s, t):
                        yield i, s, t.name, f"{rows[j]['stage']} 재대결 상징·동료 장비 대조 추정"
