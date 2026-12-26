"""Post-game corroboration from frozen observations, also usable on image-free archives."""
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass
import re

from gear_evidence import GLOVES


@dataclass
class Marker:
    point: dict
    holder: dict | None
    name: str | None
    items: tuple
    hints: set
    rank: int | None

    def near(self, other, aspect):
        return (abs(self.point['x'] - other.point['x']) * aspect < .022
                and abs(self.point['y'] - other.point['y']) < .031)


def items_of(holder):
    items = holder.get('items', []) if holder else []
    if any(m['id'] in GLOVES or m.get('recovered') or m.get('similarity', 0) < .76 for m in items):
        return ()
    return tuple(sorted(m['id'] for m in items))


def markers(row, side):
    gear = row['gear']
    aspect = gear['aspect']
    racks = [h for h in gear['holders'] if h['team'] == side and not h.get('frame')]
    marks = [m for field in ('bodyMatches','positionMatches') for m in row.get(field, ())
             if m['team'] == side and not m.get('frame')]
    points = [p for p in gear['points'] if p['team'] == side]
    def same(a,b):
        return abs(a['x']-b['x'])*aspect < .006 and abs(a['y']-b['y']) < .006
    # Extra icon detections can have coordinates but no corresponding bar object.
    missing = [h for h in racks if not any(same(h,p) for p in points)]
    if missing and len(points)+len(missing) == row['bars'][side]:
        for h in missing:
            if not items_of(h) or any(abs(h['x']-p['x'])*aspect < .05 and abs(h['y']-p['y']) < .033 for p in points):
                continue
            p = {k:h[k] for k in ('team','x','y','badge') if k in h}
            points.append(p)
            gear['points'].append(p)
    result = []
    for p in points:
        hits = [h for h in racks if same(h,p)]
        names = {m['id'] for m in marks if same(m,p)}
        names.update(h['unitId'] for h in hits if h.get('unitId'))
        if len(hits)>1 or len(names)>1 or sum(same(q,p) for q in points)!=1:
            continue
        rack = hits[0] if hits else None
        result.append(Marker(p, rack, next(iter(names),None), items_of(rack),
                             {s['id'] for s in p.get('suggestions',())}, p.get('badge')))
    return result


def lane(point):
    y = point['y']
    if point['team']:
        return 'rear' if .055 <= y <= .157 else 'front' if .193 <= y <= .297 else None
    return 'rear' if .415 <= y <= .56 else 'front' if .28 <= y <= .375 else None


def fits(uid, position, roster):
    reach = roster.get(uid,{}).get('stats',{}).get('range')
    return bool(reach and ((reach >= 4 and position=='rear') or (reach <= 2 and position=='front')))


def order(row):
    return int(row['stage'][0])*5 + '12356'.index(row['stage'][-1])


def compare_rack(slot, row, rows, snapshots):
    ref = (slot.holder or {}).get('comparison') or {}
    if (len(slot.items)!=3 or len(set(slot.items))!=3 or ref.get('sharedItems')!=3
            or any('Component_' in item for item in slot.items)):
        return
    hits = [s for i,r in enumerate(rows) if r['index']==ref.get('index') and r['stage']==ref.get('stage')
            and r is not row and r['gear']['capture']==ref.get('capture')
            for s in snapshots[i] if s.name and s.items==slot.items and slot.near(s,row['gear']['aspect'])
            and abs(ref['x']-s.point['x'])<.003 and abs(ref['y']-s.point['y'])<.006]
    if len(hits)==1 and {s.name for cells in snapshots for s in cells if s.items==slot.items and s.name}=={hits[0].name}:
        return hits[0].name


