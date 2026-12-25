"""Read only the local player's persistent augment bar after the game."""
import base64
import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from recordings import compact_shop_button, excluded_frames


def normalized(rows):
    x = np.float32(rows).reshape(len(rows), -1)
    x -= x.mean(axis=1, keepdims=True)
    return x / np.maximum(1, np.linalg.norm(x, axis=1, keepdims=True))


@lru_cache(maxsize=1)
def library():
    doc = json.loads(Path(__file__).with_name('augment-signatures.json').read_bytes())
    refs = doc['icons']
    keys = list(refs)
    pixels = [np.frombuffer(base64.b64decode(refs[k][1]), np.uint8) for k in keys]
    return doc['season'], doc['version'], keys, normalized(pixels), {k: refs[k][0] for k in keys}


def icons(image):
    if image.height < 600 or image.width < image.height or compact_shop_button(image):
        return []
    scale = image.height/804
    cx = image.width/2 - 334*scale
    region = image.resize((136, 44), Image.Resampling.BILINEAR,
                          box=(cx-68*scale, 161*scale, cx+68*scale, 205*scale))
    rgb = np.asarray(region)
    # The centered black background grows with the item count.
    dark = rgb.max(2) < 65
    count = next((n for n in range(4, 0, -1)
                  if min(dark[9:35, 68+d*(14*n-2)].mean() for d in (-1,1)) > .56), 0)
    if not count:
        return []
    keys, matrix, names = library()[2:]
    crops = []
    for i in range(count):
        x = 68 + (2*i+1-count)*14
        for r in (14,15,16):
            for dx in (-2,-1,0,1,2):
                for dy in (-1,0,1):
                    crop = region.crop((x+dx-r,22+dy-r,x+dx+r,22+dy+r))
                    crops.append(np.asarray(crop.resize((12,12),Image.Resampling.BILINEAR)))
    scores = cv2.gemm(normalized(crops), matrix, 1, None, 0, flags=cv2.GEMM_2_T)
    result = []
    for vector in scores.reshape(count,-1,len(keys)).max(axis=1):
        a,b = np.argsort(-vector)[:2]
        result.append((keys[a], names[keys[a]], round(float(vector[a]),3), round(float(vector[a]-vector[b]),3)))
    return result


def consensus(observations):
    """Require distinct time samples for a slot. Never infer a pick from an offer."""
    votes = {}
    for stamp, reads in observations:
        for i, (key, name, score, gap) in enumerate(reads):
            if score >= .79 and gap >= .04:
                votes.setdefault(i, {}).setdefault((key, name), set()).add(stamp)
    result = []
    for slot, options in sorted(votes.items()):
        if len(options) != 1:
            continue
        (key, name), stamps = next(iter(options.items()))
        if len(stamps) >= 2 and max(stamps)-min(stamps) >= 1 and 'PyramidScheme' not in key:
            result.append(dict(id=key, name=name, slot=slot+1))
    return result


def own_view(group, name):
    slots = group.get('reviewFrames') or []
    views = (group.get('review') or {}).get('perspectives') or []
    if not views:
        return True
    times = group.get('frameTimes', {})
    for number, slot in enumerate(slots, 1):
        if slot != name and times.get(slot) != times.get(name):
            continue
        flags = [v for v in views if v.get('number') == number]
        if (len(flags) != 1 or flags[0].get('view') not in ('내 준비 화면', '내 실제 교전')
                or flags[0].get('visibleStage') not in (None, '', group['stage'])):
            return False
    return True


def attach(directory, match, groups, data, paused):
    if not groups:
        return
    try:
        if (data['set'], data['dataVersion']) != library()[:2]:
            return
    except (OSError, ValueError, KeyError):
        return
    active = {}
    for g in match['groups']:
        if paused():
            return
        row = groups.get(str(g['index']))
        if not row:
            continue
        seen = []
        times = g.get('frameTimes', {})
        # A confirmed persistent pick carries forward, never backward. Sample
        # again after an augment stage or an ambiguous/obscured strip.
        stage = int(row['stage'][0])
        if len(active) < min(3, stage-1) and not g.get('captureGaps') and not g.get('viewBreaks'):
            for name in ('planning', 'before-bars', 'both-bars', 'opening', 'opening-alt'):
                if paused():
                    return
                if name not in g['frames'] or name not in times or name in excluded_frames(g):
                    continue
                if not own_view(g, name):
                    continue
                try:
                    with Image.open(directory/f"{g['index']}-{name}.jpg") as image:
                        seen.append((times[name], icons(image)))
                except (OSError, ValueError, cv2.error):
                    continue
                picks = consensus(seen)
                if len(picks) >= min(3, stage-1) or len(seen) == 4:
                    break
            for pick in consensus(seen):
                slot = pick['slot']
                if slot <= min(3, stage-1) and slot not in active and not any(pick['id']==v['id'] for v in active.values()):
                    active[slot] = dict(pick, since=row['stage'])
        row['augments'] = list(active.values())
