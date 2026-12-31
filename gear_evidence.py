"""Local post-game icon matching. Similarity is not a calibrated probability."""
import base64
import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import armory
import board_cues


GLOVES = frozenset(('DA_ThiefsGloves', 'DA_ThiefsGlovesRadiant'))


def permanent(matches):
    # Check before filtering on similarity. A faint glove must not turn its
    # two rolled items into apparently strong evidence of a permanent loadout.
    gloves = [m for m in matches if m['id'] in GLOVES]
    return gloves[:1] or matches


def _features(patches, minimum=320):
    x = patches.astype(np.float32).reshape(len(patches), -1, 3)
    x -= x.mean(axis=1, keepdims=True)
    x = x.reshape(len(patches), -1)
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), minimum)


@lru_cache(maxsize=1)
def _index():
    data = json.loads(Path(__file__).with_name('item-signatures.json').read_bytes())
    keys = list(data['features'])
    patches = [np.frombuffer(base64.b64decode(data['features'][k]), dtype=np.uint8) for k in keys]
    items = json.loads(armory.BUNDLED.read_bytes())['items']
    return data['set'], data['version'], keys, _features(np.array(patches)).T.copy(), {i['id']: i for i in items}


def _icons(img, x, y, keys, matrix, *, bridge=False):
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
        if not 2 <= dy <= 8 or any(abs(dx-m[0]) < 15 for m in matches):
            continue
        first, second = np.argsort(-scores[index])[:2]
        margin = best[index] - scores[index, second]
        if margin < (.04 if best[index] >= .90 else .065):
            continue
        matches.append((dx, dy, keys[first], round(float(best[index]), 2), False))
        if len(matches) == 3:
            break
    if not matches:
        return []
    # In a full rack, the first slot sometimes overlaps the rank badge or
    # a counter. Recheck the center separately, strictly at 3rd-slot spacing.
    if len(matches) == 2:
        left, right = sorted(matches)
        if (17 <= right[0]-left[0] <= 22 and -8 <= left[0] <= 2 and
                abs(left[1]-right[1]) <= 1 and max(left[3],right[3]) >= .85):
            dy, dx = left[1], left[0]+37-20
            mask = scores.reshape(-1, width, len(keys))[dy-1:dy+2,dx-2:dx+3]
            r, c, first = np.unravel_index(mask.argmax(), mask.shape)
            values = mask[r,c]
            value = float(values[first])
            margin = value - float(np.partition(values,-2)[-2])
            if value >= .66 and margin >= .05:
                window = patches.reshape(-1,width,8,8,3)[dy-1:dy+2, dx-2:dx+3]
                centers = _features(window.reshape(-1,8,8,3)[:,1:-1,1:-1])
                core = _features(matrix.T.reshape(-1,8,8,3)[:,1:-1,1:-1], minimum=1e-6)
                match = cv2.gemm(centers,core.T,1,None,0).max(axis=0)
                if match[first] >= .81 and (match.max()-match[first]) < .015:
                    matches.append((int(dx+c-39),int(dy+r-1),keys[first],round(value,2),True))
        gap = right[0]-left[0]
        trailing = 18 <= gap <= 21
        if (bridge and (37 <= gap <= 41 or trailing) and abs(left[1]-right[1]) <= 1
                and min(left[3], right[3]) >= .82 and -27 <= left[0] <= -19):
            # Two anchors constrain a missing middle or right slot. Extrapolating
            # the last slot requires a stronger independent texture match.
            col = (left[0]+39 if trailing else round((left[0]+right[0])/2))+37
            row = left[1]
            region = (slice(row-1, row+2), slice(col-2, col+3))
            full = scores.reshape(-1, width, len(keys))[region].max(axis=(0, 1))
            a, b = np.argsort(-full)[:2]
            if full[a] >= (.72 if trailing else .64) and full[a]-full[b] >= (.16 if trailing else .10):
                block = patches.reshape(-1, width, 8, 8, 3)[region]
                core = _features(block.reshape(-1, 8, 8, 3)[:, 1:-1, 1:-1], minimum=1)
                refs = _features(matrix.T.reshape(-1, 8, 8, 3)[:, 1:-1, 1:-1], minimum=1e-6)
                inner = cv2.gemm(core, refs.T, 1, None, 0).max(axis=0)
                if (inner[a] >= (.76 if trailing else .74)
                        and inner[a]-np.partition(inner, -2)[-2] >= (.14 if trailing else .08)):
                    matches.append((col-37, row, keys[a], round(float(full[a]), 2), True))
    # Slots move with the bar, but their spacing and baseline are fixed.
    result = []
    for dx, dy, key, score, recovered in sorted(matches):
        if abs(dy-matches[0][1]) > 2 or min(abs(abs(dx-matches[0][0])-n) for n in (0, 19, 39)) > 3:
            continue
        item = dict(id=key, similarity=score)
        if recovered:
            item['recovered'] = True
        result.append(item)
    return result


