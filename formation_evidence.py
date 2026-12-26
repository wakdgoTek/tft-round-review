"""Post-game only. Match intact starting bars to independent lineup evidence.

No cross-player slot propagation. All features are transient, and votes are
collected before any decision is written to the review.
"""
from collections import defaultdict
from dataclasses import dataclass

import cv2
import numpy as np

import formation_model
import gear_evidence
import local_parts
import opening_mana


def gauge(image, x, y, side):
    """Reject tall player bars, partial health and disconnected blue sparkle."""
    s = image.height / 804
    patch = image.crop((x-24*s,y-3*s,x+24*s,y+11*s)).resize((48,14))
    r,g,b = np.asarray(patch.convert('RGB'),np.int16).transpose(2,0,1)
    main,other = (r,g) if side else (g,r)
    stripe = ((main-other>38)&(main-b>32)&(main>88)).sum(1)
    solid = np.flatnonzero(stripe>=39)
    if not len(solid) or solid[0]>4 or solid[-1]>7 or len(solid)>6:
        return None
    blue = (b-r>46)&(b>=99)&(g>62)
    dark = (r<65)&(g<74)&(b<110)
    values = []
    for j in range(max(6,solid[-1]+1),12):
        count = int(blue[j].sum())
        if (blue[j]|dark[j]).sum()<43 or count>=43:
            continue
        if count and (count<4 or not blue[j,:3].any() or blue[j,count+3:].any()):
            continue
        values.append(count)
    values.sort(reverse=True)
    if len(values)<2 or values[0]-values[1]>4:
        return None
    return values[0]/48


def observe(image, bars):
    return [(side,x/image.width,y/image.height,gauge(image,x,y,side))
            for side,markers in enumerate(bars) for x,y in markers[:14]]


@dataclass
class Slot:
    point: dict
    rack: dict | None
    uid: str | None
    fill: float | None
    gear: frozenset
    scores: dict | None = None
    peer: str | None = None


def snapshot(row, side):
    slots = []
    for team,x,y,fill in row.get('_formation', ()):
        if side!=team:
            continue
        names,racks,points,invalid = local_parts.landmarks(row,x,y,side)
        if invalid or len(names)>1 or len(points)!=1:
            continue
        h = racks[0] if racks else None
        gear = frozenset(m['id'] for m in h['items'] if m.get('similarity',0)>=.78
                         and not m.get('recovered') and 'Component_' not in m['id']) if h else frozenset()
        if gear & gear_evidence.GLOVES:
            gear = frozenset()
        slots.append(Slot(points[0],h,next(iter(names),None),fill,gear))
    return slots


def sequence(row):
    s = row['stage']
    return 5*int(s[0])+'12356'.index(s[-1])


def used_names(row,side):
    return ({m['id'] for f in ('bodyMatches','positionMatches') for m in row.get(f,()) if m['team']==side}
            | {h['unitId'] for h in row['gear']['holders'] if h['team']==side and h.get('unitId')})


def mana_vote(slot, slots, known, roster, side):
    value = slot.fill
    if value is None or value<.14:
        return None
    rear = slot.point['y'] < .16 if side else slot.point['y']>.41
    if any(s is not slot and not s.uid and s.fill is not None and abs(s.fill-value)<.032
           and (s.point['y']<.16 if side else s.point['y']>.41)==rear for s in slots):
        return None
    fits = []
    for uid in known:
        stats = roster[uid]['stats']
        ratio = opening_mana.expected(stats)
        if not ratio or not stats.get('range') or (stats['range']>=4)!=rear:
            continue
        fits.append((abs(ratio-value),uid))
    fits.sort()
    if not fits or fits[0][0]>.036 or (len(fits)>1 and fits[1][0]-fits[0][0]<.032):
        return None
    return fits[0][1]


