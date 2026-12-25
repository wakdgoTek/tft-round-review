"""Post-game only. Independent visual and rematch votes for unassigned tiles."""
import base64
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path

import cv2
import numpy as np

import body_vision as body
import enemy_vision as enemy
import opening_mana as mana
import board_cues
from PIL import Image
from recordings import compact_shop_button, combat_slot, excluded_frames

MODEL = Path(__file__).with_name('silhouette-weights.json')
SHAPE = '외형 모델·시작 마나 추정'
REPEAT = '재대결 외형·시작 마나 추정'


@lru_cache(maxsize=2)
def model(season, version):
    try:
        if MODEL.stat().st_size > 800_000:
            return None
        doc = json.loads(MODEL.read_bytes())
        if (doc['schema'], doc['season'], doc['version']) != (1, season, version):
            return None
        labels = doc['labels']
        if (not isinstance(labels, list) or not 8 <= len(labels) <= 440
                or not all(isinstance(k, str) for k in labels) or len(set(labels)) < 8):
            return None
        raw = base64.b64decode(doc['weights'], validate=True)
        weights = np.frombuffer(raw, np.int8).reshape(len(labels), enemy.DIM)
        return np.array(labels), body.unit_vectors(weights), enemy.central_vectors(weights)
    except (ValueError, OSError, TypeError, KeyError, RecursionError):
        return None


def capture(image, row, bars, covered):
    # Keep these occluded views separate from the primary recognizer. A partial
    # body alone is insufficient; it must also match combat or a second fight.
    poses = list(row['_opponents'])
    extra = []
    aspect = image.width/image.height
    scale = image.height/804
    for x,y in bars[1][:14]:
        a,b = x/image.width, y/image.height
        if not mana.lane(b) or abs(x-image.width/2) > 307*scale:
            continue
        if any(abs(p.x-a)*aspect < .006 and abs(p.y-b)<.006 for p in poses):
            continue
        if covered and abs(x-image.width/2) <= 157*scale and y < 144*scale:
            continue
        crop = image.crop((x-34*scale, y+8*scale, x+34*scale, y+76*scale))
        features = enemy.describe(np.asarray(crop.convert('RGB')))
        if features is not None:
            extra.append(body.Body(1,a,b,features))
    row['_partial'] = extra
    if '_readings' not in row:
        row['_gauges'] = mana.snapshot(image,bars[1],[])


DELAYED = '정지 위치·후속 외형·마나 추정'


def stationary(directory, group, slot, image, bars, row, data, strip):
    # A unit can still be fading in after its icons appear. At most one
    # additional crop pass; never transplant coordinates from a later frame.
    times = group.get('frameTimes', {})
    if slot not in times or not row.get('_trackable'):
        return
    candidates = [h for h in row['gear']['holders'] if h['team'] and .185<=h['y']<=.30
                  and len(h['items'])>=2 and not h.get('unitId')]
    if not candidates:
        return
    classifier = model(data.get('set'),data.get('dataVersion'))
    if classifier is None:
        return
    options = sorted((times[n],n) for n in (*enemy.OPENINGS,'planning')
                     if n in times and n in group['frames'] and 1<=times[n]-times[slot]<=2)
    if not options:
        return
    stamp,name = options[0]
    if name in excluded_frames(group):
        return
    for i,n in enumerate(group.get('reviewFrames',()),1):
        if times.get(n)==stamp and not combat_slot(group,i):
            return
    try:
        with Image.open(directory/f"{int(group['index'])}-{name}.jpg") as later:
            if later.size!=image.size or compact_shop_button(later):
                return
            new = board_cues.markers(later,equipment=True)
            scale = later.height/804
            if not enemy.stable(bars,new,scale):
                return
            a,b = row['_strip'],strip(later)
            if min(a.std(),b.std())<22 or cv2.matchTemplate(a,b[2:-2,3:-3],cv2.TM_CCOEFF_NORMED).max()<.92:
                return
            for h in candidates:
                x,y = round(h['x']*image.width), round(h['y']*image.height)
                near = [(u,v) for u,v in new[1] if abs(x-u)<=3*scale and abs(y-v)<=3*scale]
                if len(near)!=1:
                    continue
                u,v = near[0]
                def icons(im,cx,cy):
                    box = (cx-26*scale,cy+10*scale,cx+26*scale,cy+27*scale)
                    return np.asarray(im.crop(box).convert('L').resize((52,17)))
                first,last = icons(image,x,y),icons(later,u,v)
                if min(first.std(),last.std())<20 or cv2.matchTemplate(first,last,cv2.TM_CCOEFF_NORMED)[0,0]<.94:
                    continue
                fill = mana.fraction(later,u,v)
                if fill is None or fill<.18:
                    continue
                crop = later.crop((u-34*scale,v+8*scale,u+34*scale,v+76*scale))
                f = enemy.describe(np.asarray(crop.convert('RGB')))
                if f is None:
                    continue
                result = predict(body.Body(1,h['x'],h['y'],f),classifier)
                if result and result[1]>=.63:
                    row.setdefault('_stationary',[]).append((h,fill,result,name))
    except (OSError, ValueError, cv2.error):
        return


