"""Small post-match opponent classifier. Reuse opening descriptors, never open a frame."""
import base64
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

import body_vision
import enemy_vision


MODEL = Path(__file__).with_name('opponent-weights.json')
WIDTH = enemy_vision.DIM + 10 * 9 * 9
LIMIT = 512
SOURCE = '상대 외형 AI 추정'


def views(features):
    """Combine whole-body texture with a colour-balanced view below the item row."""
    return np.concatenate((body_vision.unit_vectors(features),
                           enemy_vision.central_vectors(features)), axis=1)


def decode(doc, season, version):
    if (doc['schema'], doc['season'], doc['version']) != (1, season, version):
        return None
    labels = doc['labels']
    if (not isinstance(labels, list) or not 4 <= len(labels) <= LIMIT
            or not all(isinstance(uid, str) and uid for uid in labels)
            or len(set(labels)) < 2 or labels != sorted(labels)):
        return None
    raw = base64.b64decode(doc['filters'], validate=True)
    w = np.frombuffer(raw, np.int8).reshape(len(labels), WIDTH)
    cut = enemy_vision.DIM
    starts = np.flatnonzero(np.r_[True, np.array(labels[1:]) != labels[:-1]])
    return ([labels[i] for i in starts], starts, body_vision.unit_vectors(w[:, :cut]),
            body_vision.unit_vectors(w[:, cut:]))


@lru_cache(maxsize=1)
def load(season, version):
    try:
        if MODEL.stat().st_size <= 1_500_000:
            return decode(json.loads(MODEL.read_bytes()), season, version)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    return None


def predict(features, model):
    labels, starts, whole, center = model
    x = views(features)
    def dot(a, b):
        # One serial contraction, independent of the host's BLAS thread pool.
        return np.einsum('ik,jk->ij', a, b, optimize=False)
    a = dot(x[:, :enemy_vision.DIM], whole)
    b = dot(x[:, enemy_vision.DIM:], center)
    # Both channels must support the same shift. Compare distinct champions,
    # so a second outfit of one champion cannot count as the runner-up.
    scores = np.maximum.reduceat(((a+b)*.5).max(0), starts)
    best, second = np.argsort(-scores)[:2]
    agree = all(np.maximum.reduceat(m.max(0), starts).argmax() == best for m in (a, b))
    return labels[best], float(scores[best]), float(scores[best]-scores[second]), agree


def enrich(row, casts, roster, model, paused):
    gear = row['gear']
    aspect = gear.get('aspect')
    if not aspect or not row.get('_trackable'):
        return
    team = row['teams'][1]
    known = [u['id'] for u in team]
    marks = [m for k in ('bodyMatches', 'positionMatches') for m in row.get(k, ()) if m['team'] == 1]
    racks = [h for h in gear['holders'] if h['team'] == 1]
    used = {m['id'] for m in marks} | {h.get('unitId') for h in racks}
    proposals = {}
    poses = [(p, k == '_partial') for k in ('_opponents', '_partial') for p in row.get(k, ())]
    for p, partial in poses[:14]:
        if paused():
            return
        def near(m):
            return enemy_vision.mana.same_point(m, p.x, p.y, aspect)
        if p.side != 1 or p.detail is None or p.detail < 100 or any(near(m) for m in marks):
            continue
        points = [m for m in gear.get('points', ()) if m['team'] == 1 and near(m)]
        # Reports predating gear.points still have a current bar-anchored pose.
        # Do not create new saved anchor indices or shift any manual edits.
        if not gear.get('points') and sum(abs(q.x-p.x)*aspect < .006 and abs(q.y-p.y) < .006
                                          for q, _ in poses) == 1:
            points = [dict(x=p.x, y=p.y)]
        matches = [h for h in racks if near(h)]
        if len(points) != 1 or len(matches) > 1 or any(h.get('unitId') or h.get('frame') for h in matches):
            continue
        uid, score, gap, agree = predict(p.features, model)
        if not agree or uid not in roster or uid in used or known.count(uid) > 1:
            continue
        if uid not in known and 1 in row.get('confirmed', ()):
            continue
        support = uid in known or casts.get(uid, 0) > 0 or any(
            abs(x-p.x)*aspect < .006 and abs(y-p.y) < .006
            and enemy_vision.shape_fits(roster[uid]['stats'], p.y, fill)
            for x, y, fill in row.get('_readings', ()))
        if partial or matches:
            floor, margin = (.38, .07) if support else (.46, .10)
        else:
            floor, margin = (.32, .06) if support else (.41, .08)
        if score >= floor and gap >= margin:
            proposals.setdefault(uid, []).append((p, matches, score, points[0]))

    unique = {u: choices[0] for u, choices in proposals.items() if len(choices) == 1}
    room = len(team) + sum(u not in known for u in unique) <= row['bars'][1]
    for uid, (p, matches, score, point) in unique.items():
        if sum(other is point for _, _, _, other in unique.values()) != 1:
            continue
        if uid not in known:
            if not room:
                continue
            team.append(dict(id=uid, source=SOURCE))
        if matches:
            matches[0].update(unitId=uid, unitSource=SOURCE)
        point.pop('suggestions', None)
        row.setdefault('bodyMatches', []).append(dict(team=1, id=uid, x=round(p.x, 5), y=round(p.y, 5),
            equipped=bool(matches), similarity=round(score, 3), source=SOURCE))


def complete(groups, casts, roster, data, paused):
    if paused():
        return
    model = load(data.get('set'), data.get('dataVersion'))
    if model is None or not set(model[0]) <= roster.keys():
        return
    for key, row in groups.items():
        if paused():
            return
        enrich(row, casts.get(key, {}), roster, model, paused)