def trace(slot, i, rows, snapshots, neighbors, side):
    """Only compare allied adjacent fights or rematches corroborated upstream."""
    votes = defaultdict(list)
    p = slot.point
    for j in neighbors:
        for ref in snapshots[j]:
            if not ref.uid:
                continue
            q = ref.point
            anchor = abs(p['x']-q['x'])*rows[i]['gear']['aspect']<.021 and abs(p['y']-q['y'])<.032
            if slot.fill is not None and ref.fill is not None and abs(slot.fill-ref.fill)>.08:
                continue
            agree = slot.fill is not None and ref.fill is not None and abs(slot.fill-ref.fill)<.038
            shared = slot.gear & ref.gear
            if slot.gear and ref.gear and not shared:
                continue
            if not anchor and len(shared)<2:
                continue
            if side and not shared:
                continue
            if shared or (anchor and agree):
                votes[ref.uid].append((j,len(shared),agree,anchor))
    return votes


def classify(rows, snapshots, side, model, paused):
    if not model or not hasattr(cv2,'SIFT_create'):
        return
    tasks,anchors = [],[]
    for row,slots in zip(rows,snapshots):
        for team,x,y,pixels in row.get('_textures',()):
            if paused():
                return
            if side!=team:
                continue
            choices = [s for s in slots if opening_mana.same_point(s.point,x,y,row['gear']['aspect'])]
            if len(choices)!=1:
                continue
            if not choices[0].uid:
                tasks.append((choices[0],pixels))
            elif side and len(anchors)<128:
                anchors.append((choices[0],pixels))
    # Never promote this pass's own output into the reference gallery.
    local = None
    if tasks and len({s.uid for s,_ in anchors})>=3:
        vectors = []
        for _,pixels in anchors:
            if paused():
                return
            vectors.append(formation_model.describe(pixels))
        fields = formation_model.project(np.stack(vectors),*model[:2])
        labels = [(side,s.uid) for s,_ in anchors]
        local = (*model[:2],labels,fields[:,:,1:5,1:4].copy().reshape(len(labels),-1))
    for start in range(0,min(len(tasks),128),16):
        if paused():
            return
        batch = tasks[start:start+16]
        desc = np.stack([formation_model.describe(pixels) for _,pixels in batch])
        for (slot,_),scores in zip(batch,formation_model.scores(desc,model,side)):
            slot.scores = scores
        if local:
            for (slot,_),scores in zip(batch,formation_model.scores(desc,local,side)):
                top,next_best = sorted(scores,key=scores.get,reverse=True)[:2]
                if scores[top]>=.42 and scores[top]-scores[next_best]>=.02:
                    slot.peer = top


def appearance(slot,known,roster,side,nearby):
    scores = slot.scores
    if not scores or len(scores)<2:
        return None
    uid,rival = sorted(scores,key=scores.get,reverse=True)[:2]
    if uid not in roster:
        return None
    value,gap = scores[uid],scores[uid]-scores[rival]
    stats = roster[uid]['stats']
    ratio = opening_mana.expected(stats)
    match = ratio and slot.fill is not None and abs(slot.fill-ratio)<.041
    if slot.fill is not None and ratio is not None and abs(slot.fill-ratio)>.11 and not slot.gear:
        return None
    if uid in known and ((value>=.54 and gap>=.09) or (value>=.43 and gap>=.022 and match)):
        return uid
    if side and uid==slot.peer and value>=.50 and gap>=.035 and (match or slot.fill==ratio==0):
        return uid
    if uid in nearby and value>=.57 and gap>=.08 and (match or gap>=.16):
        return uid
    if match and value>=.61 and gap>=.13:
        return uid
    if value>=.77 and gap>=.23 and (match or slot.fill==ratio==0):
        return uid


