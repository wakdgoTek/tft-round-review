"""Small offline classifiers for finished fights. No training or network access at runtime."""
import base64
import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

import body_vision
import enemy_vision


MODEL = Path(__file__).with_name('pose-weights.json')
SPECS = {'ally': (10, 12, 6), 'enemy': (13, 11, 9)}


def train(samples, group):
    """Fit one regularized linear decision function per class, not one per image."""
    label, vectors = zip(*samples)
    classes = sorted(uid for uid in set(label) if label.count(uid) >= 2)
    x = body_vision.unit_vectors(vectors)
    y = (np.array(label)[:, None] == classes).astype(np.float32)
    y -= y.mean(0)
    gram = x @ x.T
    gram += (.4 if group == 'ally' else 3.0)*np.eye(len(x), dtype=np.float32)
    weights = np.linalg.solve(gram, y).T @ x
    return classes, body_vision.unit_vectors(weights*100)


def encode(labels, weights):
    quantized = np.clip(np.rint(weights*240), -127, 127).astype(np.int8)
    return dict(labels=labels, weights=base64.b64encode(quantized.tobytes()).decode('ascii'))


@lru_cache(maxsize=2)
def load(season, version):
    try:
        if MODEL.stat().st_size > 145_000:
            return {}
        payload = json.loads(MODEL.read_bytes())
        if (payload['schema'], payload['season'], payload['version']) != (1, season, version):
            return {}
        result = {}
        for key, (h,w,c) in SPECS.items():
            block = payload[key]
            labels = block['labels']
            if not isinstance(labels, list) or not 2 <= len(labels) <= 128 or not all(isinstance(u, str) for u in labels) or len(set(labels)) != len(labels):
                return {}
            raw = base64.b64decode(block['weights'], validate=True)
            weights = np.frombuffer(raw, np.int8).reshape(len(labels), h*w*c)
            result[key] = labels, weights.astype(np.float32)/240
        return result
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        return {}


def predict(pose, group, classifier):
    labels, weights = classifier
    x = body_vision.unit_vectors(pose.features)
    scores = cv2.gemm(x, weights, 1, None, 0, flags=cv2.GEMM_2_T).max(0)
    a, b = np.argsort(-scores)[:2]
    return labels[a], float(scores[a]), float(scores[a]-scores[b])


def enrich(row, roster, models):
    """Resolve a free slot only if the independent roster or opening mana agrees."""
    for side, group in enumerate(('ally', 'enemy')):
        poses = row.get('_opponents' if side else '_bodies', ())
        if not poses or group not in models or not row.get('gear', {}).get('aspect'):
            continue
        team = row['teams'][side]
        known = [u['id'] for u in team]
        marks = [m for k in ('bodyMatches', 'positionMatches') for m in row.get(k, ()) if m['team'] == side]
        used = {m['id'] for m in marks}
        used.update(h.get('unitId') for h in row['gear']['holders'] if h['team'] == side)
        aspect = row['gear']['aspect']
        votes = {}
        for p in poses:
            if p.side != side or any(abs(p.x-m['x'])*aspect < .015 and abs(p.y-m['y']) < .012 for m in marks):
                continue
            rack = body_vision.holder(row, p)
            if rack and rack.get('unitId'):
                continue
            uid, score, gap = predict(p, group, models[group])
            if uid not in roster or uid in used or known.count(uid) > 1 or gap < .08 or score < .32:
                continue
            if uid not in known:
                if not side or side in row.get('confirmed', ()):
                    continue
                if not any(abs(x-p.x)*aspect < .006 and abs(y-p.y) < .006
                           and enemy_vision.shape_fits(roster[uid]['stats'], p.y, fill)
                           for x, y, fill in row.get('_readings', ())):
                    continue
            votes.setdefault(uid, []).append((p, rack, score))
        unique = {uid:v[0] for uid,v in votes.items() if len(v)==1}
        room = len(team)+sum(u not in known for u in unique) <= row['bars'][side]
        for uid, (p, rack, score) in unique.items():
            source = '외형·명단 대조'
            if uid not in known:
                if not room:
                    continue
                source = '외형·시작 마나 대조'
                team.append(dict(id=uid, source=source))
            if rack:
                rack.update(unitId=uid, unitSource=source)
            row.setdefault('bodyMatches', []).append(dict(team=side, id=uid, x=round(p.x,5), y=round(p.y,5),
                equipped=bool(rack), similarity=round(score,3), source=source))


def complete(groups, roster, data, paused):
    models = load(data.get('set'), data.get('dataVersion'))
    if models:
        for row in groups.values():
            if paused():
                return
            try:
                enrich(row, roster, models)
            except (KeyError, IndexError, ValueError, TypeError, AttributeError, cv2.error):
                # A damaged optional feature block must not discard the other rounds.
                continue
