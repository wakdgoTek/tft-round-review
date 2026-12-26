"""Offline training from reviewed examples. Export aggregated centers only."""
import base64
import json
import cv2
import numpy as np

import formation_model as model


def fit(features, labels, data):
    names = {u['id'] for u in data['units']}
    if (features.shape!=(len(labels),2,6,5,128) or not np.isfinite(features).all()
            or len(labels)<4 or not all(t in (0,1) and uid in names for t,uid in labels)):
        raise ValueError('Invalid training examples')
    if len({v.tobytes() for v in features})!=len(labels):
        raise ValueError('Duplicate views')
    mean,basis = cv2.PCACompute(features.reshape(-1,128),mean=None,maxComponents=model.DIM)
    fields = model.project(features,mean,basis)[:,:,1:5,1:4]
    classes,centers = [],[]
    for side,uid in sorted(set(labels)):
        points = fields[[i for i,key in enumerate(labels) if key==(side,uid)]]
        if len(points)<2:
            continue
        # Split by pose only if both halves have independent support.
        groups = [points]
        if len(points)>=6:
            vectors = points.reshape(len(points),-1)
            sim = np.einsum('ij,kj->ik',vectors,vectors)
            a,b = np.unravel_index(sim.argmin(),sim.shape)
            left = sim[a]>sim[b]
            if 2<=left.sum()<=len(points)-2:
                groups = [points[left],points[~left]]
        for samples in groups:
            center = samples.mean(0)
            center /= np.maximum(np.linalg.norm(center,axis=-1,keepdims=True),1e-6)
            centers.append(center)
            classes.append([int(side),uid])

    def pack(a):
        return base64.b64encode(a.tobytes()).decode('ascii')

    doc = dict(schema=1,season=data['set'],version=data['dataVersion'],labels=classes,
               mean=pack(mean.astype('<f4')),basis=pack(basis.astype('<f4')),
               centers=pack(np.rint(np.array(centers)*127).clip(-127,127).astype('i1')))
    if model.decode(doc,data['set'],data['dataVersion']) is None:
        raise ValueError('Unsupported class count')
    return doc


if __name__=='__main__':
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset',type=Path)
    parser.add_argument('--export',type=Path,required=True)
    args = parser.parse_args()
    data = json.loads(model.MODEL.with_name('catalog.json').read_bytes())
    with np.load(args.dataset,allow_pickle=False) as ds:
        if (ds['season'].item(),ds['version'].item())!=(data['set'],data['dataVersion']):
            raise ValueError('Incompatible patch')
        doc = fit(ds['features'],list(zip(ds['teams'].tolist(),ds['ids'].tolist())),data)
    args.export.write_text(json.dumps(doc,separators=(',',':'))+'\n',encoding='ascii')