def distinctive_mana(slot, slots, roster):
    """Only rescue a clear nonzero gauge with a unique, compatible visual lead."""
    scores = slot.scores
    if not scores or len(scores)<2 or slot.fill is None or slot.fill<.20:
        return
    lane = opening_mana.lane(slot.point['y'])
    if not lane or any(s is not slot and s.fill is not None and abs(s.fill-slot.fill)<.04
                       and opening_mana.lane(s.point['y'])==lane for s in slots):
        return
    if slot.rack and any(m.get('recovered') or m['id'] in gear_evidence.GLOVES
                         for m in slot.rack['items']):
        return
    uid = max(scores,key=scores.get)
    if scores[uid]<.50:
        return
    # Check the runner-up even if the modal pose has a high score. A similar
    # champion with matching starting mana makes the square ambiguous.
    for name,score in scores.items():
        if scores[uid]-score>=.09:
            continue
        stats = roster.get(name,{}).get('stats',{})
        ratio = opening_mana.expected(stats)
        reach = stats.get('range')
        if ratio is None or not reach:
            return
        fits = reach>=4 if lane=='rear' else reach<=2
        if name==uid:
            if not fits or abs(ratio-slot.fill)>.025:
                return
        elif fits and abs(ratio-slot.fill)<.075:
            return
    return uid


def complete_set(slot, *, allow_recovered=False):
    items = (slot.rack or {}).get('items',())
    if len(items)!=3 or any((m.get('recovered') and not allow_recovered)
                            or m.get('similarity',0)<.71 for m in items):
        return frozenset()
    ids = frozenset(m['id'] for m in items if 'Component_' not in m['id'])
    return ids if len(ids)==3 and not ids & gear_evidence.GLOVES else frozenset()


def returning_owner(slot,i,snapshots,neighbors,known):
    """Rare complete item sets must be unique and agree with another signal."""
    signature = complete_set(slot,allow_recovered=True)
    if not signature:
        return None
    same = [(j,s) for j,slots in enumerate(snapshots) if j!=i for s in slots
            if s.uid and complete_set(s)==signature]
    if len({s.uid for _,s in same})!=1:
        return None
    uid = same[0][1].uid
    linked = [s for j,s in same if j in neighbors]
    if len({j for j,s in same if j in neighbors})>=2:
        return uid
    # A restored third icon requires two independently read complete rematches.
    if not complete_set(slot):
        return None
    if uid in known and (linked or len({j for j,_ in same})>=2):
        return uid
    # A second independent complete set can corroborate a rematch.
    others = {complete_set(s) for s in snapshots[i]}-{signature,frozenset()}
    if any(others.intersection(complete_set(s) for s in snapshots[j] if s.uid and s.uid!=uid)
           for j,_ in same):
        return uid
    pose = slot.peer==uid and slot.scores and max(slot.scores,key=slot.scores.get)==uid
    if (uid in known or pose) and any(abs(s.point['x']-slot.point['x'])<.012 and
                                     abs(s.point['y']-slot.point['y'])<.03 for _,s in same):
        return uid


def stable_ally(slot,i,rows,snapshots,known,roster):
    # A unique missing name must keep matching one unresolved cell through
    # several complete friendly lineups. Never fill a board by elimination alone.
    if slot.fill is None or not known:
        return None
    candidates = set(known)
    witnesses = 0
    for j in range(max(0,i-4),min(len(rows),i+5)):
        if abs(sequence(rows[i])-sequence(rows[j]))!=abs(j-i):
            continue
        cells = [s for s in snapshots[j]
                 if abs(slot.point['x']-s.point['x'])*rows[i]['gear']['aspect']<.02
                 and abs(slot.point['y']-s.point['y'])<.027]
        if len(cells)!=1:
            continue
        ref = cells[0]
        if ref.fill is None or abs(ref.fill-slot.fill)>.038:
            continue
        if ref.gear and slot.gear and not ref.gear & slot.gear:
            continue
        if ref.uid:
            if ref.uid not in candidates:
                return None
            candidates = {ref.uid}
            witnesses += 1
            continue
        rest = {u['id'] for u in rows[j]['teams'][0]}-used_names(rows[j],0)
        blanks = [s for s in snapshots[j] if not s.uid]
        if len(rest)!=len(blanks) or not rest:
            continue
        candidates &= rest
        if not candidates:
            return None
        if len(rest)==1:
            witnesses += 1
    if witnesses<2 or len(candidates)!=1:
        return None
    uid = candidates.pop()
    expected = opening_mana.expected(roster[uid]['stats'])
    if expected is not None and abs(slot.fill-expected)<.04:
        return uid


