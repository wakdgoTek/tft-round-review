"""Developer-only fitting and match-held-out evaluation on private labelled poses."""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path

import numpy as np

import body_vision
import enemy_vision
import opponent_ai as ai


def fit(features, labels, data):
    if (features.dtype != np.int8 or features.shape != (len(labels), 35, enemy_vision.DIM)
            or not 4 <= len(labels) <= ai.LIMIT):
        raise ValueError('Expected 4–512 labelled 35-view poses')
    roster = {u['id'] for u in data['units']}
    counts = Counter(labels)
    if not set(counts) <= roster or len({row.tobytes() for row in features}) != len(labels):
        raise ValueError('Unknown unit or duplicate pose')
    indices = sorted((i for i, u in enumerate(labels) if counts[u] >= 2), key=lambda i: labels[i])
    ids = [str(labels[i]) for i in indices]
    if len(set(ids)) < 2:
        raise ValueError('Need two or more classes with multiple poses')
    # Tolerate one grid step of framing error. Fit regularized discriminative
    # filters with shared class targets and an individual pose component.
    x = features[indices].astype(np.float32)
    x = ai.views(.75*x[:, 17] + .25*x[:, [10, 16, 18, 24]].mean(1))
    x -= .55*x.mean(0)
    same = np.equal.outer(ids, ids).astype(np.float32)
    eye = np.eye(len(x), dtype=np.float32)
    target = eye + .75*same/same.sum(0)
    filters = np.linalg.solve(.5*(x @ x.T) + 2*eye, target).T @ x
    def quantize(a):
        return np.clip(np.rint(400*body_vision.unit_vectors(100*a)), -127, 127).astype(np.int8)
    cut = enemy_vision.DIM
    w = np.concatenate((quantize(filters[:, :cut]), quantize(filters[:, cut:])), axis=1)
    return dict(schema=1, season=data['set'], version=data['dataVersion'], labels=ids,
                filters=base64.b64encode(w.tobytes()).decode('ascii'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('--export', type=Path)
    args = parser.parse_args()
    data = json.loads(Path(__file__).with_name('catalog.json').read_bytes())
    with np.load(args.dataset, allow_pickle=False) as ds:
        if (ds['season'].item(), ds['version'].item()) != (data['set'], data['dataVersion']):
            raise ValueError('Incompatible dataset')
        x, y, game = ds['features'], ds['labels'], ds['game']
    if game.shape != y.shape or game.ndim != 1 or game.dtype.kind not in 'iu' or len(set(game)) < 2:
        raise ValueError('Provide an integer match group per pose and at least two matches')
    doc = fit(x, y, data)
    for g in sorted(set(game)):
        train = game != g
        held = fit(x[train], y[train], data)
        model = ai.decode(held, data['set'], data['dataVersion'])
        hits = sum(ai.predict(f, model)[0] == uid for f, uid in zip(x[~train], y[~train]))
        print(f'Game {g}: top-1 {hits}/{sum(~train)} before abstention or board constraints')
    if args.export:
        args.export.write_text(json.dumps(doc, separators=(',', ':')), encoding='utf8')


if __name__ == '__main__':
    main()