def ally_vote(slot, i, rows, snapshots, remaining, roster):
    row = rows[i]
    aspect = row['gear']['aspect']
    position = lane(slot.point)
    if position is None:
        return
    votes = set()
    # A stationary unit may upgrade, but a rank decrease breaks the connection.
    neighbours = []
    for direction in (-1,1):
        for step in (1,2,3):
            j = i+direction*step
            if j<0 or j>=len(rows) or order(rows[j])-order(row)!=direction*step:
                break
            refs = [s for s in snapshots[j] if s.near(slot,aspect)]
            if len(refs)!=1:
                break
            s = refs[0]
            if (s.rank and slot.rank and (s.rank-slot.rank)*direction<0
                    or s.items and slot.items and not set(s.items).intersection(slot.items)):
                break
            neighbours.append((j,s))
            if s.name:
                # Do not look through a known occupant to a later replacement.
                break
    named = {s.name for _,s in neighbours if s.name}
    if len(named)==1:
        uid = next(iter(named))
        refs = [(j,s) for j,s in neighbours if s.name==uid]
        same = any(slot.items and slot.items==s.items and len(slot.items)>=2 for _,s in refs)
        between = any(j<i for j,_ in refs) and any(j>i for j,_ in refs)
        if (uid in remaining and (same or (fits(uid,position,roster) and
                (between or uid in slot.hints or any(slot.rank and slot.rank==s.rank for _,s in refs))))):
            votes.add(uid)
        if same and len(refs)>=2 and between:
            votes.add(uid)
    # Corroborate a unique role with the same missing identity at this position
    # across several fights. No naming by single-round elimination.
    def unique(j, cell):
        cells = snapshots[j]
        used = {s.name for s in cells}
        blanks = [s for s in cells if not s.name and lane(s.point)==position]
        possible = [u for u in rows[j]['teams'][0] if u['id'] not in used and fits(u['id'],position,roster)]
        if len(blanks)==len(possible)==1 and blanks[0] is cell:
            u = possible[0]
            if not cell.rank or not u.get('stars') or u['stars']==cell.rank:
                return u['id']
    uid = unique(i,slot)
    if uid and (not named or named=={uid}):
        witness = [s for j,s in neighbours if unique(j,s)==uid or s.name==uid]
        if len(witness)>=2 or (witness and (uid in slot.hints or any(s.items and s.items==slot.items for s in witness))):
            votes.add(uid)
    # Distinct star and role in a repeated friendly roster.
    if slot.rank and slot.rank>=2:
        ranked = [u for u in row['teams'][0] if u.get('stars')==slot.rank and fits(u['id'],position,roster)]
        if len(ranked)==1 and sum(s.rank==slot.rank and lane(s.point)==position for s in snapshots[i])==1:
            uid = ranked[0]['id']
            if uid in remaining and (not named or named=={uid}) and (uid in slot.hints or
                    any(s.rank==slot.rank and any(u['id']==uid and u.get('stars')==slot.rank
                        for u in rows[j]['teams'][0]) and (s.name==uid or
                        not any(v.name==uid for v in snapshots[j])) for j,s in neighbours)):
                votes.add(uid)
        if len(slot.hints)==1:
            hint = next(iter(slot.hints))
            if (hint in remaining and fits(hint,position,roster)
                    and any(u['id']==hint and u.get('stars')==slot.rank for u in row['teams'][0])
                    and sum(hint in v.hints and v.rank==slot.rank for v in snapshots[i])==1
                    and not named and any(v.rank==slot.rank for _,v in neighbours)):
                votes.add(hint)
    if len(votes)==1:
        uid = votes.pop()
        if any(abs(order(rows[j])-order(row))==1 and any(s.name==uid and not s.near(slot,aspect)
                for s in snapshots[j]) for j in (i-1,i+1) if 0<=j<len(rows)) and not any(abs(i-j)==1 and s.name==uid for j,s in neighbours):
            return
        if not slot.hints or uid in slot.hints or named=={uid}:
            return uid