def choose(slot, i, rows, snapshots, neighbors, side, known, roster, nearby):
    vote = mana_vote(slot,snapshots[i],known,roster,side)
    support = trace(slot,i,rows,snapshots,neighbors,side)
    hints = {m['id'] for m in slot.point.get('suggestions',())}
    candidates = set()
    visual = appearance(slot,known,roster,side,nearby)
    if visual:
        candidates.add(visual)
    repeated = (returning_owner(slot,i,snapshots,neighbors,known) if side else
                stable_ally(slot,i,rows,snapshots,known,roster))
    if repeated:
        candidates.add(repeated)
    if vote and (not side or vote in hints or vote in support or vote in nearby):
        candidates.add(vote)
    for uid,refs in support.items():
        if uid not in known and not (side and uid in nearby and
                sum(n>=2 and (match or same) for _,n,match,same in refs)>=2):
            continue
        if vote and vote!=uid:
            continue
        before = any(j<i for j, *_ in refs)
        after = any(j>i for j, *_ in refs)
        if (any(n>=2 and (match or same) for _,n,match,same in refs)
                or any(n and same and (match or uid in hints) for _,n,match,same in refs)
                or (not side and before and after and len(support)==1)):
            candidates.add(uid)
    if not candidates and side and not hints:
        distinct = distinctive_mana(slot,snapshots[i],roster)
        if distinct:
            return distinct, '개전 마나·사거리·외형 추정'
    if len(candidates)!=1:
        return None
    uid = candidates.pop()
    if hints and uid not in hints and uid not in support and uid not in (visual,repeated):
        return None
    if uid==visual:
        return uid, '외형 모델·교전 대조 추정'
    if uid==repeated:
        return uid, '반복 장비·재대결 추정' if side else '연속 명단·위치 대조 추정'
    return uid, ('시작 마나·명단 대조 추정' if vote else '교전 간 장비·배치 대조 추정')


def complete(groups, roster, tracks, paused, model=None, context=None):
    rows = list(groups.values())
    for side in (0,1):
        if paused():
            return
        snapshots = [snapshot(row,side) for row in rows]
        classify(rows,snapshots,side,model,paused)
        for i,row in enumerate(rows):
            if paused():
                return
            if not snapshots[i]:
                continue
            names = {u['id'] for u in row['teams'][side] if u['id'] in roster}
            used = used_names(row,side)
            known = names-used
            neighbors = ([link[0] for link in tracks.get(i,())] if side else
                [j for j in range(max(0,i-2),min(len(rows),i+3)) if j!=i
                 and abs(sequence(row)-sequence(rows[j]))==abs(i-j)])
            nearby = {u['id'] for j in neighbors for u in rows[j]['teams'][side]}
            nearby.update(s.uid for j in neighbors for s in snapshots[j] if s.uid)
            nearby -= used
            pending = defaultdict(list)
            for slot in snapshots[i]:
                if slot.uid:
                    continue
                if context is not None and slot.scores:
                    # Save only corroborated candidates in memory for the last pass.
                    p = slot.point
                    choices = sorted(slot.scores,key=slot.scores.get,reverse=True)[:2]
                    supported = {uid for uid in choices if slot.scores[uid]>=.48 and
                                 (uid==slot.peer or uid in nearby or uid in known)}
                    if supported:
                        context.setdefault(str(row['index']),{})[side,p['x'],p['y']] = supported
                choice = choose(slot,i,rows,snapshots,neighbors,side,known,roster,nearby)
                if choice:
                    uid,source = choice
                    if uid not in roster or uid in used or (side in row.get('confirmed',()) and uid not in names):
                        continue
                    pending[uid].append((slot,source))
            for uid,hits in pending.items():
                if len(hits)!=1:
                    continue
                slot,source = hits[0]
                if slot.rack:
                    slot.rack.update(unitId=uid,unitSource=source)
                p = slot.point
                p.pop('suggestions',None)
                row.setdefault('bodyMatches',[]).append(dict(team=side,id=uid,x=p['x'],y=p['y'],
                    equipped=bool(slot.rack),source=source))
