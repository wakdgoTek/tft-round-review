"""Post-match recognition by spatially consistent votes from small body regions."""
import base64
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path

import cv2
import numpy as np
import opening_mana as mana


MODEL = Path(__file__).with_name('part-weights.json')
RANK = 48
LIMIT = 512
XY = np.array([(x,y) for y in range(9) for x in range(9)], np.int16)
PRIOR = np.exp(-((XY[:,0]-4)**2 + (XY[:,1]-3)**2)/14).astype(np.float32)
SOURCE = '국소 외형 대조 추정'
REPEAT = '다른 교전·외형 대조 추정'


def crop(image, x, y):
    z = image.height/804
    return np.asarray(image.crop((x-38*z,y+7*z,x+38*z,y+87*z)).convert('RGB').resize((76,80)))


def parts(rgb):
    # Fixed upright patches avoid orientation flips on animated limbs.
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    points = [cv2.KeyPoint(x,y,3,0) for y in range(22,71,6) for x in range(14,63,6)]
    desc = cv2.SIFT_create().compute(gray,points)[1]
    desc = np.sqrt(desc/np.maximum(desc.sum(1,keepdims=True),1))
    def pool(a):
        return cv2.GaussianBlur(a,(9,9),2.1)[22:71:6,14:63:6].reshape(81,3)
    pixels = rgb.astype(np.float32)
    energy = pool(np.abs(pixels-cv2.GaussianBlur(pixels,(11,11),3))).sum(1)
    # Quantize colour as a coarse agreement check, not a champion identifier.
    colour = np.clip(np.rint(pool(pixels)/24),0,11).astype(np.uint8)
    return desc,colour,np.minimum(1,energy/32)


def project(raw, mean, basis):
    x = np.einsum('...i,ji->...j', raw-mean, basis)
    x /= np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1e-6)
    return x


@dataclass
class Bank:
    ids: list
    mean: np.ndarray
    basis: np.ndarray
    vectors: np.ndarray
    colours: np.ndarray


def decode(doc, season, version):
    if (doc['schema'],doc['season'],doc['version']) != (1,season,version):
        return None
    ids = doc['labels']
    if (not isinstance(ids,list) or not 4<=len(ids)<=LIMIT
            or not all(isinstance(k,str) and k for k in ids) or len(set(ids))<2):
        return None
    def array(key, dtype, shape):
        a = np.frombuffer(base64.b64decode(doc[key],validate=True),dtype).reshape(shape)
        if not np.isfinite(a).all() or (dtype=='<f4' and np.max(np.abs(a))>2):
            raise ValueError('Invalid part weights')
        return a
    return Bank(ids,array('mean','<f4',(1,128)),array('basis','<f4',(RANK,128)),
                array('vectors','i1',(len(ids),81,RANK)).astype(np.float32)/160,
                array('colours','u1',(len(ids),81,3)))


@lru_cache(maxsize=1)
def load(season,version):
    try:
        if MODEL.stat().st_size <= 3_000_000:
            return decode(json.loads(MODEL.read_bytes()),season,version)
    except (OSError,TypeError,ValueError,KeyError,RecursionError):
        pass
    return None


def encode(pixels, bank):
    desc,colour,energy = parts(pixels)
    return project(desc, bank.mean, bank.basis),colour,energy


def compare(query, vectors, colours):
    """Each matched patch votes for a translation. Ignore isolated background edges."""
    v,c,energy = query
    totals = np.zeros(len(vectors), np.float32)
    for start in range(0,len(vectors),64):
        batch = vectors[start:start+64]
        s = np.einsum('ik,jk->ij',v,batch.reshape(-1,RANK),optimize=False)
        q,t = np.nonzero(s>.54)
        off = XY[q]-XY[t%81]
        keep = np.max(np.abs(off),axis=1)<=3
        q,t,off = q[keep],t[keep],off[keep]
        j,b = t//81,t%81
        dc = np.sum((c[q].astype(np.float32)-colours[start+j,b])**2,axis=1)
        votes = (s[q,t]-.54)**2*np.sqrt(PRIOR[q]*PRIOR[b])*energy[q]/(1+.36*dc)
        hist = np.zeros((len(batch),9,9),np.float32)
        np.add.at(hist,(j,off[:,0]+4,off[:,1]+4),votes)
        pooled = hist[:,1:8,1:8]+.45*(hist[:,:7,1:8]+hist[:,2:,1:8]+hist[:,1:8,:7]+hist[:,1:8,2:])
        totals[start:start+len(batch)] = 4*pooled.max((1,2))
    return totals


