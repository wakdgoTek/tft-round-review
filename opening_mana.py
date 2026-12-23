"""Read the opening mana bar locally. A dark bar alone never identifies a unit."""
from collections import Counter

import numpy as np
from PIL import Image


def fraction(image, x, y):
    scale = image.height / 804
    crop = image.crop((x-24*scale, y, x+24*scale, y+10*scale))
    pixels = np.asarray(crop.resize((48, 10), Image.Resampling.BILINEAR), dtype=np.int16)
    r, g, b = pixels.transpose(2, 0, 1)
    # Require an intact full red health bar and a left-aligned blue run.
    if ((r[:3]-g[:3] > 54) & (r[:3]-b[:3] > 40)).sum(1).max() < 41:
        return None
    filled = (b-r > 50) & (b >= 100) & (g >= 68)
    dark = (r < 53) & (g < 62) & (b < 100)
    spans = []
    for i in range(3, 8):
        if (filled[i] | dark[i]).sum() < 44:
            continue
        n = int(filled[i].sum())
        if n and (n < 4 or not filled[i, :3].any() or filled[i, n+3:].any()):
            continue
        spans.append(n)
    if len(spans) < 2 or max(spans)-sorted(spans)[-2] > 4:
        return None
    return max(spans)/48


def scan(image, bars):
    return [(x, y, fraction(image, x, y)) for x, y in bars
            if .05 <= y/image.height <= .16]


def assign(row, roster):
    """Resolve a complete ranged group only, leaving tied mana costs unresolved."""
    slots = row.get('_opening', [])
    if not slots or any(v is None for _, _, v in slots):
        return
    casts = Counter(uid for _, uid in row.get('_casts', ()))
    candidates = {}
    for unit in row['teams'][1]:
        uid = unit['id']
        stats = roster[uid]['stats']
        if casts[uid] != 1 or (stats.get('range') or 0) < 4 or (stats.get('maxMana') or 0) < 10:
            continue
        if stats.get('startMana') is None:
            continue
        candidates[uid] = stats['startMana'] / stats['maxMana']
    if len(candidates) != len(slots) or len(slots) < 2:
        return
    mapping = {}
    for x, y, value in slots:
        fits = [uid for uid, ratio in candidates.items() if abs(value-ratio) <= .045]
        if len(fits) != 1:
            return
        uid = fits[0]
        if uid in mapping or any(abs(value-ratio) < .10 for k, ratio in candidates.items() if k != uid):
            return
        mapping[uid] = (x,y,value)
    if max(candidates.values()) < .18:
        return
    width, height = row['_size']
    holders = [h for h in row['gear']['holders'] if h['team']]
    updates = []
    for uid, (x,y,value) in mapping.items():
        matches = [h for h in holders if abs(h['x']*width-x) <= 2 and abs(h['y']*height-y) <= 2]
        if not matches:
            continue
        h = matches[0]
        if len(matches) != 1 or h.get('unitId',uid) != uid or any(
                other is not h and other.get('unitId') == uid for other in holders):
            return
        if not h.get('unitId') and not any(i['id'].endswith('_Emblem') for i in h['items']):
            updates.append((h,uid,round(value*100)))
    for holder, uid, percent in updates:
        holder.update(unitId=uid, unitSource='스킬·시작 마나 추정', openingMana=percent)
