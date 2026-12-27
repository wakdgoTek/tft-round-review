"""Match-local, post-combat evidence only. No screenshots or new model calls."""
from collections import Counter, defaultdict

from formation_evidence import used_names
from lineup_review import GLOVES, fits, lane, markers, order


def _glove(slot):
    items = (slot.holder or {}).get('items', ())
    gloves = [m for m in items if m['id'] in GLOVES]
    if len(gloves) == 1:
        item = gloves[0]
        if item.get('similarity', 0) >= .85 and not item.get('recovered') and not item.get('fromResult'):
            return item['id']


def _allied(rows, cells, final):
    """Bridge one or two missing fights between independent allied observations."""
    # Never match on either of the two random items rolled by Thief's Gloves.
    end = {u['id'] for u in final.get('own') or () if GLOVES.intersection(u.get('items', ()))}
    gloves = []
    for row, line in zip(rows, cells):
        visible = [s for s in line if _glove(s)]
        count = sum(h['team'] == 0 and any(m['id'] in GLOVES for m in h['items'])
                    for h in row['gear']['holders'] if not h.get('frame'))
        gloves.append(visible[0] if count == len(visible) == 1 else None)
    for i, first in enumerate(gloves):
        if not first or not first.name or first.rank not in (2, 3):
            continue
        for j in range(i+1, min(i+4, len(rows))):
            now = gloves[j]
            if (not now or order(rows[j])-order(rows[i]) != j-i or now.rank != first.rank
                    or _glove(now) != _glove(first) or not now.near(first, rows[i]['gear']['aspect'])
                    or now.hints - {first.name}):
                break
            if not now.name:
                continue
            uid = first.name
            if now.name != uid or j == i+1:
                break
            if (end and end != {uid}) or not all(any(
                    u['id'] == uid and u.get('stars') == first.rank for u in rows[k]['teams'][0])
                    for k in (i, j)):
                break
            if any(uid in used_names(rows[k], 0) for k in range(i+1, j)):
                break
            for k in range(i+1, j):
                yield k, gloves[k], uid, '도적의 장갑·전후 성급과 위치 추정'
            break

    # A completed three-item carry can swap corners. Both neighbouring
    # inventories and all three rosters must agree on the single owner.
    for i in range(1, len(rows)-1):
        if order(rows[i+1])-order(rows[i-1]) != 2:
            continue
        for s in cells[i]:
            if s.name or len(set(s.items)) != 3 or any('Component_' in x for x in s.items):
                continue
            if sum(a.items == s.items for a in cells[i]) != 1:
                continue
            left = [a for a in cells[i-1] if a.name and a.near(s, rows[i]['gear']['aspect'])
                    and len(set(a.items) & set(s.items)) >= 2]
            right = [a for a in cells[i+1] if a.items == s.items]
            if len(left) != 1 or len(right) != 1 or left[0].name != right[0].name:
                continue
            uid = left[0].name
            if (s.hints - {uid} or any(any(m.get('fromResult') for m in v.holder['items'])
                                        for v in (left[0], s, right[0]))
                    or any(sum(u['id'] == uid for u in r['teams'][0]) != 1
                                       for r in rows[i-1:i+2])):
                continue
            if any(x not in s.items and 'Component_' not in x for x in left[0].items):
                continue
            yield i, s, uid, '전후 착용자·장비 조합·명단 추정'


def _inventory(s):
    if (len(set(s.items)) < 2 or not any('Component_' not in item for item in s.items)
            or any(m.get('fromResult') or m.get('similarity', 0) < .8 for m in s.holder['items'])):
        return ()
    return s.items


def _stable(a, b, aspect):
    return (a.near(b, aspect) and lane(a.point) == lane(b.point) and lane(a.point) is not None
            and not (a.rank and b.rank and a.rank > b.rank))


def _pairs(left, right, aspect):
    """Two different owners must retain disjoint, unique pairs in matching slots."""
    pairs = []
    for s in left:
        items = _inventory(s)
        if not items:
            continue
        need = Counter(items)
        matches = [a for a in right if not need-Counter(_inventory(a))]
        if (len(matches) == 1 and _stable(s, matches[0], aspect)
                and sum(not need-Counter(a.items) for a in left) == 1):
            pairs.append((s, matches[0]))
    if (len(pairs) < 2 or sum(len(set(s.items)) for s, _ in pairs) !=
            len({x for s, _ in pairs for x in s.items})):
        return ()
    if not any(all('Component_' not in x for x in s.items) for s, _ in pairs):
        return ()
    return pairs

def _shared_partner(refs, others, names, aspect):
    # A cast witness can itself have a persistent inventory. Never count
    # the target's own repeated items twice.
    for partner in refs:
        if partner.name not in names or not _inventory(partner):
            continue
        matches = [v for v in others if v.name == partner.name]
        if (len(matches) == 1 and _stable(partner, matches[0], aspect)
                and len(set(partner.items) & set(_inventory(matches[0]))) >= 2):
            return True
    return False


