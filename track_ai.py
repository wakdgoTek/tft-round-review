"""Post-game classifiers for partial silhouettes and the body below the item strip."""
import base64
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

import body_vision
import enemy_vision
import opening_tracks


MODEL = Path(__file__).with_name('track-weights.json')
WIDTH = 9 * 9 * 9
LIMIT = 512


def wearer(features):
    # Suppress the item icons. Colour and outline below them must carry the vote.
    x = np.asarray(features, np.float32).reshape(-1, 13, 11, 9)[:, 4:, 1:10]
    x = x - x.mean((1, 2), keepdims=True)
    x[:, -2:] *= .55
    return body_vision.unit_vectors(x.reshape(len(x), -1))


def decode(doc, season, version):
    if (doc['schema'], doc['season'], doc['version']) != (1, season, version):
        return None
    labels = doc['labels']
    if (not isinstance(labels, list) or not 4 <= len(labels) <= LIMIT
            or not all(isinstance(k, str) and k for k in labels) or labels != sorted(labels)
            or len(set(labels)) < 2):
        return None
    starts = np.flatnonzero(np.r_[True, np.array(labels[1:]) != labels[:-1]])
    def unpack(key, width):
        raw = base64.b64decode(doc[key], validate=True)
        return body_vision.unit_vectors(np.frombuffer(raw, np.int8).reshape(len(labels), width))
    return [labels[i] for i in starts], starts, unpack('shape', 810), unpack('wearer', WIDTH)


@lru_cache(maxsize=1)
def load(season, version):
    try:
        if MODEL.stat().st_size <= 1_150_000:
            return decode(json.loads(MODEL.read_bytes()), season, version)
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
        pass
    return None


def scores(features, model, equipped):
    _, starts, shape, masked = model
    # Serial reductions avoid bringing up BLAS threads for small crops.
    a = np.einsum('ik,jk->ij', enemy_vision.central_vectors(features), shape)
    b = np.einsum('ik,jk->ij', wearer(features), masked)
    weight = .65 if equipped else .32
    return np.array([np.maximum.reduceat(m.max(0), starts) for m in
                     (a, b, (1-weight)*a + weight*b)])


def decide(pose, peers, model, equipped, supported):
    """A second exposure can confirm a weak vote or veto a strong conflicting one."""
    labels = model[0]
    def rank(p):
        a, b, mixed = scores(p.features, model, equipped)
        i,j = np.argsort(-mixed)[:2]
        return labels[i], float(mixed[i]), float(mixed[i]-mixed[j]), a.argmax()==b.argmax()==i

    if pose.features is None and pose.detail is None:
        # A banner or a second bar hid the original sprite. Accept another
        # exposure only at the same stationary landmark.
        stationary = [(name,rank(q)) for name,q in peers
                      if abs(q.x-pose.x)<.0015 and abs(q.y-pose.y)<.003]
        if not stationary or len({v[0] for _,v in stationary}) != 1:
            return None
        best = max(stationary,key=lambda pair:pair[1][1])
        uid, score, gap, agree = best[1]
        if agree and gap >= .12 and score >= (.39 if uid in supported else .43):
            return uid,score,[best[0]]
        return None
    if pose.detail is None or pose.detail < 105:
        return None
    uid, score, gap, agreement = rank(pose)
    witnesses = []
    for name, other in peers:
        sim = opening_tracks.resemblance(pose, other)
        if sim < (.23 if equipped else .30):
            continue
        label, strength, margin, both = rank(other)
        if label != uid:
            if both and strength >= .36 and margin >= .07:
                return None
            continue
        # Repeated pixels are not a second observation.
        if sim >= .86 and uid not in supported and max(score,strength)<.40:
            continue
        if sim < .99 and strength >= .30 and margin >= .03 and (agreement or both):
            witnesses.append(name)
    if witnesses and score >= .33 and gap >= .045:
        return uid, score, witnesses
    if not agreement:
        return None
    if uid in supported:
        floor, margin = .31, .06
    elif equipped:
        floor, margin = .42, .11
    else:
        floor, margin = .40, .10
    if score >= floor and gap >= margin:
        return uid, score, []


