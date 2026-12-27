"""Offline ridge training on private, labelled body features grouped by match."""
import argparse
import base64
import json
from pathlib import Path

import cv2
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
    return encode(mean,weights)


def encode(mean,weights):
    scales = np.maximum(1e-7,np.max(abs(weights),axis=1,keepdims=True)/127)
    w = np.clip(np.rint(weights/scales),-127,127).astype('i1')
    return dict(mean=pack(mean.astype('<f4')),scale=pack(scales.astype('<f4')),w=pack(w))


def validate(ds,data):
    if (ds['season'].item(),ds['version'].item())!=(data['set'],data['dataVersion']):
        raise ValueError('Incompatible season')
    keys = ('uid','game','side')
    n = len(ds['game'])
    if (not 4<=n<=4096 or any(ds[k].shape!=(n,) for k in keys)
            or set(ds['side'])!={0,1} or len(set(ds['game']))<2
            or not set(ds['uid'])<={u['id'] for u in data['units']}):
        raise ValueError('Check roster or match groups')
    for key,width in zip(('shape','colour'),bank.WIDTHS):
        if ds[key].shape!=(n,width) or not np.isfinite(ds[key]).all():
            raise ValueError('Check feature dimensions')
    if len(set(v.tobytes() for v in ds['shape']))!=n:
        raise ValueError('Duplicate observation')


def refine(previous,ds,data,exclude=None,*,enemy_only=False):
    """Fit a small residual on reviewed examples, preserving earlier predictions
    on replay data. For validation, previous must also exclude the test match.
    """
    validate(ds,data)
    banks = bank.decode(previous,data['set'],data['dataVersion'])
    if not banks or any(not set(ids)<={u['id'] for u in data['units']} for ids,_ in banks):
        raise ValueError('Incompatible starting model')
    reviewed = ds['reviewed']
    if reviewed.dtype.kind!='b' or reviewed.shape!=ds['game'].shape:
        raise ValueError('Expected one reviewed flag per observation')
    doc = previous.copy()
    for team,key in enumerate(('own','enemy')):
        if enemy_only and not team:
            continue
        mask = ds['side']==team
        if exclude is not None:
            mask &= ds['game']!=exclude
        fresh = reviewed[mask]
        if not fresh.any():
            continue
        if fresh.all():
            raise ValueError('Missing replay examples for this side')
        ids,params = banks[team]
        labels = ds['uid'][mask]
        names = ids+sorted(set(labels[fresh].tolist())-set(ids))
        if len(names)>100:
            raise ValueError('Too many classes')
        target = (labels[fresh,None]==np.array(names)).astype('f')
        heads = []
        for (mean,w),feature,penalty in zip(params,('shape','colour'),(.23,2.),strict=True):
            z = bank.normalize(ds[feature][mask].astype('f')-mean)
            w = np.pad(w,((0,len(names)-len(ids)),(0,0)))
            residual = np.zeros((len(z),len(names)),dtype='f')
            residual[fresh] = target-z[fresh]@w.T
            gram = z@z.T + penalty*np.eye(len(z),dtype='f')
            if enemy_only:
                # The ally pass is already deployed. Keep every unrelated
                # opponent classifier frozen during a small annotated update.
                residual[:,~target.any(axis=0)] = 0
                delta = 1.2*np.linalg.solve(gram,residual).T@z
            else:
                delta = np.linalg.solve(gram,residual).T@z
            heads.append(encode(mean,w+delta))
        doc[key] = dict(ids=names,heads=heads)
    return doc


def aligned_shape(pixels):
    """Average five crop alignments into one target, entirely offline."""
    if pixels.shape != (80,76,3) or pixels.dtype != np.uint8:
        raise ValueError('Expected an RGB local_parts crop')
    # Reflect inside the body mask. Shifting the whole image would leak the
    # equipment strip into the silhouette of an equipped champion.
    patch = pixels[23:75,8:68]
    padded = cv2.copyMakeBorder(patch,2,2,2,2,cv2.BORDER_REFLECT_101)
    view = pixels.copy()
    total = bank.features(pixels)[0]
    for y,x in ((0,2),(4,2),(2,0),(2,4)):
        view[23:75,8:68] = padded[y:y+52,x:x+60]
        total = total + bank.features(view)[0]
    return total / 5


