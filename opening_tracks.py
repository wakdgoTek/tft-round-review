"""Sparse tracks around one completed combat. Coordinates stay on the review frame."""
import math
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

import board_cues
import enemy_vision as enemy
from recordings import combat_slot, compact_shop_button, excluded_frames


SLOTS = (*enemy.OPENINGS, 'planning')


def neighbors(group, slot):
    """At most one distinct exposure on either side. Never cross a blocked stamp."""
    if (slot not in SLOTS or group.get('viewBreaks') or group.get('captureGaps')
            or group.get('unreadableFrames') or group.get('captureUnavailable')):
        return []
    times = group.get('frameTimes', {})
    if not isinstance(times, dict) or slot not in times or not all(
            type(t) in (float, int) and 0 <= t < math.inf for t in times.values()):
        return []
    blocked = set(excluded_frames(group))
    for i, name in enumerate(group.get('reviewFrames', ()), 1):
        if not combat_slot(group, i):
            blocked.add(name)
    if any(k not in times for k in blocked):
        return []
    start = times[slot]
    result = []
    for direction in (-1, 1):
        options = [((times[n]-start)*direction, n) for n in SLOTS if n in times
                   and n in group['frames'] and .65 <= (times[n]-start)*direction <= 3.4]
        if options:
            dt, n = min(options)
            if not any(0 <= (times[k]-start)*direction <= dt for k in blocked):
                result.append(n)
    return result


def band(image, x, y):
    z = image.height/804
    box = x-28*z, y+10*z, x+28*z, y+26*z
    return np.asarray(image.crop(box).convert('L').resize((56, 16)))


def correlation(a, b):
    if min(a.std(), b.std()) < 16:
        return 0.
    return float(cv2.matchTemplate(a, b[1:-1, 2:-2], cv2.TM_CCOEFF_NORMED).max())


@dataclass
class Scene:
    size: tuple
    bars: list
    strip: np.ndarray
    icons: dict
    frames: list


def remember(group, slot, image, bars, strip, gear):
    if (slot not in SLOTS or slot != combat_slot(group, gear.get('capture')) or group.get('viewBreaks')
            or group.get('captureGaps') or group.get('unreadableFrames')):
        return None
    choices = neighbors(group, slot)
    icons = {}
    for x, y in bars[1][:14] if choices else ():
        if any(h['team'] and h.get('items') and abs(h['x']*image.width-x)<4 and
               abs(h['y']*image.height-y)<4 for h in gear['holders']):
            icons[x, y] = band(image, x, y)
    return Scene(image.size, bars, strip, icons, choices)


def associate(scene, image, bars):
    """Mutual unique matches. Follow displacement only with a distinct equipment strip."""
    z = image.height/804
    left, right = scene.bars[1][:14], bars[1][:14]
    links = {}
    for p in left:
        def close(a, b):
            return abs(a[0]-b[0]) <= 7*z and abs(a[1]-b[1]) <= 7*z
        near = [q for q in right if close(p, q)]
        if len(near)==1 and sum(close(a, near[0]) for a in left)==1:
            links[p] = near[0]
    if not scene.icons:
        return links
    icons = {q:band(image, *q) for q in right}
    scores = {(p,q):correlation(a,b) for p,a in scene.icons.items() for q,b in icons.items()
              if math.dist(p,q) <= 95*z}
    for p in scene.icons:
        if p in links:
            if scores.get((p, links[p]), 0) < .78:
                del links[p]
            continue
        matches = [q for q in right if scores.get((p,q), 0) >= .93]
        if len(matches)!=1 or matches[0] in links.values():
            continue
        q = matches[0]
        if any((p==a or q==b) and (p,q)!=(a,b) and s>.82 for (a,b),s in scores.items()):
            continue
        links[p] = q
    return links


def follow(scene, directory, group, captured, strip, targets, paused):
    result = {}
    if not scene or not targets:
        return result
    for name in scene.frames:
        if paused():
            break
        path = captured(directory, group, name)
        if not path:
            continue
        try:
            with Image.open(path) as image:
                if image.size != scene.size or compact_shop_button(image) or not enemy.same_stage(image, group):
                    continue
                z, cx = image.height/804, image.width/2
                if correlation(scene.strip, strip(image)) < .90:
                    continue
                bars = board_cues.markers(image, equipment=True)
                if not enemy.stable(scene.bars, bars, z):
                    continue
                covered = enemy.banner(image)
                for anchor, (x,y) in associate(scene, image, bars).items():
                    if paused():
                        return result
                    if anchor not in targets or (covered and abs(x-cx)<=157*z and y<144*z):
                        continue
                    if y > image.height*.37 or abs(x-cx)>307*z:
                        continue
                    if any(abs(x-a)<38*z and 7*z<b-y<60*z for side in bars for a,b in side):
                        continue
                    crop = image.crop((x-34*z,y+8*z,x+34*z,y+76*z))
                    p = enemy.opponent_pose(np.asarray(crop.convert('RGB')), x/image.width, y/image.height)
                    if p and p.detail >= 105:
                        result.setdefault(anchor, []).append((name, p))
        except (OSError, ValueError, cv2.error):
            continue
    return result


def resemblance(a, b):
    # Compare the centre with shifted views in the second frame.
    x = enemy.central_vectors(a.features[17:18])
    y = enemy.central_vectors(b.features)
    return float(np.einsum('ik,jk->ij', x, y).max())