def _rivals(rows, cells, paused):
    """Recognise a rematch by two inventories AND a separate casting unit."""
    for i, line in enumerate(cells):
        if paused():
            return
        if sum(bool(_inventory(s)) for s in line) < 2:
            continue
        spells = {u['id'] for u in rows[i]['teams'][1] if '스킬' in u.get('source', '')}
        aspect = rows[i]['gear']['aspect']
        for j in range(i+1, len(rows)):
            if order(rows[j])-order(rows[i]) > 10:
                break
            pairs = _pairs(line, cells[j], aspect)
            if not pairs or not all(b.name and (not a.name or a.name == b.name) for a, b in pairs):
                continue
            wearers = {b.name for _, b in pairs}
            if len(wearers) < 2 or len(wearers) != len(pairs):
                continue
            # Two already-named teammates retaining their own item sets can
            # support a third, still-unassigned caster in the same slot.
            fixed = {a.name for a, b in pairs if a.name == b.name and a.name in spells}
            if len(fixed) >= 2:
                for s, ref in pairs:
                    if (not s.name and ref.name in spells and not s.hints - {ref.name}
                            and ref.holder.get('unitSource') in (
                                '교전 스킬·마나·위치 추정', '결과 장비 대조', '교전 장비·결과 대조')):
                        yield i, s, ref.name, '재대결 스킬·착용자 세 명의 장비 대조 추정'
            # An inventory can be sold or passed on. Require another caster
            # in a matching lane, from a different square than either owner.
            cast = {}
            for s in line:
                if s.holder or not s.rank:
                    continue
                refs = [v for v in cells[j] if _stable(s, v, aspect)]
                if len(refs) != 1:
                    continue
                v = refs[0]
                if (v.name and v.name in spells - wearers and v.rank == s.rank
                        and (s.name == v.name or (not s.name and s.hints == {v.name}
                            and s.point['suggestions'][0].get('basis') == '명단·마나'))):
                    cast.setdefault(v.name, []).append(s)
            anchors = {uid:slots[0] for uid,slots in cast.items() if len(slots)==1}
            if not anchors:
                continue
            for uid,s in anchors.items():
                if not s.name:
                    yield i, s, uid, '재대결 장비 두 쌍·스킬·시작 마나 추정'
            for s, ref in pairs:
                if s.name:
                    continue
                # An ambiguous mana hint can also belong to the matching
                # caster. A unique conflicting hint always vetoes transfer.
                if s.hints - {ref.name}:
                    hints = s.point.get('suggestions') or []
                    if (len(hints) != 1 or hints[0].get('basis') != '명단·마나'
                            or hints[0]['id'] not in anchors):
                        continue
                # The candidate must also wear the same permanent items in
                # a third combat, with at least one independent result match.
                other = []
                permanent = {item for item in s.items if 'Component_' not in item}
                partners = (wearers | anchors.keys()) - {ref.name}
                for k in range(i+1, len(rows)):
                    if order(rows[k])-order(rows[i]) > 10:
                        break
                    if k == j:
                        continue
                    nearby = [v for v in cells[k] if _stable(s, v, aspect)]
                    if len(nearby) != 1:
                        continue
                    witness = nearby[0]
                    if (_inventory(witness) and permanent <= set(witness.items)
                            and _shared_partner(cells[j], cells[k], partners, aspect)):
                        other.append(witness)
                if (not other or {v.name for v in other} != {ref.name}
                        or not any(v.holder.get('unitSource') in ('결과 장비 대조', '교전 장비·결과 대조')
                                   for v in [ref, *other])):
                    continue
                yield i, s, ref.name, '세 교전 장비·동료·착용 위치 추정'


def complete(rows, roster, final, paused):
    # Resolve all conflicts before writing any names. Never feed a new name
    # back into this pass, even when an old review is reopened repeatedly.
    for team in (0, 1):
        if paused():
            return False
        cells = [markers(row, team) for row in rows]
        votes = _rivals(rows, cells, paused) if team else _allied(rows, cells, final)
        pending = defaultdict(dict)
        for i, s, uid, reason in votes:
            row = rows[i]
            known = [u['id'] for u in row['teams'][team]]
            if (s.name or uid in used_names(row, team) or known.count(uid) > 1
                    or (team in row.get('confirmed', ()) and uid not in known)
                    or not fits(uid, lane(s.point), roster)):
                continue
            pending[i, id(s)][uid] = (s, reason)
        if paused():
            return False
        counts = Counter((i, uid) for (i, _), hits in pending.items() for uid in hits)
        for (i, _), hits in pending.items():
            if len(hits) != 1:
                continue
            uid, (s, reason) = next(iter(hits.items()))
            if counts[i, uid] != 1:
                continue
            if s.holder:
                s.holder.update(unitId=uid, unitSource=reason)
            s.point.pop('suggestions', None)
            rows[i].setdefault('bodyMatches', []).append(dict(
                team=team, id=uid, x=s.point['x'], y=s.point['y'], source=reason, equipped=bool(s.holder)))
    return True
