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


def landmarks(row, x, y):
    gear = row['gear']
    def near(m):
        return m['team']==1 and mana.same_point(m,x,y,gear['aspect'])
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
