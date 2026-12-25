"""Train a small, season-scoped opponent model from curated local descriptors.

Use separate matches for evaluation. The output contains only regularized
weights fitted to groups of two or more distinct poses. No raw crops, actor
keys, usernames or paths are part of the model.
"""
import base64
from collections import defaultdict
import json
from pathlib import Path

import numpy as np

import body_vision
import enemy_vision


def fit(samples):
    bank = defaultdict(dict)
    for side, uid, vector in samples:
        if side == 1 and vector.shape == (enemy_vision.DIM,):
            bank[uid][vector.tobytes()] = vector
    labels, centers = [], []
    for uid in sorted(bank):
        rows = body_vision.unit_vectors(list(bank[uid].values()))
        if len(rows) < 2:
            continue
        # Keep different camera angles separate. Use pairs and fold a lone
        # remaining example into the most similar group of the same class.
        similarity = rows @ rows.T
        np.fill_diagonal(similarity, -np.inf)
        remaining = set(range(len(rows)))
        clusters = []
        while len(remaining) > 1:
            a, b = np.unravel_index(similarity.argmax(), similarity.shape)
            clusters.append([a, b])
            remaining.difference_update([a, b])
            similarity[[a,b],:] = -np.inf
            similarity[:,[a,b]] = -np.inf
        if remaining:
            last = remaining.pop()
            max(clusters, key=lambda c: (rows[c] @ rows[last]).max()).append(last)
        for group in clusters:
            labels.append(uid)
            centers.append(rows[group].mean(0))
    x = body_vision.unit_vectors(centers)
    # Suppress common arena textures while retaining pose-specific details.
    weights = body_vision.unit_vectors((x - .45*x.mean(0))*200)
    return labels, np.clip(np.rint(weights*320), -127, 127).astype(np.int8)


def export(samples, data, path):
    labels, weights = fit(samples)
    payload = dict(schema=1, season=data['set'], version=data['dataVersion'],
                   samples=len(samples), labels=labels, weights=base64.b64encode(weights.tobytes()).decode())
    path.write_text(json.dumps(payload, separators=(',', ':')), encoding='utf8')


if __name__ == '__main__':
    import sys
    data = json.loads(Path('catalog.json').read_bytes())
    roster = {u['id'] for u in data['units']}
    parts = [body_vision.load(Path(name), data, roster, enemy_vision.DIM) for name in sys.argv[1:]]
    if not parts or not all(parts):
        raise SystemExit('Pass compatible curated opponent libraries.')
    export([s for part in parts for s in part], data, Path('silhouette-weights.json'))