def refine_alignment(previous,ds,data,exclude=None):
    """Update only the existing enemy outline head. Never re-fit colour.

    A shifted descriptor belongs to its original row, including its game
    split. Replay rows constrain the original scores. New exposures and
    averaged alignments train residuals against their reviewed labels.
    """
    validate(ds,data)
    banks = bank.decode(previous,data['set'],data['dataVersion'])
    if not banks or any(not set(ids)<={u['id'] for u in data['units']} for ids,_ in banks):
        raise ValueError('Incompatible starting model')
    for field in ('aligned','reviewed'):
        if ds[field].dtype.kind!='b' or ds[field].shape!=ds['game'].shape:
            raise ValueError('Expected one Boolean flag per observation')
    if (ds['shift'].shape!=ds['shape'].shape or not np.isfinite(ds['shift']).all()
            or np.any(ds['aligned'] & (ds['side']!=1))):
        raise ValueError('Invalid opponent alignments')
    ids,heads = banks[1]
    mean,weights = heads[0]
    select = (ds['side']==1) & np.isin(ds['uid'],ids)
    if exclude is not None:
        select &= ds['game']!=exclude
    valid = ds['aligned'][select]
    fresh = ds['reviewed'][select]
    if not valid.any():
        return previous.copy()
    if fresh.all():
        raise ValueError('Missing opponent replay examples')
    target = (ds['uid'][select,None]==np.array(ids)).astype('f')
    z = bank.normalize(ds['shape'][select].astype('f')-mean)
    residual = target-z@weights.T
    residual[~fresh] = 0
    jitter = bank.normalize(ds['shift'][select][valid].astype('f')-mean)
    z = np.vstack([z,jitter])
    residual = np.vstack([residual,target[valid]-jitter@weights.T])
    gram = z@z.T + .23*np.eye(len(z),dtype='f')
    adjusted = weights + .75*np.linalg.solve(gram,residual).T@z
    enemy = dict(ids=ids,heads=[encode(mean,adjusted),previous['enemy']['heads'][1]])
    return dict(previous,enemy=enemy)


def fit(ds,data,exclude=None):
    validate(ds,data)
    doc = dict(schema=1,season=data['set'],version=data['dataVersion'])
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
    parser.add_argument('--refine',type=Path,help='Existing weights to update with newly reviewed examples')
    parser.add_argument('--enemy-only',action='store_true',help='Only update reviewed opponent classes')
    parser.add_argument('--align-enemy',action='store_true',help='Update existing enemy outlines with aligned crops')
    parser.add_argument('--export',type=Path,required=True)
    args = parser.parse_args()
    if (args.enemy_only or args.align_enemy) and not args.refine:
        parser.error('Opponent updates require --refine')
    if args.enemy_only and args.align_enemy:
        parser.error('Choose one opponent update mode')
    data = json.loads(bank.MODEL.with_name('catalog.json').read_bytes())
    with np.load(args.dataset,allow_pickle=False) as source:
        if args.align_enemy:
            trained = refine_alignment(json.loads(args.refine.read_bytes()),dict(source),data)
        elif args.refine:
            trained = refine(json.loads(args.refine.read_bytes()),dict(source),data,enemy_only=args.enemy_only)
        else:
            trained = fit(dict(source),data)
    blob = json.dumps(trained,separators=(',',':'))+'\n'
    if len(blob)>800000 or not bank.decode(trained,data['set'],data['dataVersion']):
        raise ValueError('Invalid export')
    args.export.write_text(blob,encoding='ascii')