def finish_items(row, side, final):
    if side not in row.get('confirmed',()):
        return
    board = final.get(('own','opponent')[side],[])
    names = [u['id'] for u in board]
    if (len(board)!=row['bars'][side] or len(set(names))!=len(names)
            or Counter(names)!=Counter(u['id'] for u in row['teams'][side])):
        return
    holders = [h for h in row['gear']['holders'] if h['team']==side and not h.get('frame')]
    for h in holders:
        ids = items_of(h)
        if len(ids)!=2 or len(set(ids))!=2 or not h.get('unitId') or any('Component_' in k for k in ids):
            continue
        choices = [u for u in board if not Counter(ids)-Counter(u['items'])]
        if len(choices)!=1 or choices[0]['id']!=h['unitId'] or len(choices[0]['items'])!=3:
            continue
        if set(choices[0]['items']) & GLOVES or sum(s.get('unitId')==h['unitId'] for s in holders)!=1:
            continue
        missing = list((Counter(choices[0]['items'])-Counter(ids)).elements())
        if len(missing)==1:
            h['items'].append(dict(id=missing[0],fromResult=True,similarity=0))


def opening_owner(slot, row, group, boards):
    # A later pose alone can't identify a starting rack. Also require the same
    # two finished items and an independently matched teammate on one board.
    from recordings import combat_slot
    if not slot.holder or not boards or any(m['id'] in GLOVES for m in slot.holder['items']):
        return
    observed = {m['id'] for m in slot.holder['items'] if not m.get('recovered')
                and m.get('similarity',0)>=.8 and 'Component_' not in m['id']}
    if len(observed)<2:
        return
    start = combat_slot(group,row['gear']['capture'])
    times = group['frameTimes']
    refs = [m for m in row.get('bodyMatches',()) if m['team']==1 and m.get('frame') in
            ('opening','opening-alt','opening-late') and not m.get('behindBanner')
            and m.get('similarity',0)>=.78 and abs(m['x']-slot.point['x'])*row['gear']['aspect']<.009
            and abs(m['y']-slot.point['y'])<.009]
    if len(refs)!=1 or not start:
        return
    mark = refs[0]
    frame = mark['frame']
    if (frame not in group['frames'] or frame in group.get('compactShopFrames',())
            or not 0<times[frame]-times[start]<=4 or any(times[start]-2<=t<=times[frame]
            for t in group.get('viewBreaks',()))):
        return
    end = next((name for name in group['reviewFrames'] if times[name]>=times[frame]),None)
    if not end or times[end]-times[frame]>4:
        return
    for n, name in enumerate(group['reviewFrames'],1):
        if times[start]<=times[name]<=times[end] and combat_slot(group,n)!=name:
            return
    hits = [(b,u) for b in boards for u in b if u['id']==mark['id']
            and not set(u['items']) & GLOVES and len(observed & set(u['items']))>=2]
    if len(hits)!=1:
        return
    board, unit = hits[0]
    if any(h.get('unitSource') in ('결과 장비 대조','교전 장비·결과 대조') and h['team']==1
           and not h.get('frame') and h.get('unitId')==ally['id']
           and len(set(items_of(h))&set(ally['items']))>=2
           for h in row['gear']['holders'] for ally in board if ally is not unit):
        return unit['id']


def emblem_owner(slot, row, boards):
    """Require a unique late-game emblem pair AND another item's team evidence."""
    if len(slot.items)<2 or not any('Emblem' in item for item in slot.items):
        return
    matches = [(b,u) for b in boards for u in b if not Counter(slot.items)-Counter(u['items'])
               and not set(u['items']) & GLOVES]
    if len(matches)!=1:
        return
    board,piece = matches[0]
    if slot.rank and piece.get('stars') and slot.rank>piece['stars']:
        return
    others = [h for h in row['gear']['holders'] if h['team']==1 and h is not slot.holder]
    if any(h.get('unitId')==u['id'] and not h.get('frame') and h.get('unitSource') in ('결과 장비 대조','교전 장비·결과 대조')
           and set(items_of(h)).intersection(u['items'])
           for h in others for u in board if u is not piece):
        return piece['id']