def candidates(row, scene):
    """Only unset, unique original positions. Do not reassign edited or later racks."""
    width, height = scene.size
    gear = row['gear']
    marks = [m for k in ('bodyMatches','positionMatches') for m in row.get(k, ()) if m['team']==1]
    poses = list(row.get('_opponents', ())) + list(row.get('_partial', ()))
    targets = {}
    for x,y in scene.bars[1][:14]:
        def near(m):
            return m['team']==1 and abs(m['x']*width-x)<.006*height and abs(m['y']*height-y)<.006*height
        if any(near(m) for m in marks):
            continue
        points = [pt for pt in gear.get('points', ()) if near(pt)]
        racks = [h for h in gear['holders'] if near(h)]
        if ((gear.get('points') and len(points)!=1) or len(racks)>1 or
                any(h.get('unitId') or h.get('frame') or not h.get('items') for h in racks)):
            continue
        matches = [p for p in poses if p.side==1 and abs(p.x*width-x)<2 and abs(p.y*height-y)<2]
        if len(matches)==1 and (matches[0].detail or 0)>=105:
            targets[x,y] = matches[0], racks, points
        elif not matches and scene.frames and (not racks or (x,y) in scene.icons):
            targets[x,y] = body_vision.Body(1,x/width,y/height,None), racks, points
    return targets


def apply(row, targets, tracks, casts, model, paused):
    team = row['teams'][1]
    known = [u['id'] for u in team]
    supported = set(known) | {u for u,n in casts.items() if n==1}
    used = {m['id'] for k in ('bodyMatches','positionMatches') for m in row.get(k, ()) if m['team']==1}
    used.update(h.get('unitId') for h in row['gear']['holders'] if h['team']==1)
    proposals = {}
    for xy,(pose,racks,points) in targets.items():
        if paused():
            return
        vote = decide(pose, tracks.get(xy, ()), model, bool(racks), supported)
        if not vote:
            continue
        uid,score,peers = vote
        if uid in used or known.count(uid)>1 or (1 in row.get('confirmed', ()) and uid not in known):
            continue
        proposals.setdefault(uid, []).append((pose,racks,points,score,peers))
    for uid, choices in proposals.items():
        if len(choices)!=1:
            continue
        pose,racks,points,score,peers = choices[0]
        if racks:
            source = '장비 착용자 AI·연속 장면 추정' if peers else '장비 착용자 AI 추정'
            racks[0].update(unitId=uid, unitSource=source)
        else:
            source = '연속 장면 외형 추정' if peers else '부분 외형 AI 추정'
        if points:
            points[0].pop('suggestions', None)
        # Position evidence only. Never overwrite the independently reconciled
        # roster or use an estimate as an anchor for another round.
        row.setdefault('bodyMatches', []).append(dict(team=1,id=uid,x=round(pose.x,5),y=round(pose.y,5),
            equipped=bool(racks),source=source,similarity=round(score,3),trackFrames=peers))


def complete(directory, match, groups, casts, roster, data, paused, captured, strip):
    if paused():
        return
    model = load(data.get('set'), data.get('dataVersion'))
    if model is None or not set(model[0]) <= roster.keys():
        return
    budget = 40
    for group in match['groups']:
        if paused():
            return
        key = str(group['index'])
        row = groups.get(key)
        if not row or not row.get('_scene'):
            continue
        scene = row['_scene']
        targets = candidates(row, scene)
        if not targets:
            continue
        scene.frames = scene.frames[:budget]
        budget -= len(scene.frames)
        tracks = opening_tracks.follow(scene, directory, group, captured, strip, targets, paused)
        apply(row, targets, tracks, casts.get(key, {}), model, paused)