def inspect(image, data, number, *, bars=None):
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
    points = []
    for side, markers in enumerate(bars or board_cues.markers(image, equipment=True)):
        for x, y in markers[:15]:
            points.append(dict(team=side, x=round(x/image.width, 4), y=round(y/image.height, 4)))
            matches = _icons(img, round(x*scale), round(y*scale), keys, matrix)
            if not matches:
                continue
            back = y >= image.height * .39
            holders.append(dict(team=side, x=round(x/image.width, 4), y=round(y/image.height, 4),
                                back=back, items=matches))
            # Keep all icons for manual inspection, but exclude randomized
            # items from cloud-coach counts and permanent allocation advice.
            if any(m['id'] in GLOVES for m in matches):
                continue
            for match in matches:
                # A reconstructed slot can be displayed without proving a
                # mismatch, component or damage bias. Check gloves first so
                # a faint glove never turns its rolls into permanent items.
                if match.get('recovered') or match.get('fromResult'):
                    continue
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
                counts=counts, points=points, aspect=round(image.width/image.height, 4))


def _extra_markers(rgb):
    """A second pass on red HP / dark mana edges when the top border is obscured."""
    red, green, blue = rgb.transpose(2, 0, 1).astype(np.int16)
    red_bar = (red > 86) & (red-green > 56) & (red-blue > 42) & (green < 74) & (blue < 74)
    dark = (green < 45) & (blue < 66) & (red < 93)
    ok = red_bar[:-4] & red_bar[1:-3] & (dark[3:-1] | dark[4:]) & (red[:-4]-red[4:] > 52)
    sums = cv2.boxFilter(ok.astype('uint8'), cv2.CV_16U, (45, 1), normalize=False)
    regions = cv2.connectedComponentsWithStats((sums >= 35).astype('uint8'))[2]
    return [(int(x+w//2), int(y+h//2)) for x, y, w, h, _ in regions[1:] if 3 <= w <= 31 and h <= 5]


def complete_rack(img, x, y, existing, keys, matrix, catalog):
    """Use a known icon to locate a missing slot. Never reorder an edit index."""
    if (len(existing) not in (1, 2) or min(m.get('similarity', 0) for m in existing) < .76
            or x < 40 or x+33 > img.shape[1] or y < 0 or y+28 > img.shape[0]):
        return []
    # Constrain the search to the three slot centres relative to this bar.
    # A displaced whole rack cannot be extrapolated from an arbitrary icon.
    block = img[y+6:y+28, x-33:x+29]
    windows = np.lib.stride_tricks.sliding_window_view(block, (16,16), axis=(0,1))
    cells = np.stack([windows[:,col-2:col+3] for col in (3,22,41)])
    rgb = cells.transpose(0,1,2,4,5,3)[:,:,:,1::2,1::2].reshape(-1,8,8,3)
    scores = cv2.gemm(_features(rgb), matrix, 1, None, 0).reshape(3,35,-1)
    peaks = scores.max(1)
    occupied, heights = set(), []
    for m in existing:
        if m['id'] not in keys:
            return []
        index = keys.index(m['id'])
        options = [i for i in range(3) if i not in occupied and peaks[i].argmax()==index]
        if not options:
            return []
        slot = max(options, key=lambda i:peaks[i,index])
        if peaks[slot,index] < .76:
            return []
        occupied.add(slot)
        heights.append(int(scores[slot,:,index].argmax())//5)
    if max(heights)-min(heights)>1:
        return []
    for slot in range(3):
        if slot in occupied:
            continue
        first, second = np.argsort(-peaks[slot])[:2]
        value = peaks[slot,first]
        if (value < .66 or value-peaks[slot,second] < .045
                or catalog.get(keys[first],{}).get('kind') != 'normal'):
            continue
        loc = int(scores[slot,:,first].argmax())
        if any(abs(loc//5-h)>1 for h in heights):
            continue
        # Counters and badges obscure the border. The central pattern must
        # independently favour this same item, including over radiant variants.
        window = rgb[slot*35:(slot+1)*35].reshape(7,5,8,8,3)
        row,col = divmod(loc,5)
        middle = window[max(0,row-1):row+2,max(0,col-1):col+2,1:-1,1:-1]
        inner = _features(middle.reshape(-1,6,6,3), minimum=1)
        refs = _features(matrix.T.reshape(-1,8,8,3)[:,1:-1,1:-1], minimum=1e-6)
        core = cv2.gemm(inner, refs.T, 1, None, 0).max(0)
        gap = value-peaks[slot,second] + core[first]-np.partition(core,-2)[-2]
        if core[first] >= .74 and core.argmax()==first and gap >= .07:
            return [dict(id=keys[first], similarity=round(float(value),2), recovered=True)]
    return []


def _distinct_strip(pixels, x, y, matches):
    """A nearby arena edge is not another reading of this entire HP stripe."""
    if sum(m['similarity'] >= .82 for m in matches) < 2:
        return False
    strip = pixels[y-3:y+5, x-22:x+22].astype(np.int16)
    if strip.shape != (8,44,3):
        return False
    r,g,b = strip.transpose(2,0,1)
    red = (r>86) & (r-g>56) & (r-b>42) & (g<74) & (b<74)
    dark = (g<45) & (b<66) & (r<93)
    return (red[3:5].all(axis=0).sum() >= 40 and dark[:3].sum(axis=1).max() >= 40
            and dark[5:].sum(axis=1).max() >= 40)


def recover_opponents(image, gear, markers):
    """Append only. Old saved edits address a holder and slot by index."""
    season, version, keys, matrix, catalog = _index()
    if version != gear['version'] or image.width < image.height:
        return
    scale = image.height/804
    width = round(image.width/scale)
    left = width//2-364
    pixels = np.asarray(image.resize((width, 804), Image.Resampling.BILINEAR))
    bars = _extra_markers(pixels[35:331, left:left+728])
    occupied = [(round(h['x']*width), round(h['y']*804)) for h in gear['holders']]
    bgr = cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)
    for dx, dy in bars[:15]:
        x, y = dx+left, dy+35
        nearby = [i for i,(a,b) in enumerate(occupied) if abs(x-a)<33 and abs(y-b)<16]
        close = [abs(y*scale-b)/scale for a,b in markers
                 if abs(x*scale-a)<30*scale and abs(y*scale-b)<10*scale]
        if nearby:
            # A cached strip may have survived without its HP coordinate.
            # Never move a holder or use an adjacent rack as its evidence.
            if close or len(nearby)!=1:
                continue
            i = nearby[0]
            h = gear['holders'][i]
            a,b = occupied[i]
            if h['team']!=1 or h.get('frame') or abs(x-a)>1 or abs(y-b)>1:
                continue
        matches = _icons(bgr, x, y, keys, matrix)
        if not matches or max(m['similarity'] for m in matches) < .82:
            continue
        point = dict(team=1, x=round(x/width, 4), y=round(y/804, 4))
        if nearby:
            if (len(matches)<2 or [m['id'] for m in matches]!=[m['id'] for m in h['items']]
                    or any(m['similarity']<.76 for m in matches)):
                continue
        else:
            occupied.append((x, y))
            gear['holders'].append(dict(point, back=y >= .39*804, items=matches))
        # Two detections on the same red band must not create two units.
        # A separate band requires both dark borders and two strong icons.
        if not close or (min(close)>=6 and _distinct_strip(pixels,x,y,matches)):
            markers.append((round(x*scale), round(y*scale)))
            # This second pass saw both a bar and its icons. Keep the same
            # opening coordinate for the board without moving any older slot.
            # Point-free legacy rows are restored together by unit_evidence.
            if gear.get('points') and len(markers) <= 15:
                gear['points'].append(point)
    for h in gear['holders']:
        if h['team'] and len(h['items']) == 2 and not h.get('frame'):
            # Never move an existing item to a different correction slot.
            expanded = _icons(bgr, round(h['x']*width), round(h['y']*804), keys, matrix, bridge=True)
            if len(expanded) != 3:
                continue
            existing = [m['id'] for m in h['items']]
            if [m['id'] for m in expanded[:2]] == existing:
                extra = expanded[2]
            elif [expanded[i]['id'] for i in (0, 2)] == existing:
                extra = expanded[1]
            else:
                continue
            # Two copies can share an ID. Append the weak observation, not
            # a second copy of the direct match already in the saved slots.
            if [m['id'] for m in expanded if not m.get('recovered')] == existing:
                extra = next(m for m in expanded if m.get('recovered'))
            h['items'] = h['items'] + [extra]
    for h in gear['holders']:
        if len(h['items']) in (1, 2) and not h.get('frame'):
            extra = complete_rack(bgr, round(h['x']*width), round(h['y']*804),
                                  h['items'], keys, matrix, catalog)
            if extra:
                h['items'] = h['items'] + extra