def _enrich(match, result, roster, paused=lambda:False, boards=()):
    """Decorate a copy, never use new suggestions to support another guess."""
    from recordings import combat_slot
    from unit_evidence import verified_opening
    if (not result or not result.get('groups') or match.get('recoveredEnd') or not match.get('ended')
            or result.get('lineupRevision') or match.get('status','complete')!='complete'):
        return result
    groups = result['groups']
    rows = []
    captures = {g['index']:g for g in match['groups']}
    if len(captures)!=len(match['groups']):
        return result
    for g in match['groups']:
        row = groups.get(str(g['index']))
        if (not row or row.get('stage')!=g.get('stage') or not re.fullmatch('[2-9]-[12356]',str(g.get('stage')))
                or row.get('index')!=g['index'] or not row.get('gear') or g.get('error')):
            continue
        slot = combat_slot(g,row['gear'].get('capture'))
        if slot and verified_opening(g,slot):
            rows.append(deepcopy(row))
    if not rows or paused():
        return result
    if len({r['stage'] for r in rows})!=len(rows):
        return result
    for side in (0,1):
        snapshots = [markers(r,side) for r in rows]
        for i,row in enumerate(rows):
            if paused():
                return result
            slots = snapshots[i]
            names = {u['id'] for u in row['teams'][side]}
            used = {s.name for s in slots if s.name}
            used.update(h['unitId'] for h in row['gear']['holders'] if h['team']==side and h.get('unitId'))
            pending = defaultdict(list)
            for s in slots:
                if s.name:
                    continue
                if side:
                    uid = compare_rack(s,row,rows,snapshots)
                    reason = '재대결 장비 3개·위치 추정'
                    if not uid and s.items:
                        uid = emblem_owner(s,row,boards)
                        reason = '고유 상징 조합·다른 착용자 대조 추정'
                    if not uid and s.holder:
                        uid = opening_owner(s,row,captures[row['index']],boards)
                        reason = '개전 직후 외형·장비·동료 대조 추정'
                    if not uid and not s.holder and len(s.hints)==1:
                        candidate = next(iter(s.hints))
                        if (candidate in names and fits(candidate,lane(s.point),roster)
                                and sum(candidate in v.hints for v in slots)==1
                                and s.point['suggestions'][0].get('basis')=='명단·마나'
                                and any(u['id']==candidate and '스킬' in u.get('source','') for u in row['teams'][1])):
                            uid,reason = candidate,'교전 스킬·마나·사거리 추정'
                else:
                    uid = ally_vote(s,i,rows,snapshots,names-used,roster)
                    reason = '연속 배치·명단 대조 추정'
                if uid in roster and uid not in used and (side not in row.get('confirmed',()) or uid in names):
                    pending[uid].append((s,reason))
            for uid,choices in pending.items():
                if len(choices)!=1:
                    continue
                s,reason = choices[0]
                if s.holder:
                    s.holder.update(unitId=uid,unitSource=reason)
                row.setdefault('bodyMatches',[]).append(dict(team=side,id=uid,x=s.point['x'],y=s.point['y'],
                    source=reason,equipped=bool(s.holder)))
            if row['index']==match['groups'][-1]['index']:
                finish_items(row,side,result.get('final') or {})
    return dict(result,lineupRevision=1,groups={**groups,**{str(r['index']):r for r in rows}})


def enrich(match, result, roster, paused=lambda:False, boards=()):
    try:
        return _enrich(match, result, roster, paused, boards)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        return result


def archived(match, result):
    # Never borrow current-patch data or game logs for a historical review.
    try:
        data = result['dictionary']['roster']
        if (match and result['patch'] == data['patchAtSync'] and result['version'] == data['dataVersion']
                and match.get('patch') in (result['version'],result['patch'])):
            return enrich(match, result, {u['id']:u for u in data['units']})
    except (KeyError, TypeError, AttributeError):
        pass
    return result
