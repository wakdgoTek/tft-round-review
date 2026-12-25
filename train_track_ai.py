"""Developer-only training. Group all views of one match in the same split."""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path

import numpy as np

import body_vision
import enemy_vision
import track_ai


def filters(x, labels, weights):
    # Weighted kernel ridge. Share a target between poses of the same champion.
    x = x - .6*np.average(x, axis=0, weights=weights)
    same = np.equal.outer(labels, labels).astype(np.float32)
    y = np.eye(len(x), dtype=np.float32) + .8*same/same.sum(0)
    w = np.linalg.solve(x @ x.T + np.diag(1.8/weights), y).T @ x
    w = np.clip(np.rint(400*body_vision.unit_vectors(w*100)), -127, 127).astype(np.int8)
    return base64.b64encode(w.tobytes()).decode('ascii')


def fit(x, labels, rack, data):
    if (x.dtype != np.int8 or not 4 <= len(labels) <= track_ai.LIMIT
            or x.shape != (len(labels), 35, enemy_vision.DIM)
            or rack.shape != (len(labels),) or rack.dtype != np.bool_
            or not rack.any() or len({f.tobytes() for f in x}) != len(labels)):
        raise ValueError('Expected distinct 35-view poses and boolean holder flags')
    counts = Counter(labels)
    if not set(counts) <= {u['id'] for u in data['units']}:
        raise ValueError('Unknown champion')
    idx = sorted((i for i,k in enumerate(labels) if counts[k]>=2), key=lambda i:labels[i])
    ids = [str(labels[i]) for i in idx]
    if len(set(ids)) < 2:
        raise ValueError('Insufficient classes')
    centers = .8*x[idx, 17].astype(np.float32) + .2*x[idx][:, [10,16,18,24]].mean(1, dtype=np.float32)
    ones = np.ones(len(idx), np.float32)
    return dict(schema=1, season=data['set'], version=data['dataVersion'], labels=ids,
                shape=filters(enemy_vision.central_vectors(centers), ids, ones),
                wearer=filters(track_ai.wearer(centers), ids, ones + 2*rack[idx].astype(np.float32)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('--export', type=Path)
    args = parser.parse_args()
    data = json.loads(Path(__file__).with_name('catalog.json').read_bytes())
    with np.load(args.dataset, allow_pickle=False) as ds:
        if (ds['season'].item(), ds['version'].item()) != (data['set'], data['dataVersion']):
            raise ValueError('Catalog mismatch')
        x, y, rack, game, peer = (ds[k] for k in ('features','labels','rack','game','peer'))
    if (len(set(game)) < 2 or game.shape != y.shape or peer.shape != y.shape or game.ndim != 1
            or game.dtype.kind not in 'iu' or not np.isin(peer, [0,1]).all()):
        raise ValueError('Missing match or exposure groups')
    doc = fit(x,y,rack,data)
    for g in sorted(set(game)):
        train = game != g
        test = (~train) & rack & (peer == 0)
        held = fit(x[train], y[train], rack[train], data)
        model = track_ai.decode(held, data['set'], data['dataVersion'])
        hits = sum(model[0][track_ai.scores(f,model,True)[2].argmax()] == k
                   for f,k in zip(x[test],y[test]))
        print(f'Game {g}: wearer first choice {hits}/{sum(test)} before abstention')
    if args.export:
        args.export.write_text(json.dumps(doc,separators=(',',':')),encoding='utf8')


if __name__ == '__main__':
    main()
