"""Post-match, camera-specific body descriptors. No frame access or I/O on capture."""
import base64
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path

import cv2
import numpy as np

MODEL = Path(__file__).with_name('appearance-weights.json')
WIDTHS = (2304,300)
LIMIT = 96
RACK_VISUAL = '장비 착용 기물 윤곽·색상 추정'


def features(rgb):
    # local_parts.crop starts seven pixels below the centre of the health bar.
    # Mask the top strip BEFORE computing gradients to exclude equipment icons.
    body = np.ascontiguousarray(rgb[23:75,8:68])
    gray = cv2.cvtColor(body,cv2.COLOR_RGB2GRAY)
    keypoints = [cv2.KeyPoint(x,y,size,0) for size in (3,6)
                 for y in (5,15,25,35,45) for x in (10,20,30,40,50)]
    desc = cv2.SIFT_create().compute(gray,keypoints)[1]
    desc = np.sqrt(desc / np.maximum(1,desc.sum(1,keepdims=True)))
    shape = desc.reshape(2,5,5,128)[:,1:4,1:4].reshape(-1)
    # Locally centred colour is less sensitive to arena lighting and team tint.
    blurred = cv2.GaussianBlur(body,(7,7),1.4).astype(np.float32)
    colours = cv2.resize(blurred[2:50,6:54],(10,10),interpolation=cv2.INTER_AREA)
    colours -= colours.mean((0,1),keepdims=True)
    return shape, colours.reshape(-1)


def normalize(x):
    return x/np.maximum(1e-5,np.linalg.norm(x,axis=1,keepdims=True))


def decode(doc,season,version):
    if (doc['schema'],doc['season'],doc['version'])!=(1,season,version):
        return

    def unpack(s,dtype,shape):
        a = np.frombuffer(base64.b64decode(s,validate=True),dtype).reshape(shape)
        if not np.isfinite(a).all() or np.max(np.abs(a.astype('f')))>255:
            raise ValueError('Invalid coefficients')
        return a

    banks = []
    for side in ('own','enemy'):
        group = doc[side]
        names = group['ids']
        if (not isinstance(names,list) or not 2<=len(names)<=100 or
                any(not isinstance(k,str) or not k for k in names) or len(set(names))!=len(names)):
            return
        params = []
        for width,head in zip(WIDTHS,group['heads'],strict=True):
            mean = unpack(head['mean'],'<f4',(1,width))
            scale = unpack(head['scale'],'<f4',(len(names),1))
            if (scale<=0).any() or (scale>.1).any():
                return
            params.append((mean,unpack(head['w'],'i1',(len(names),width))*scale))
        banks.append((names,params))
    return banks


@lru_cache(maxsize=1)
def load(season,version):
    try:
        if MODEL.stat().st_size<=800000:
            return decode(json.loads(MODEL.read_bytes()),season,version)
    except (OSError,KeyError,ValueError,TypeError,RecursionError):
        return


def classify(bank,descriptors):
    names,heads = bank
    scores = []
    for (mean,w),vectors in zip(heads,zip(*descriptors)):
        z = normalize(np.stack(vectors)-mean)
        scores.append(cv2.gemm(z,w,1,None,0,flags=cv2.GEMM_2_T))
    for shape,colour in zip(*scores):
        mix = shape+.55*colour
        best,other = np.argsort(-mix)[:2]
        yield (names[best],float(shape[best]),float(colour[best]),float(mix[best]-mix[other]),
               bool(best==shape.argmax()==colour.argmax()))


def compare(bank,queries,anchors):
    """Compare only with observations already identified in *other* rounds."""
    if not anchors:
        return [None]*len(queries)
    scores = []
    for k,(mean,_) in enumerate(bank[1]):
        left = normalize(np.stack([a[-1][k] for a in queries])-mean)
        right = normalize(np.stack([a[-1][k] for a in anchors])-mean)
        scores.append(cv2.gemm(left,right,1,None,0,flags=cv2.GEMM_2_T))
    out = []
    for (key,*_),shape,colour in zip(queries,*scores):
        valid = [j for j,(other,_,_) in enumerate(anchors) if other!=key]
        if len({anchors[j][1] for j in valid})<3:
            out.append(None)
            continue
        combined = .65*shape+.35*colour
        first = max(valid,key=combined.__getitem__)
        uid = anchors[first][1]
        margin = combined[first]-max(combined[j] for j in valid if anchors[j][1]!=uid)
        if (shape[first]>=.50 and colour[first]>=.40 and margin>=.10 and
                all(anchors[max(valid,key=v.__getitem__)][1]==uid for v in (shape,colour))):
            out.append((uid,shape[first]>=.58 and colour[first]>=.50 and margin>=.14))
        else:
            out.append(None)
    return out