def collect(row,image,bars):
    if not row.get('_scene'):
        return
    row['_parts'] = [(x/image.width, y/image.height, crop(image,x,y)) for x,y in bars[1][:14]
                     if .06 <= y/image.height <= .305 and abs(x-image.width/2)<.39*image.height]


def landmarks(row, x, y, side=1):
    gear = row['gear']
    def near(m):
        return m['team']==side and mana.same_point(m,x,y,gear['aspect'])
    racks = [h for h in gear['holders'] if near(h)]
    marks = [m for k in ('bodyMatches','positionMatches') for m in row.get(k,()) if near(m)]
    names = {m['id'] for m in marks if not m.get('frame')}
    names.update(h['unitId'] for h in racks if h.get('unitId'))
    points = [p for p in gear.get('points',()) if near(p)]
    invalid = (len(racks)>1 or len(points)>1 or any(m.get('frame') for m in marks+racks)
               or any(not h.get('items') for h in racks))
    return names, racks, points, invalid


def maxima(ids, scores):
    best = {}
    for uid,s in zip(ids,scores):
        best[uid] = max(best.get(uid,0.),float(s))
    return best


def choose(gallery, repeat, known, unplaced, stats, fill, y, rack, hints):
    """Separate identity from location. A single spell alone cannot move a holder."""
    front = mana.lane(y)
    def compatible(u):
        distance = stats[u].get('range') or 0
        return (front=='front' and 0<distance<=2) or (front=='rear' and distance>=4)
    def gauge(u):
        expected = mana.expected(stats[u])
        return fill is not None and expected is not None and abs(expected-fill)<.04
    certain = [u for u in unplaced if compatible(u) and gauge(u)]
    if (rack and len(certain)==1 and certain[0] in hints and gallery.get(certain[0],0)>=.55
            and gallery[certain[0]] >= .70*max(gallery.values())):
        return certain[0], '스킬·장비 위치·외형 추정'
    if rack and len(certain)==1 and fill and fill>=.12 and gallery.get(certain[0],0)>=.06:
        return certain[0], '교전 명단·마나·외형 추정'
    if rack and len(certain)>1:
        best,other = sorted((gallery.get(u,0.),u) for u in certain)[-2:][::-1]
        if best[0]>=.35 and best[0]>2*other[0]:
            return best[1], '교전 명단·마나·외형 추정'
    ranked = {}
    for uid in gallery.keys() | repeat.keys():
        if uid not in stats:
            continue
        a,b = gallery.get(uid,0.), repeat.get(uid,0.)
        value = a+.8*min(3.,b)
        if uid in known:
            value += .25 if uid in unplaced else .08
        if gauge(uid) and compatible(uid):
            value += .33 if fill else .13
        if uid in hints:
            value += .4
        ranked[uid] = value
    if len(ranked)<2:
        return None
    first,second = sorted(ranked,key=lambda k:(-ranked[k],k))[:2]
    score = ranked[first]
    gap = score-ranked[second]
    a,b = gallery.get(first,0.),repeat.get(first,0.)
    # Similar items can dominate the appearance of two unrelated units.
    # Require an independent cue before attaching an inventory to a name.
    if rack and not (first in known or (fill and gauge(first) and compatible(first))
                     or (a>=.75 and b>=1.25)):
        return None
    if first in unplaced and compatible(first) and max(a,b)>=.31 and gap>=.10:
        return first, '교전 명단·국소 외형 추정'
    if b>=1.35 and gap>=.38 and (a>=.30 or first in known or b>=2.4):
        return first, REPEAT
    if rack and a>=.40 and gap>=.20 and gauge(first) and compatible(first):
        return first, SOURCE
    if a>=.46 and gap>=.23 and score>=.70 and (a>=.90 or gap>=.30 or b>=.28):
        return first, REPEAT if b>=.50 else SOURCE
    return None


