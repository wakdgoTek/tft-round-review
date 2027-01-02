"""Post-game corroboration from frozen observations, also usable on image-free archives."""
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass, field
import re

from gear_evidence import GLOVES

REVISION = 8


@dataclass
class Marker:
    point: dict
    holder: dict | None
    name: str | None
    items: tuple
    hints: set
    rank: int | None
    direct_score: float
    unplaced_builds: tuple = field(default=(), repr=False, compare=False)

    def near(self, other, aspect):
        return (abs(self.point['x'] - other.point['x']) * aspect < .022
                and abs(self.point['y'] - other.point['y']) < .031)


def items_of(holder):
    items = holder.get('items', []) if holder else []
    if any(m['id'] in GLOVES or m.get('recovered') or type(m.get('similarity')) not in (float,int)
           or not .76 <= m['similarity'] <= 1 for m in items):
        return ()
    return tuple(sorted(m['id'] for m in items))


def _opening_part(part, gear):
    # Like HexNoteCore.openingPoint, inherit the verified capture only when
    # the part has no number of its own. Coordinates can repeat while scouting.
    number = part.get('capture')
    return (not part.get('frame') and not part.get('later') and part.get('opening') is not False
            and (number is None or (type(number) is int and number > 0 and number == gear.get('capture'))))


def _direct_score(holder, gear):
    # Called only for nonempty strips accepted by items_of. Keep the raw
    # inventory for rejecting ties, even if it cannot support a new name.
    if (holder.get('manualGear') or holder.get('gearConfirmed') or holder.get('manualName')
            or any(m.get('fromResult') or not _opening_part(m,gear) for m in holder['items'])):
        return 0
    return min(m['similarity'] for m in holder['items'])