def predict(pose, classifier):
    if classifier is None:
        return None
    labels, full, center = classifier
    def maximum(views, weights):
        return cv2.gemm(views, weights, 1, None, 0, flags=cv2.GEMM_2_T).max(0)
    a = maximum(body.unit_vectors(pose.features), full)
    b = maximum(enemy.central_vectors(pose.features), center)
    uid = labels[a.argmax()]
    if labels[b.argmax()] != uid:
        return None
    other = labels != uid
    scores = (a+b)*.5
    score = scores[~other].max()
    if min(a.max(),b.max()) < .42 or score-scores[other].max() < .08:
        return None
    return str(uid), float(score)


def observations(row):
    gear = row['gear']
    marks = [q for f in ('bodyMatches','positionMatches') for q in row.get(f,()) if q['team']]
    for partial, items in [(False, row.get('_opponents',())), (True, row.get('_partial',()))]:
        for p in items:
            if not mana.lane(p.y):
                continue
            def here(q):
                return mana.same_point(q,p.x,p.y,gear['aspect'])
            racks = [h for h in gear['holders'] if h['team'] and here(h)]
            names = [q['id'] for q in marks if here(q) and not q.get('frame')]
            if len(racks)>1 or len(names)>1 or any(here(q) and q.get('frame') for q in marks):
                continue
            rack = racks[0] if racks else None
            if rack:
                if any('ThiefsGloves' in x['id'] or x['id'].endswith('_Emblem') for x in rack['items']):
                    continue
                if rack.get('unitId'):
                    names.append(rack['unitId'])
            fills = [v for x,y,v in row.get('_readings',row.get('_gauges',()))
                     if abs(p.x-x)*gear['aspect']<.006 and abs(p.y-y)<.006]
            if len(fills)!=1 or len(set(names))>1:
                continue
            yield p, rack, fills[0], next(iter(names),None), partial


def repeat_vote(obs, peer, uid, stats, visual, equipment_fits):
    p, h, fill, _, partial = obs
    q, a, other, _, clipped = peer
    if abs(p.y-q.y)>.056 or mana.lane(p.y)!=mana.lane(q.y):
        return
    if not enemy.shape_fits(stats,p.y,fill) or not enemy.shape_fits(stats,q.y,other):
        return
    if h and a:
        left,right = [[item['id'] for item in holder['items']] for holder in (h,a)]
        if not (equipment_fits(left,right) or equipment_fits(right,left)):
            return
    scores = enemy.opening_similarity(p,q,.47)
    if scores is None:
        return
    full, core = scores
    # A completed component and a strong central silhouette can corroborate
    # a backliner whose gear row has changed since a prior fight.
    if h and a and h['items'] and a['items'] and core>=.65 and full>=.48:
        return float(core)
    if (visual and visual[0]==uid and full>=.58 and core>=.48 and fill
            and not partial and not clipped):
        return float(full)
    if min(scores)>=.69:
        return float(min(scores))