def complete(groups, data, roster, paused):
    if paused():
        return
    bank = load(data.get('set'),data.get('dataVersion'))
    if not bank or not set(bank.ids)<=roster.keys():
        return
    stats = {k:u.get('stats',{}) for k,u in roster.items()}
    # Freeze all anchors before scoring. A newly proposed ID never becomes a
    # training example, including in a later round of this match.
    anchors, todo = [], []
    for key,row in groups.items():
        if not row['gear'].get('aspect'):
            continue
        for x,y,rgb in row.get('_parts',()):
            if paused():
                return
            names,racks,points,invalid = landmarks(row,x,y)
            if invalid or len(names)>1:
                continue
            if names:
                if len(anchors)<160:
                    anchors.append((key,next(iter(names)),encode(rgb,bank)))
            elif len(todo)<128:
                todo.append((key,x,y,rgb,racks,points))
    if anchors:
        vectors = np.stack([a[2][0] for a in anchors])
        colours = np.stack([a[2][1] for a in anchors])
    pending = {}
    for key,x,y,rgb,racks,points in todo:
        if paused():
            return
        row = groups[key]
        known = [u['id'] for u in row['teams'][1]]
        used = {m['id'] for k in ('bodyMatches','positionMatches') for m in row.get(k,()) if m['team']==1}
        used.update(h.get('unitId') for h in row['gear']['holders'] if h['team']==1)
        query = encode(rgb,bank)
        if np.count_nonzero(query[2]>.55)<20:
            continue
        gallery = maxima(bank.ids,compare(query,bank.vectors,bank.colours))
        repeat = {}
        if anchors:
            sims = compare(query,vectors,colours)
            repeat = maxima([uid for _,uid,_ in anchors],
                            [s if other!=key else 0. for (other,_,_),s in zip(anchors,sims)])
        aspect = row['gear']['aspect']
        fills = [f for a,b,f in row.get('_readings',()) if abs(x-a)*aspect<.006 and abs(y-b)<.006]
        fill = fills[0] if len(fills)==1 else None
        hints = {s['id'] for p in points for s in p.get('suggestions',())}
        choice = choose(gallery,repeat,set(known),set(known)-used,stats,fill,y,bool(racks),hints)
        if not choice:
            continue
        uid,source = choice
        if 1 in row.get('confirmed',()) and (uid not in known or uid in used):
            continue
        if uid in used and not (repeat.get(uid,0)>=1.45 and
                                (gallery.get(uid,0)>=.30 or repeat[uid]>=2.4)):
            continue
        pending.setdefault((key,uid),[]).append((x,y,racks,points,source))
    for (key,uid),options in pending.items():
        if len(options)!=1:
            continue
        x,y,racks,points,source = options[0]
        if racks:
            racks[0].update(unitId=uid,unitSource=source)
        if points:
            points[0].pop('suggestions',None)
        groups[key].setdefault('bodyMatches',[]).append(dict(team=1,id=uid,x=round(x,5),y=round(y,5),
                                                            equipped=bool(racks),source=source))


def collect_continuity(row, image, bars, covered):
    """Keep only small RAM crops, never encode an item strip as a body."""
    crops = []
    for side, markers in enumerate(bars):
        for x,y in markers[:14]:
            if covered and abs(x-image.width/2)<=.196*image.height and y<.18*image.height:
                continue
            if any(abs(x-a)<.038*image.height and .011*image.height<b-y<.080*image.height
                   for group in bars for a,b in group):
                continue
            patch = crop(image,x,y).copy()
            patch[:20] = patch[20:21]
            crops.append((side,x/image.width,y/image.height,patch))
    row['_continuity'] = crops


def repeated_name(scores, known, used, confirmed, side, equipped):
    """Return no label on ties or when a weak observation is the only witness."""
    if not scores:
        return None
    order = sorted(scores, key=lambda uid: (-scores[uid][0],uid))
    uid = order[0]
    peak, second, shared = scores[uid]
    rival = scores[order[1]][0] if len(order)>1 else 0.
    if uid in used or (confirmed and uid not in known) or peak < 2.1*rival:
        return None
    # Equipment can move. Match the body independently, then require an
    # agreeing roster, another exposure or continuity of the equipment.
    if uid in known and peak >= (1.15 if not side else 1.35):
        if not equipped or shared or peak >= 1.8 or second >= .95:
            return uid
    if peak >= 3.4 and (second >= 1.65 or shared or peak >= 6.5):
        if not equipped or shared or (second >= 2.2 and peak >= 5):
            return uid
    return None


def visual_hint(scores, known, used, confirmed, side, equipped):
    """A possible name for manual review only, never a new training anchor."""
    ranked = sorted(scores, key=lambda uid: (-scores[uid][0],uid))
    if not ranked:
        return None
    uid = ranked[0]
    peak, second, shared = scores[uid]
    runner = scores[ranked[1]][0] if len(ranked)>1 else 0.
    if uid in used or peak < 1.65*runner or (confirmed and uid not in known):
        return None
    if uid in known and peak >= .52 and (not equipped or shared or second >= .25 or peak >= .85):
        return dict(id=uid, basis='외형·명단 후보')
    if shared and peak >= .75:
        return dict(id=uid, basis='외형·장비 후보')
    if peak >= (1.6 if side else 1.3) and second >= .5:
        return dict(id=uid, basis='반복 외형 후보')
    return None


