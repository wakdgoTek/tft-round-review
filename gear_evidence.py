"""Local post-game icon matching. Similarity is not a calibrated probability."""
import base64
import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

import armory
import board_cues


def _features(patches):
    x = patches.astype(np.float32).reshape(len(patches), -1, 3)
    x -= x.mean(axis=1, keepdims=True)
    x = x.reshape(len(patches), -1)
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 320)


@lru_cache(maxsize=1)
def _index():
    data = json.loads(Path(__file__).with_name('item-signatures.json').read_bytes())
    keys = list(data['features'])
    patches = [np.frombuffer(base64.b64decode(data['features'][k]), dtype=np.uint8) for k in keys]
    items = json.loads(armory.BUNDLED.read_bytes())['items']
    return data['set'], data['version'], keys, _features(np.array(patches)).T.copy(), {i['id']: i for i in items}


def _icons(img, x, y, keys, matrix):
    if y + 30 > img.shape[0] or x < 45 or x + 40 > img.shape[1]:
        return []
    block = img[y+4:y+30, x-45:x+40]
    patches = np.lib.stride_tricks.sliding_window_view(block, (16, 16), axis=(0, 1))
    width = patches.shape[1]
    patches = patches.transpose(0, 1, 3, 4, 2)[:, :, 1::2, 1::2].reshape(-1, 8, 8, 3)
    scores = cv2.gemm(_features(patches), matrix, 1, None, 0)
    best = scores.max(axis=1)
    matches = []
    for index in np.argsort(-best):
        if best[index] < .76:
            break
        dy, dx = divmod(int(index), width)
        dx -= 37
        if not 2 <= dy <= 8 or any(abs(dx-a) < 15 for a, _, _, _ in matches):
            continue
        first, second = np.argsort(-scores[index])[:2]
        margin = best[index] - scores[index, second]
        if margin < (.04 if best[index] >= .90 else .065):
            continue
        matches.append((dx, dy, keys[first], round(float(best[index]), 2)))
        if len(matches) == 3:
            break
    if not matches:
        return []
    # Slots move with the bar, but their spacing and baseline are fixed.
    return [dict(id=key, similarity=score) for dx, dy, key, score in sorted(matches)
            if abs(dy-matches[0][1]) <= 2 and min(abs(abs(dx-matches[0][0])-n) for n in (0, 19, 39)) <= 3]


def inspect(image, data, number):
    if not data or image.height < 600 or image.width < image.height:
        return None
    season, version, keys, matrix, items = _index()
    if season != data['set'] or version != data['dataVersion']:
        return None
    scale = 804 / image.height
    img = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
    if image.height != 804:
        img = cv2.resize(img, (round(image.width * scale), 804), interpolation=cv2.INTER_AREA)
    holders = []
    counts = [0] * 6
    for side, markers in enumerate(board_cues.markers(image, equipment=True)):
        for x, y in markers[:15]:
            matches = _icons(img, round(x*scale), round(y*scale), keys, matrix)
            if not matches:
                continue
            back = y >= image.height * .39
            holders.append(dict(team=side, x=round(x/image.width, 4), y=round(y/image.height, 4),
                                back=back, items=matches))
            for match in matches:
                item = items[match['id']]
                if item['kind'] == 'basic' and not side:
                    counts[3] += 1
                if item['kind'] != 'normal':
                    continue
                classes = item.get('classes', [])
                if side:
                    counts[4] += int('Attack' in classes and 'Magic' not in classes)
                    counts[5] += int('Magic' in classes and 'Attack' not in classes)
                else:
                    counts[int(back)] += 1
                    counts[2] += int((back and classes == ['Tank']) or
                                     (not back and item['id'] in ('DA_RabadonsDeathcap', 'DA_ArchangelsStaff', 'DA_LastWhisper')))
    return dict(capture=number, version=version, patch=data['patchAtSync'], holders=holders,
                counts=counts, aspect=round(image.width/image.height, 4))
