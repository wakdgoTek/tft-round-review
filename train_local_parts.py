"""Fit local gradient filters from private, labelled body crops on a development PC."""
import argparse
import base64
import json
from pathlib import Path

import cv2
import numpy as np

import local_parts as parts


def fit(samples, labels, data):
    labels = list(map(str,labels))
    if (not 4<=len(labels)<=parts.LIMIT or len(set(labels))<2
            or not set(labels)<={u['id'] for u in data['units']}):
        raise ValueError('Invalid training roster')
    x,colours,energy = (np.stack(a) for a in zip(*samples))
    if x.shape!=(len(labels),81,128) or len({v.tobytes() for v in x})!=len(labels):
        raise ValueError('Invalid or duplicate descriptors')
    mean,basis = cv2.PCACompute(x.reshape(-1,128),mean=None,maxComponents=parts.RANK)
    w = parts.project(x,mean,basis)
    w *= np.minimum(1,energy[:,:,None]*2)
    def pack(a):
        return base64.b64encode(a.tobytes()).decode('ascii')
    return dict(schema=1,season=data['set'],version=data['dataVersion'],labels=labels,
                mean=pack(mean.astype('<f4')),basis=pack(basis.astype('<f4')),
                vectors=pack(np.clip(np.rint(w*160),-127,127).astype(np.int8)),
                colours=pack(colours.astype(np.uint8)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset',type=Path)
    parser.add_argument('--export',type=Path)
    args = parser.parse_args()
    data = json.loads(Path(__file__).with_name('catalog.json').read_bytes())
    with np.load(args.dataset,allow_pickle=False) as ds:
        if (ds['season'].item(),ds['version'].item())!=(data['set'],data['dataVersion']):
            raise ValueError('Incompatible season')
        x,y,g = ds['pixels'],ds['labels'],ds['game']
    if (x.shape!=(len(y),80,76,3) or x.dtype!=np.uint8 or g.shape!=y.shape
            or g.ndim!=1 or g.dtype.kind not in 'iu' or len(set(g))<2):
        raise ValueError('Expected RGB crops grouped by match')
    features = [parts.parts(p) for p in x]
    doc = fit(features,y,data)
    for game in sorted(set(g)):
        train = g!=game
        fold = fit([features[i] for i in np.flatnonzero(train)], y[train],data)
        bank = parts.decode(fold,data['set'],data['dataVersion'])
        hits = 0
        for i in np.flatnonzero(~train):
            scores = parts.compare(parts.encode(x[i],bank),bank.vectors,bank.colours)
            hits += bank.ids[scores.argmax()]==y[i]
        print(f'Game {game}: first choice {hits}/{sum(~train)}')
    if args.export:
        args.export.write_text(json.dumps(doc,separators=(',',':')),encoding='utf8')


if __name__=='__main__':
    main()
