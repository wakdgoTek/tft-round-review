"""Season-bound post-game classifier for both camera directions."""
import base64
from functools import lru_cache
import json
from pathlib import Path

import cv2
import numpy as np


MODEL = Path(__file__).with_name('formation-weights.json')
DIM = 32


def describe(pixels):
    # Ignore the equipment strip. Preserve camera direction.
    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    keys = [cv2.KeyPoint(x,y,s,0) for s in (3,6)
            for y in range(24,70,9) for x in range(20,62,9)]
    d = cv2.SIFT_create().compute(gray,keys)[1]
    return np.sqrt(d/np.maximum(1,d.sum(1,keepdims=True))).reshape(2,6,5,128)


def project(desc, mean, basis):
    z = cv2.gemm(desc.reshape(-1,128)-mean,basis,1,None,0,flags=cv2.GEMM_2_T)
    z /= np.maximum(np.linalg.norm(z,axis=-1,keepdims=True),1e-6)
    return z.reshape(-1,2,6,5,DIM)


def decode(doc, season, version):
    if (doc['schema'],doc['season'],doc['version']) != (1,season,version):
        return None
    labels = doc['labels']
    if not isinstance(labels,list) or not 2<=len(labels)<=320:
        return None
    if not all(isinstance(v,list) and len(v)==2 and type(v[0]) is int and v[0] in (0,1)
               and isinstance(v[1],str) and v[1] for v in labels):
        return None

    def unpack(key,dtype,shape):
        a = np.frombuffer(base64.b64decode(doc[key],validate=True),dtype).reshape(shape)
        if not np.isfinite(a).all() or (dtype=='<f4' and np.max(np.abs(a))>2):
            raise ValueError('Invalid formation model')
        return a

    mean = unpack('mean','<f4',(1,128))
    basis = unpack('basis','<f4',(DIM,128))
    weights = unpack('centers','i1',(len(labels),2,4,3,DIM)).astype(np.float32)/127
    return mean,basis,labels,weights.reshape(len(labels),-1)


@lru_cache(maxsize=1)
def load(season,version):
    try:
        if MODEL.stat().st_size<=600000:
            return decode(json.loads(MODEL.read_bytes()),season,version)
    except (OSError,KeyError,TypeError,ValueError,RecursionError):
        pass
    return None


def scores(desc,model,side):
    mean,basis,labels,weights = model
    ids = [i for i,(team,_) in enumerate(labels) if team==side]
    if not ids or not len(desc):
        return []
    fields = project(desc,mean,basis)
    windows = np.stack([fields[:,:,dy:dy+4,dx:dx+3] for dy in range(3) for dx in range(3)])
    s = cv2.gemm(windows.reshape(len(fields)*9,-1),weights[ids],1/24,None,0,flags=cv2.GEMM_2_T)
    out = []
    for row in s.reshape(9,len(fields),len(ids)).max(0):
        best = {}
        for j,value in zip(ids,row):
            uid = labels[j][1]
            best[uid] = max(best.get(uid,0.),float(value))
        out.append(best)
    return out