def decide(prediction,peer,point,known,roster,context=None,*,equipped=False):
    from lineup_review import fits,lane
    uid,shape,colour,gap,agree = prediction
    hints = {s['id'] for s in point.get('suggestions',())}
    supported = known | hints
    strong = agree and shape>=.28 and colour>=.18 and gap>=.35
    if peer:
        name,clear = peer
        if name!=uid and strong:
            return
        if (not hints or name in hints) and (name in supported or
                (clear and fits(name,lane(point),roster)) or
                (name==uid and shape>=.18 and gap>=.10)):
            return name,'다른 교전의 윤곽·색상 대조 추정'
    if hints and uid not in hints:
        # A soft visual suggestion is weaker than an observed roster or cast.
        if (equipped and not peer and not context and agree and shape>=.45 and
                colour>=.15 and gap>=.40 and fits(uid,lane(point),roster)
                and not hints.intersection(known) and all(
                    s.get('basis')=='마나·외형' for s in point['suggestions'])):
            return uid,'착용자 윤곽·색상 일치 추정'
        return
    # Item effects can tint a body. Both heads must still rank it first,
    # with a clear silhouette, compatible lane and no competing witness.
    if (equipped and agree and shape>=.40 and colour>=.08 and gap>=.35
            and not peer and (not context or uid in context) and fits(uid,lane(point),roster)):
        return uid,RACK_VISUAL
    if (not equipped and agree and shape>=.50 and colour>=.10 and gap>=.42 and
            not peer and (not context or uid in context) and fits(uid,lane(point),roster)):
        return uid,'기물 윤곽·색상 일치 추정'
    # Between the two lane bands the range prior is undefined. Never apply
    # this exception to a contradictory lane, scout frame or off-board crop.
    if not peer and not hints and not context and agree and shape>=.55:
        if colour>=.10 and gap>=.40 and fits(uid,lane(point),roster):
            return uid,'기물 윤곽·색상 일치 추정'
        lo,hi = (.157,.193) if point['team'] else (.375,.415)
        if lo<point['y']<hi and colour>=.15 and gap>=.50 and uid in roster:
            return uid,'중앙열 윤곽·색상 일치 추정'
    if (context and agree and shape>=.23 and (colour>=.12 or (shape>=.30 and colour>=.10)) and gap>=.15
            and uid in context and fits(uid,lane(point),roster)):
        return uid,'복수 외형 모델·교전 대조 추정'
    if (strong and fits(uid,lane(point),roster) or
            (uid in supported and agree and shape>=.20 and colour>=.10 and gap>=.16) or
            (uid in known and hints=={uid} and shape>=.18 and gap>=.10)):
        return uid,'기물 윤곽·색상 모델 추정'


def second_copy(pred,peer,p,reference,roster,evidence,aspect):
    """Two separate bars in the same opening, scored independently."""
    from lineup_review import fits,lane
    uid,shape,colour,gap,agree = pred
    if (not agree or not reference or (peer and peer[0]!=uid)
            or (evidence and uid not in evidence) or not fits(uid,lane(p),roster)
            or any(s['id']!=uid for s in p.get('suggestions',()))):
        return False
    other,anchor = reference
    if (anchor[0]!=uid or lane(other)!=lane(p) or
            (abs(p['x']-other['x'])*aspect<.05 and abs(p['y']-other['y'])<.035)):
        return False
    return bool((shape>=.30 and colour>=.20 and gap>=.20) or
                (evidence and uid in evidence and anchor[4] and shape>=.23 and colour>=.16 and gap>=.12))


def trait_witness(row,point,prediction,peer,used,context,roster):
    """A stale roster hint can outlive a later placement of that unit."""
    uid,shape,colour,gap,agree = prediction
    if (point.get('team')!=0 or point.get('frame') or point.get('bannerOverlap')
            or not peer or peer[0]!=uid or not agree or shape<.50 or colour<.18 or gap<.42
            or uid in used or uid not in roster or 0 in row.get('confirmed',())):
        return False
    hints = point.get('suggestions')
    if (not hints or not all(h.get('basis')=='명단·외형' and h.get('id') in used for h in hints)
            or (context and context - used - {uid})):
        return False
    # Only the player's own panel is visible. A normal synergy or emblem
    # cannot stand in for a single-owner trait from this season's catalog.
    panel = row.get('traits') or {}
    traits = roster[uid].get('traits') or ()
    return (len(traits)>=2 and all(panel.get(t,0)>0 for t in traits)
            and any(t.endswith('_UniqueTrait') and panel.get(t)==1 and
                    sum(t in (unit.get('traits') or ()) for unit in roster.values())==1 for t in traits))


def _clear_pair(rack):
    """A faint third icon cannot vote for a wearer or invalidate two clear slots."""
    items = rack['items']
    seen = [m for m in items if not m.get('recovered')]
    return (len(items)==3 and len(seen)==2 and
            not any(m.get('fromResult') or m.get('frame') or m.get('later') for m in items) and
            all(type(m.get('similarity')) in (int,float) and .82<=m['similarity']<=1
                and 'Component_' not in m['id'] for m in seen))