def markers(row, side):
    gear = row['gear']
    aspect = gear['aspect']
    racks = [h for h in gear['holders'] if h['team'] == side and _opening_part(h,gear)]
    marks = [m for field in ('bodyMatches','positionMatches') for m in row.get(field, ())
             if m['team'] == side and _opening_part(m,gear)]
    points = [p for p in gear['points'] if p['team'] == side and _opening_part(p,gear)]
    def same(a,b):
        return abs(a['x']-b['x'])*aspect < .006 and abs(a['y']-b['y']) < .006
    # Only the image pass can verify a missing HP bar. A matching count
    # alone cannot anchor a rack, especially when reading an older archive.
    # A mark between two close bars cannot be evidence for either one.
    holders = [[] for _ in points]
    labels = [set() for _ in points]
    ambiguous = set()
    for source, equipped in ((racks,True),(marks,False)):
        for mark in source:
            indices = [i for i,p in enumerate(points) if same(mark,p)]
            if len(indices)!=1:
                ambiguous.update(indices)
            elif equipped:
                holders[indices[0]].append(mark)
            else:
                labels[indices[0]].add(mark['id'])
    result = []
    placed = set()
    for i,p in enumerate(points):
        hits, names = holders[i], labels[i]
        names.update(h['unitId'] for h in hits if h.get('unitId'))
        if i in ambiguous or len(hits)>1 or len(names)>1 or sum(same(q,p) for q in points)!=1:
            continue
        rack = hits[0] if hits else None
        if rack is not None:
            placed.add(id(rack))
        items = items_of(rack)
        result.append(Marker(p, rack, next(iter(names),None), items,
                             {s['id'] for s in p.get('suggestions',())}, p.get('badge'),
                             _direct_score(rack, gear) if items else 0))
    if side == 1 and len(placed) < len(racks):
        # Without a unique bar, only icons from this opening may veto a
        # transfer. Keep each strip separate and never create a position.
        unplaced = tuple(
            Counter(m['id'] for m in (h.get('items') or ())
                    if isinstance(m, dict) and isinstance(m.get('id'), str) and _opening_part(m, gear))
            for h in racks if id(h) not in placed)
        for slot in result:
            slot.unplaced_builds = unplaced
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
            or any('Component_' in item for item in slot.items) or not slot.direct_score):
        return
    hits = [s for i,r in enumerate(rows) if r['index']==ref.get('index') and r['stage']==ref.get('stage')
            and r is not row and r['gear']['capture']==ref.get('capture')
            for s in snapshots[i] if s.name and s.items==slot.items and s.direct_score
            and slot.near(s,row['gear']['aspect'])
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
    holders = [h for h in row['gear']['holders'] if h['team']==side and _opening_part(h,row['gear'])]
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
           and _opening_part(h,row['gear']) and h.get('unitId')==ally['id']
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
    others = [h for h in row['gear']['holders'] if h['team']==1 and h is not slot.holder
              and _opening_part(h,row['gear'])]
    if any(h.get('unitId')==u['id'] and h.get('unitSource') in ('결과 장비 대조','교전 장비·결과 대조')
           and set(items_of(h)).intersection(u['items'])
           for h in others for u in board if u is not piece):
        return piece['id']


def allied_track(slot, i, rows, snapshots, roster, final):
    """A still square alone isn't identity. Look for independent roster or item evidence."""
    row = rows[i]
    aspect = row['gear']['aspect']
    known = {u['id'] for u in row['teams'][0]}
    traits = row.get('traits') or {}

    def supported(uid):
        keys = roster.get(uid, {}).get('traits', ())
        return uid in known or (len(keys)>=2 and all(traits.get(k,0)>0 for k in keys))

    # Compare only immediate PvP neighbours. A missed scouting check, ambiguous
    # square, moved item, or different occupant must not be bridged.
    refs = []
    for j in (i-1,i+1):
        if not 0<=j<len(rows) or order(rows[j])-order(row)!=j-i:
            continue
        near = [s for s in snapshots[j] if slot.near(s,aspect)]
        if len(near)==1:
            refs.append((j,near[0]))
    if slot.holder and not slot.items:
        return
    # Only resolve a roster's last unplaced member with a separate portrait
    # or a unique active trait and compatible range. Never by elimination alone.
    cells = snapshots[i]
    placed = {s.name for s in cells if s.name}
    missing = known-placed
    if (len(cells)==len(known)==len(row['teams'][0])==row['bars'][0]
            and len(placed)==len(cells)-1 and len(missing)==1):
        uid = next(iter(missing))
        if 0 in row.get('confirmed',()) and slot.hints=={uid}:
            return uid,'최종 명단·외형 대조 추정'
        unique = any(traits.get(k)==1 and
                     sum(k in v.get('traits',()) for v in roster.values())==1
                     for k in roster.get(uid,{}).get('traits',()))
        if (unique and fits(uid,lane(slot.point),roster) and
                (not slot.hints or slot.hints=={uid})):
            return uid,'고유 특성·명단·사거리 추정'
    if slot.items:
        # A unique item pair can move with a unit. Require a second signal
        # from this fight, and reject a sale or transfer to another known unit.
        if len(set(slot.items))>=2:
            owners = {s.name for j in (i-1,i+1) if 0<=j<len(rows) and order(rows[j])-order(row)==j-i
                      for s in snapshots[j] if s.name and s.items==slot.items}
            if len(owners)==1:
                uid = next(iter(owners))
                if (uid in known and slot.hints=={uid} and
                        sum(s.items==slot.items for s in snapshots[i])==1):
                    return uid,'전후 장비·명단·외형 추정'
        # Near the finish a complete, repeated inventory can identify a
        # tank even when spell evidence missed it. Never project past a swap.
        if (i>=len(rows)-2 and len(set(slot.items))==3 and refs and
                not any('Component_' in k for k in slot.items)):
            board = final.get('own',())
            end = [u for u in board if tuple(sorted(u['items']))==slot.items]
            if len(end)==1:
                uid = end[0]['id']
                partner = any(s.name==u['id'] and s.name!=uid and len(s.items)>=2
                              and not Counter(s.items)-Counter(u['items'])
                              for s in snapshots[i] for u in board)
                if (partner and supported(uid) and fits(uid,lane(slot.point),roster)
                        and any(j>=len(rows)-2 and s.items==slot.items and s.name in (None,uid)
                                for j,s in refs)):
                    return uid,'최종 장비 3개·연속 배치 추정'
    names = {s.name for _,s in refs if s.name}
    if len(names)!=1:
        return
    uid = next(iter(names))
    if not supported(uid) or (slot.hints and uid not in slot.hints):
        return
    if any(s.name==uid and slot.rank and s.rank and (s.rank-slot.rank)*(j-i)<0
           for j,s in refs):
        return
    witnesses = [s for _,s in refs if s.name==uid and s.items==slot.items
                 and bool(s.holder)==bool(slot.holder)]
    if not witnesses:
        return
    compatible = fits(uid,lane(slot.point),roster)
    nearby_roster = any(u['id']==uid for j,_ in refs for u in rows[j]['teams'][0])
    if (len(witnesses)==2 and (compatible or uid in known)
            and (uid in known or slot.items or nearby_roster or
                 all(abs(s.point['x']-slot.point['x'])*aspect<.01 and
                     abs(s.point['y']-slot.point['y'])<.015 for s in witnesses))):
        return uid,'앞뒤 교전·특성 대조 추정'
    if uid in known and (slot.hints=={uid} or
            (slot.rank and any(s.rank==slot.rank for s in witnesses)
             and any(u['id']==uid and u.get('stars')==slot.rank for u in row['teams'][0]))):
        return uid,'인접 배치·보유 기록 추정'
    if slot.items and compatible and len(witnesses)==1 and all(s.items==slot.items for _,s in refs):
        j = next(j for j,s in refs if s is witnesses[0])
        k = j+(j-i)
        if 0<=k<len(rows) and order(rows[k])-order(row)==k-i:
            farther = [s for s in snapshots[k] if slot.near(s,aspect)]
            if len(farther)==1 and farther[0].name==uid and farther[0].items==slot.items:
                return uid,'연속 장비·특성 대조 추정'


def rival_track(slot, i, rows, snapshots, roster, casts):
    """Two shared casters corroborate a rematch. One item or lane never suffices."""
    row = rows[i]
    if len(slot.items)<2 or len(casts[i])<2 or any('Component_' in k for k in slot.items):
        return
    choices = set()
    for j,cells in enumerate(snapshots):
        if i==j or len(casts[i]&casts[j])<2:
            continue
        for ref in cells:
            if (not ref.name or ref.name not in casts[j] or not slot.near(ref,row['gear']['aspect'])
                    or (slot.hints and ref.name not in slot.hints)
                    or not fits(ref.name,lane(slot.point),roster)):
                continue
            before,after = (slot,ref) if i<j else (ref,slot)
            if (len(set(before.items))>=2 and not Counter(before.items)-Counter(after.items)
                    and not (before.rank and after.rank and before.rank>after.rank)):
                choices.add(ref.name)
    if len(choices)==1:
        return choices.pop(),'재대결 스킬·장비·배치 추정'


def stationary_rack(slot, row, group, roster):
    """A delayed portrait can confirm a stationary carry on a verified opening."""
    from recordings import combat_slot
    if (not slot.items or lane(slot.point)!='rear' or group.get('viewBreaks')
            or group.get('compactShopFrames') or group.get('captureGaps')):
        return
    start = combat_slot(group,row['gear']['capture'])
    times = group['frameTimes']
    aspect = row['gear']['aspect']
    if not start or abs(slot.point['x']-.5)*aspect<=.21:
        return
    refs = [m for m in row.get('bodyMatches',()) if m['team']==1 and m.get('frame')=='opening'
            and abs(m['x']-slot.point['x'])*aspect<.004 and abs(m['y']-slot.point['y'])<.005]
    if len(refs)!=1 or 'opening' not in group['frames'] or not 0<times['opening']-times[start]<=3.5:
        return
    mark = refs[0]
    uid = mark['id']
    if (mark.get('behindBanner') or mark.get('similarity',0)<.70 or not fits(uid,'rear',roster)
            or (slot.hints and uid not in slot.hints)):
        return
    # The opening can lie between review frames. Require an uninterrupted
    # combat view through the following verified frame.
    end = next((times[n] for n in group['reviewFrames'] if times[n]>=times['opening']),None)
    if end is None or end-times['opening']>3.5 or any(
            times[start]<=times[n]<=end and combat_slot(group,i)!=n
            for i,n in enumerate(group['reviewFrames'],1)):
        return
    allies = {h['unitId'] for h in row['gear']['holders'] if h['team']==1 and _opening_part(h,row['gear']) and h.get('unitId')
              and h.get('unitSource') in ('결과 장비 대조','교전 장비·결과 대조') and len(items_of(h))>=2}
    if len(allies)>=2 and uid not in allies and sum(m['team']==1 and m['id']==uid
            for m in row.get('bodyMatches',()))==1:
        return uid,'개전 직후 고정 위치·동료 장비 추정'


def corroborate(rows, roster, final, captures, paused):
    # Read a frozen snapshot. These proposals never train the appearance model
    # or support each other, including when an old archive is opened twice.
    casts = [{u['id'] for u in r['teams'][1] if '스킬' in u.get('source','')} for r in rows]
    for side in (0,1):
        snapshots = [markers(r,side) for r in rows]
        for i,(row,cells) in enumerate(zip(rows,snapshots)):
            if paused():
                return False
            used = {s.name for s in cells}
            used.update(h.get('unitId') for h in row['gear']['holders'] if h['team']==side)
            delayed = {m['id'] for k in ('bodyMatches','positionMatches')
                       for m in row.get(k,()) if m['team']==side and m.get('frame')}
            used.update(m['id'] for k in ('bodyMatches','positionMatches')
                        for m in row.get(k,()) if m['team']==side and not m.get('frame'))
            known = [u['id'] for u in row['teams'][side]]
            pending = defaultdict(list)
            for slot in cells:
                if slot.name:
                    continue
                vote = (rival_track(slot,i,rows,snapshots,roster,casts) if side else
                        allied_track(slot,i,rows,snapshots,roster,final))
                if vote and vote[0] in delayed:
                    continue
                if not vote and side and slot.holder:
                    vote = stationary_rack(slot,row,captures[row['index']],roster)
                if not vote:
                    continue
                uid,reason = vote
                if (uid in used or uid not in roster or known.count(uid)>1 or
                        (side in row.get('confirmed',()) and uid not in known)):
                    continue
                pending[uid].append((slot,reason))
            for uid,hits in pending.items():
                if len(hits)!=1:
                    continue
                slot,reason = hits[0]
                if slot.holder:
                    slot.holder.update(unitId=uid,unitSource=reason)
                    if uid in delayed:
                        for m in row['bodyMatches']:
                            if m['team']==side and m['id']==uid and m.get('frame'):
                                m['equipped'] = True
                row.setdefault('bodyMatches',[]).append(dict(team=side,id=uid,x=slot.point['x'],
                    y=slot.point['y'],source=reason,equipped=bool(slot.holder)))
    return True


def rematch_holders(rows, roster, paused):
    """Check a second wearer's inventory across at least three verified fights."""
    from formation_evidence import used_names
    from holder_continuity import _unique
    direct = {'교전 장비·결과 대조', '결과 장비 대조', '교전 스킬·장비 추정'}
    def can_witness(s):
        if not s.direct_score:
            return False
        # The title can hide the model while leaving a readable inventory.
        # Keep independent item evidence, including on older archived racks.
        if not (s.point.get('bannerOverlap') or s.holder.get('bannerOverlap')):
            return True
        return s.holder.get('unitId') == s.name and s.holder.get('unitSource') in direct

    # A strip excluded as a witness can still contest the same build.
    # Keep the full opening for both the carry and the second wearer.
    openings = []
    decks = []
    anchors = defaultdict(list)
    for i,row in enumerate(rows):
        if paused():
            return False
        line = markers(row,1)
        openings.append(line)
        cells = [s for s in line if s.items and
                 not any('Component_' in item for item in s.items) and
                 not any(item.get('fromResult') for item in s.holder['items'])]
        decks.append(cells)
        for s in cells:
            if (s.name and len(s.items)==len(set(s.items))==3 and can_witness(s) and
                    _unique(line, s, Counter(s.items))):
                anchors[s.name,s.items].append(i)
    proposals = defaultdict(set)
    for (carry,items),fights in anchors.items():
        if len(fights)<3 or carry not in roster:
            continue
        for i in fights:
            if paused():
                return False
            row = rows[i]
            aspect = row['gear']['aspect']
            known = [u['id'] for u in row['teams'][1]]
            used = used_names(row,1)
            for k,s in enumerate(decks[i]):
                emblem = len(s.items)==1 and s.items[0].endswith('_Emblem') and s.rank
                if s.name or not s.direct_score or (not emblem and len(set(s.items))<2):
                    continue
                # Require unique ownership of this exact pair or emblem. A
                # later additional item is allowed, loss or transfer is not.
                need = Counter(s.items)
                refs = []
                for j in fights:
                    hits = [v for v in decks[j] if not need-Counter(v.items)]
                    if hits and not _unique(openings[j], hits[0], need):
                        break
                    if j!=i and hits and hits[0].name:
                        refs.append((j,hits[0]))
                else:
                    names = {v.name for _,v in refs}
                    trusted = [v for _,v in refs if can_witness(v)]
                    # All observations can still veto a conflicting assignment.
                    if len(trusted)<2 or len(names)!=1:
                        continue
                    uid = next(iter(names))
                    if (uid in used or uid==carry or known.count(uid)>1 or
                            (1 in row.get('confirmed',()) and uid not in known) or
                            (s.hints and uid not in s.hints) or not fits(uid,lane(s.point),roster) or
                            not any(v.holder.get('unitSource') in direct for v in trusted) or
                            not any(v.near(s,aspect) for v in trusted)):
                        continue
                    if emblem and any(v.rank!=s.rank or not v.near(s,aspect) for _,v in refs):
                        continue
                    chain = [v for _,v in sorted(refs+[(i,s)])]
                    ranks = [v.rank for v in chain if v.rank]
                    if ranks!=sorted(ranks) or any(Counter(a.items)-Counter(b.items)
                                                   for a,b in zip(chain,chain[1:])):
                        continue
                    proposals[i,k].add(uid)
    # Do not propagate these estimates, even within this pass.
    counts = Counter((i,u) for (i,_),names in proposals.items() for u in names)
    reason = '재대결 동료 장비·착용 위치 추정'
    for (i,k),names in proposals.items():
        if len(names)!=1:
            continue
        uid = next(iter(names))
        if counts[i,uid]!=1:
            continue
        s = decks[i][k]
        s.holder.update(unitId=uid,unitSource=reason)
        s.point.pop('suggestions',None)
        rows[i].setdefault('bodyMatches',[]).append(dict(team=1,id=uid,x=s.point['x'],
            y=s.point['y'],source=reason,equipped=True))
    return True


def _enrich(match, result, roster, paused=lambda:False, boards=(), *, defer=False, observations=None):
    """Decorate a copy, never use new suggestions to support another guess."""
    from recordings import combat_slot, isolated_jump
    from unit_evidence import independent_fights, verified_opening
    if (not result or not result.get('groups') or match.get('recoveredEnd') or not match.get('ended')
            or result.get('lineupRevision',0) not in range(3 if defer else REVISION)
            or match.get('status','complete')!='complete'):
        return result
    groups = result['groups']
    rows = []
    captures = {g['index']:g for g in match['groups']}
    if len(captures)!=len(match['groups']):
        return result
    for g in match['groups']:
        row = groups.get(str(g['index']))
        if (not row or row.get('stage')!=g.get('stage') or not re.fullmatch('[2-9]-[12356]',str(g.get('stage')))
                or type(row.get('index')) is not int or row['index']!=g['index'] or not row.get('gear')
                or g.get('error') or g.get('reviewFailed')):
            continue
        slot = combat_slot(g,row['gear'].get('capture'))
        if slot and verified_opening(g,slot):
            rows.append(row)
    if not rows or paused():
        return result
    # A failed or scouted segment can dispute another row's stage even
    # without a board of its own. Preserve both originals for display.
    timeline = match['groups']
    # Preserve a previously valid, witnessed opening when the only other
    # occurrence is an isolated, empty OCR flicker. Never drop a failed
    # review, a scouted board, or a row with any actual observations.
    jump = isolated_jump(timeline)
    if jump:
        first = next(g for g in timeline if g.get('stage')==jump)
        if str(first['index']) not in groups and first['index'] not in groups:
            timeline = [g for g in timeline if g is not first]
    allowed = independent_fights(rows,timeline)
    if len(allowed)<len(rows) and len(allowed)<2:
        return result
    rows = [deepcopy(row) for i,row in enumerate(rows) if i in allowed]
    if any(order(left)>=order(right) for left,right in zip(rows,rows[1:])):
        return result
    for side in (() if result.get('lineupRevision') else (0,1)):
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
    # A short trailing capture may just be the results screen, but never
    # reach past another combat or a gap to borrow a final inventory.
    tail = match['groups'][match['groups'].index(captures[rows[-1]['index']])+1:]
    at_end = not tail or (len(tail)==1 and not tail[0].get('captureGaps') and
                          not re.fullmatch('[2-9]-[12356]',str(tail[0].get('stage'))) and
                          not any(tail[0].get(k) for k in ('error','reviewFailed','captureUnavailable')) and
                          set(tail[0].get('frames',()))=={'first','last'} and
                          tail[0].get('frameTimes',{}).get('last',99)<10)
    final = (result.get('final') or {}) if at_end else {}
    if result.get('lineupRevision',0)<2 and not corroborate(rows,roster,final,captures,paused):
        return result
    if result.get('lineupRevision',0)<3 and not rematch_holders(rows,roster,paused):
        return result
    verified = {str(r['index']):r for r in rows}
    if defer and observations:
        # Reuse existing descriptors only for the same verified fights. The
        # optional pass can modify its targets, so never pass original rows.
        import appearance_bank
        textures, data, context, _ = observations
        local = {k:v for k,v in textures.items() if k in verified}
        appearance_bank.complete({'groups':verified},local,data,roster,paused,context)
        if paused():
            return result
    if not defer:
        from holder_continuity import complete
        if not complete(rows, roster, final, paused, captures=captures, previous=result.get('lineupRevision', 0)):
            return result
        from enemy_lineup import complete as complete_enemy
        if not complete_enemy(rows, roster, paused, captures=captures, observations=observations):
            return result
    return dict(result,lineupRevision=3 if defer else REVISION,groups={**groups,**verified})


def enrich(match, result, roster, paused=lambda:False, boards=(), *, defer=False, observations=None):
    try:
        return _enrich(match, result, roster, paused, boards, defer=defer, observations=observations)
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
