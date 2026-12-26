"""Offline ridge training on private, labelled body features grouped by match."""
import argparse
import base64
import json
from pathlib import Path

import numpy as np

import appearance_bank as bank


def pack(a):
    return base64.b64encode(a.tobytes()).decode('ascii')


def head(x,targets,penalty):
    if not np.isfinite(x).all():
        raise ValueError('Non-finite descriptors')
    mean = x.mean(0,keepdims=True)
    z = bank.normalize(x-mean)
    gram = z@z.T + penalty*np.eye(len(x),dtype='f')
    weights = np.linalg.solve(gram,targets).T@z
    scales = np.maximum(1e-7,np.max(abs(weights),axis=1,keepdims=True)/127)
    w = np.clip(np.rint(weights/scales),-127,127).astype('i1')
    return dict(mean=pack(mean.astype('<f4')),scale=pack(scales.astype('<f4')),w=pack(w))


def fit(ds,data,exclude=None):
    doc = dict(schema=1,season=data['set'],version=data['dataVersion'])
    if (ds['season'].item(),ds['version'].item())!=(doc['season'],doc['version']):
        raise ValueError('Incompatible season')
    keys = ('uid','game','side')
    n = len(ds['game'])
    if (not 4<=n<=4096 or any(ds[k].shape!=(n,) for k in keys)
            or set(ds['side'])!={0,1} or len(set(ds['game']))<2
            or not set(ds['uid'])<={u['id'] for u in data['units']}):
        raise ValueError('Check roster or match groups')
    for key,width in zip(('shape','colour'),bank.WIDTHS):
        if ds[key].shape!=(n,width):
            raise ValueError('Check feature dimensions')
    if len(set(v.tobytes() for v in ds['shape']))!=n:
        raise ValueError('Duplicate observation')
    for team,key in enumerate(('own','enemy')):
        mask = ds['side']==team
        if exclude is not None:
            mask &= ds['game']!=exclude
        names = np.unique(ds['uid'][mask])
        if not 2<=len(names)<=100:
            raise ValueError('Insufficient or unsupported classes')
        target = (ds['uid'][mask,None]==names).astype('f')
        heads = [head(ds[k][mask].astype('f'),target,penalty)
                 for k,penalty in [('shape',.23),('colour',2.)]]
        doc[key] = dict(ids=names.tolist(),heads=heads)
    return doc


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset',type=Path)
    parser.add_argument('--export',type=Path,required=True)
    args = parser.parse_args()
    data = json.loads(bank.MODEL.with_name('catalog.json').read_bytes())
    with np.load(args.dataset,allow_pickle=False) as source:
        trained = fit(dict(source),data)
    blob = json.dumps(trained,separators=(',',':'))+'\n'
    if len(blob)>800000 or not bank.decode(trained,data['set'],data['dataVersion']):
        raise ValueError('Invalid export')
    args.export.write_text(blob,encoding='ascii')