def continuity(groups, data, roster, paused):
    """One frozen pass. Do not reuse the output as a reference in this match."""
    bank = load(data.get('set'),data.get('dataVersion'))
    if not bank or paused():
        return
    for side in (0,1):
        anchors, jobs = [], []
        for k,row in groups.items():
            if not row.get('_continuity') or not row['gear'].get('aspect'):
                continue
            known = {u['id'] for u in row['teams'][side]}
            used = {m['id'] for f in ('positionMatches','bodyMatches') for m in row.get(f,()) if m['team']==side}
            used.update(h.get('unitId') for h in row['gear']['holders'] if h['team']==side)
            for team,x,y,patch in row['_continuity']:
                if paused():
                    return
                if team!=side:
                    continue
                names,racks,points,invalid = landmarks(row,x,y,side)
                if invalid or len(names)>1 or not points:
                    continue
                items = {it['id'] for h in racks for it in h['items']
                         if it.get('similarity',0)>=.80 and not it['id'].startswith('DA_Component_')}
                if names:
                    uid = next(iter(names))
                    if len(anchors)<160 and uid in roster and (side or uid in known):
                        anchors.append((k,uid,items,encode(patch,bank)))
                elif len(jobs)<120:
                    jobs.append((k,x,y,patch,known,used,racks,points,items))
        if not anchors or not jobs:
            continue
        vectors = np.stack([a[-1][0] for a in anchors])
        colours = np.stack([a[-1][1] for a in anchors])
        pending = {}
        hints = []
        for k,x,y,patch,known,used,racks,points,items in jobs:
            if paused():
                return
            query = encode(patch,bank)
            if np.count_nonzero(query[2]>.55)<20:
                continue
            sims = compare(query,vectors,colours)
            by_name = {}
            for (other,uid,worn,_),value in zip(anchors,sims):
                if k==other or groups[other]['stage']==groups[k]['stage']:
                    continue
                prior = by_name.setdefault(uid,{})
                v = float(value)
                if other not in prior or v>prior[other][0]:
                    prior[other] = v,bool(items & worn)
            scores = {}
            for uid, witnesses in by_name.items():
                matches = sorted(witnesses.values(),reverse=True)
                peak,shared = matches[0]
                scores[uid] = peak,matches[1][0] if len(matches)>1 else 0.,shared
            uid = repeated_name(scores,known,used,side in groups[k].get('confirmed',()),side,bool(racks))
            if side and uid is None and scores:
                # Compare against both the shipped gallery and independent
                # sightings from this game. Do not lower the global threshold.
                gallery = maxima(bank.ids,compare(query,bank.vectors,bank.colours))
                pick = max(scores, key=lambda u:scores[u][0])
                peak = scores[pick][0]
                other = max((v[0] for u,v in scores.items() if u!=pick),default=0.)
                support = gallery.get(pick,0.)
                rival = max((v for u,v in gallery.items() if u!=pick),default=0.)
                reach = roster[pick]['stats'].get('range') or 0
                lane = mana.lane(y)
                fits = (lane=='front' and 0<reach<=2) or (lane=='rear' and reach>=4)
                if (pick not in used and fits and peak>=2*other and support>rival
                        and (pick in known or side not in groups[k].get('confirmed',()))
                        and ((peak>=.70 and support>=.35 and peak+support>=1.10)
                             or (not racks and peak>=.45 and support>=.70 and support>=2*rival))):
                    uid = pick
            if uid:
                pending.setdefault((k,uid),[]).append((x,y,racks,points))
            elif not points[0].get('suggestions'):
                hint = visual_hint(scores,known,used,side in groups[k].get('confirmed',()),side,bool(racks))
                if hint:
                    hints.append((k,points[0],hint))
        # Keep tentative names separate from recognized positions and items.
        for k,point,hint in hints:
            if (k,hint['id']) not in pending:
                point['suggestions'] = [hint]
        for (k,uid),options in pending.items():
            if len(options)!=1:
                continue
            x,y,racks,points = options[0]
            source = '같은 경기 외형·장비 대조 추정' if racks else '같은 경기 외형 대조 추정'
            if racks:
                racks[0].update(unitId=uid,unitSource=source)
            points[0].pop('suggestions',None)
            groups[k].setdefault('bodyMatches',[]).append(dict(team=side,id=uid,x=round(x,5),
                y=round(y,5),equipped=bool(racks),source=source))