def complete(groups, pairs, casts, roster, data, paused, equipment_fits):
    """Take a snapshot before voting. Guesses cannot spread through a chain."""
    classifier = model(data.get('set'),data.get('dataVersion'))
    rows = list(groups.values())
    snapshots = [list(observations(r)) if r.get('_trackable') else [] for r in rows]
    predictions = {}
    def classify(pose):
        if id(pose) not in predictions:
            predictions[id(pose)] = predict(pose,classifier)
        return predictions[id(pose)]

    for i,(key,row) in enumerate(groups.items()):
        if paused():
            return
        squad = row['teams'][1]
        known = Counter(u['id'] for u in squad)
        used = {h.get('unitId') for h in row['gear']['holders'] if h['team']}
        used.update(m['id'] for f in ('positionMatches','bodyMatches') for m in row.get(f,()) if m['team'])
        proposals = defaultdict(list)
        for ob in snapshots[i]:
            p,h,fill,placed,partial = ob
            if placed or fill is None:
                continue
            visual = classify(p)
            votes = {}
            if visual:
                uid, strength = visual
                if uid in roster and enemy.shape_fits(roster[uid]['stats'],p.y,fill):
                    cast = casts[key][uid]==1 and known[uid]==1
                    if (cast and strength>=.47) or (not partial and strength>=.51 and fill>=.16):
                        votes[uid] = (SHAPE,strength,None)
            for j in pairs.get(i,()):
                for peer in snapshots[j]:
                    uid = peer[3]
                    # Two independent visual votes can agree without a
                    # pre-existing local gallery. Do not reuse new labels.
                    if uid is None and visual and fill>=.18 and not partial and not peer[4]:
                        peer_vote = classify(peer[0])
                        if (peer_vote and peer_vote[0]==visual[0] and peer_vote[1]>=.51
                                and visual[1]>=.45 and peer[2] is not None and abs(peer[2]-fill)<.03):
                            uid = visual[0]
                    if uid not in roster or uid in used:
                        continue
                    score = repeat_vote(ob,peer,uid,roster[uid]['stats'],visual,equipment_fits)
                    if score:
                        votes[uid] = (REPEAT,score,(rows[j],peer[0]))
            if len(votes)!=1:
                continue
            uid,(source,score,ref) = next(iter(votes.items()))
            if (uid in used or known[uid]>1 or casts[key][uid]>1
                    or (not known[uid] and 1 in row.get('confirmed',()))):
                continue
            proposals[uid].append((p,h,fill,source,score,ref))
        rejected = set()
        # Distinct nonzero starting mana on a repeated pair can identify
        # twins. Require a spell in the independently matched fight, the same
        # two silhouettes and one clear peer. Do not use these to label gear.
        twins = []
        for u in squad:
            if u.get('source')!='같은 전열 마나·재대결 스킬 추정' or u['id'] in used:
                continue
            uid = u['id']
            ratio = mana.expected(roster[uid]['stats'])
            if not ratio or ratio<.18:
                continue
            matches = [p for p,h,v,label,partial in snapshots[i] if not h and not label and not partial
                       and mana.lane(p.y)=='front' and v and abs(v-ratio)<.012]
            if len(matches)!=2 or abs(matches[0].y-matches[1].y)>.009:
                continue
            same = enemy.opening_similarity(*matches,.75)
            if not same or same[1]<.75:
                continue
            refs = []
            for j in pairs.get(i,()):
                if not any(q['id']==uid and q['source']=='교전 스킬 추정' for q in rows[j]['teams'][1]):
                    continue
                for peer,h,v,label,_ in snapshots[j]:
                    if h or label or mana.lane(peer.y)!='front' or (v is not None and abs(v-ratio)>.035):
                        continue
                    if all(enemy.similar_openings(p,peer) for p in matches):
                        refs.append((j,peer))
            if len(refs)!=1 or any(abs(q.x-p.x)<.004 and abs(q.y-p.y)<.005
                               for choices in proposals.values() for q,*_ in choices for p in matches):
                continue
            twins.append((uid,matches))
        for h,fill,(uid,score),name in row.get('_stationary',()):
            if (uid in used or uid not in roster or known[uid]>1 or h.get('unitId')
                    or not known[uid] and 1 in row.get('confirmed',())):
                continue
            readings = [v for x,y,v in row.get('_readings',row.get('_gauges',()))
                        if mana.same_point(h,x,y,row['gear']['aspect'])]
            if (len(readings)!=1 or readings[0] is None or abs(readings[0]-fill)>.02
                    or not enemy.shape_fits(roster[uid]['stats'],h['y'],fill)):
                continue
            if any(mana.same_point(m,h['x'],h['y'],row['gear']['aspect']) for f in ('bodyMatches','positionMatches')
                   for m in row.get(f,()) if m['team']):
                continue
            conflicts = [other for other,vs in proposals.items() for v in vs if v[1] is h]
            if conflicts:
                for other in conflicts:
                    if other!=uid:
                        rejected.add(other)
                continue
            proposals[uid].append((body.Body(1,h['x'],h['y'],None),h,fill,DELAYED,score,name))
        if len(twins)==1 and len(squad)<row['bars'][1] and 1 not in row.get('confirmed',()):
            uid,matches=twins[0]
            if uid not in proposals:
                source='동일 기물 2명 · 외형·마나·재대결 스킬 추정'
                squad.append(dict(id=uid,source=source))
                row.setdefault('bodyMatches',[]).extend(dict(team=1,id=uid,x=round(p.x,5),y=round(p.y,5),
                    equipped=False,source=source) for p in matches)
        extra = sum(not known[u] and len(v)==1 for u,v in proposals.items())
        for uid, choices in proposals.items():
            if uid in rejected or len(choices)!=1:
                continue
            p,h,fill,source,score,ref = choices[0]
            if not known[uid]:
                if len(squad)+extra>row['bars'][1]:
                    continue
                squad.append(dict(id=uid,source=source))
                extra -= 1
            if h:
                h.update(unitId=uid, unitSource=source, openingMana=round(fill*100))
                if source==DELAYED:
                    h['witness'] = dict(index=row['index'],stage=row['stage'],frame=ref,
                        capture=row['gear']['capture'],aspect=row['gear']['aspect'],x=p.x,y=p.y)
                elif ref:
                    origin,q = ref
                    h['witness'] = dict(index=origin['index'],stage=origin['stage'],
                        capture=origin['gear']['capture'],aspect=origin['gear']['aspect'],x=q.x,y=q.y)
            row.setdefault('bodyMatches',[]).append(dict(team=1,id=uid,x=round(p.x,5),y=round(p.y,5),
                source=source,equipped=bool(h),similarity=round(score,3)))