def _proposals(groups,textures,roster,banks,paused,context):
    from local_parts import landmarks
    from formation_evidence import used_names
    from gear_evidence import GLOVES
    pending = defaultdict(list)
    for side in (1,0):
        bank = banks[side]
        if not set(bank[0])<=roster.keys():
            continue
        refs,targets = [],[]
        for key,views in textures.items():
            if paused():
                return {}
            row = groups[key]
            if not views:
                continue
            used = used_names(row,side)
            known = {u['id'] for u in row['teams'][side]}-used
            for team,x,y,pixels in views:
                if team!=side:
                    continue
                names,racks,points,invalid = landmarks(row,x,y,side)
                if invalid or len(points)!=1 or len(names)>1:
                    continue
                p = points[0]
                rack = racks[0] if racks else None
                mid = row['stage'][0] in '34'
                if names:
                    name = next(iter(names))
                    if name in roster:
                        refs.append((key,name,pixels,p))
                elif not rack or (not any(m['id'] in GLOVES for m in rack['items']) and
                                  (not any(m.get('recovered') for m in rack['items']) or _clear_pair(rack))):
                    targets.append((key,p,rack,known,used,mid,pixels))
        if not targets:
            continue
        # Keep high-value gaps first. The existing crops are reused, never
        # retained between matches or added to the global training set.
        targets.sort(key=lambda a:(not a[5],a[2] is None))
        queries,anchors = [],[]
        for key,p,rack,known,used,_,pixels in targets[:LIMIT]:
            if paused():
                return {}
            queries.append((key,p,rack,known,used,features(pixels)))
        for key,name,pixels,p in refs[:144]:
            if paused():
                return {}
            anchors.append((key,name,features(pixels)))
        peers = compare(bank,queries,anchors)
        votes = list(classify(bank,[q[-1] for q in queries]))
        wanted = {(q[0],v[0]) for q,v in zip(queries,votes) if v[0] in q[4]}
        # Reuse descriptors. Never let a new proposal certify another one.
        candidates = [(k,u,ref[3],feat) for (k,u,feat),ref in zip(anchors,refs) if (k,u) in wanted]
        witnesses = defaultdict(list)
        if candidates:
            for (k,u,point,_),v in zip(candidates,classify(bank,[a[-1] for a in candidates])):
                witnesses[k,u].append((point,v))
        for (key,p,rack,known,used,_),pred,peer in zip(queries,votes,peers):
            if paused():
                return {}
            evidence = context.get(key,{}).get((side,p['x'],p['y']))
            row = groups[key]
            # With a reconstructed slot, require the two independent visual
            # heads to agree without help from an item or a repeated pose.
            uncertain = rack and any(m.get('recovered') for m in rack['items'])
            if uncertain and (peer or pred[0] in used or not pred[4]):
                continue
            if pred[0] in used:
                refs_here = witnesses[key,pred[0]]
                if (len(refs_here)==1 and side not in row.get('confirmed',())
                        and second_copy(pred,peer,p,refs_here[0],roster,evidence,row['gear']['aspect'])):
                    pending[key,side,pred[0]].append((p,rack,'두 기물의 개별 외형·위치 대조 추정'))
                    continue
            vote = decide(pred,peer,p,known,roster,evidence,equipped=bool(rack))
            if uncertain and vote and vote[1]!=RACK_VISUAL:
                continue
            if not vote and side==0 and not rack and trait_witness(row,p,pred,peer,used,evidence,roster):
                vote = pred[0],'고유 특성·다른 교전 외형 대조 추정'
            if not vote:
                continue
            uid,reason = vote
            if (uid in used or uid not in roster or
                    (side in row.get('confirmed',()) and uid not in known) or
                    sum(u['id']==uid for u in row['teams'][side])>1):
                continue
            pending[key,side,uid].append((p,rack,reason))
    return pending


def complete(result,textures,data,roster,paused,context=None):
    """Optional last pass. Do not influence earlier evidence or research labels."""
    if not textures or paused() or not hasattr(cv2,'SIFT_create'):
        return
    try:
        banks = load(data.get('set'),data.get('dataVersion'))
        if not banks:
            return
        pending = _proposals(result['groups'],textures,roster,banks,paused,context or {})
    except (AttributeError,KeyError,TypeError,IndexError,ValueError,cv2.error):
        return
    if paused():
        return
    for (key,side,uid),hits in pending.items():
        if len(hits)!=1:
            continue
        p,rack,reason = hits[0]
        if rack:
            rack.update(unitId=uid,unitSource=reason)
        p.pop('suggestions',None)
        row = result['groups'][key]
        row.setdefault('bodyMatches',[]).append(dict(team=side,id=uid,x=p['x'],y=p['y'],
                                                       source=reason,equipped=bool(rack)))
