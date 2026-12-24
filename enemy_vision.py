"""Extra opponent-only evidence from saved opening images. No live capture."""
import math
from collections import Counter

import cv2
import numpy as np
from PIL import Image

import body_vision as body
import board_cues
from recordings import compact_shop_button

DIM = 13 * 11 * 9
OPENINGS = ('before-bars', 'both-bars', 'opening', 'opening-alt', 'opening-late')
AFTER = '배너 후 외형 추정'


def banner(image):
    """Simultaneous white lettering and a long cyan streak near the board center."""
    scale, cx = image.height/804, image.width/2
    patch = image.crop((cx-140*scale, 40*scale, cx+140*scale, 180*scale))
    rgb = np.asarray(patch.resize((280, 140)).convert('RGB'), np.int16)
    r, g, b = rgb.transpose(2, 0, 1)
    streak = ((b > 217) & (g > 171) & (b-r > 30)).sum(1)
    text = (rgb[40:125,112:168].min(2) >= 200).sum(1)
    return bool(streak.max() >= 92 and (text >= 8).sum() >= 24)


def describe(pixels):
    """Match small top-facing models whose heads fall above the normal crop."""
    p = cv2.resize(pixels, (34, 34), interpolation=cv2.INTER_AREA).astype(np.float32)
    gray = cv2.cvtColor(p, cv2.COLOR_RGB2GRAY)
    dx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, scale=.125)
    dy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, scale=.125)
    edge = cv2.magnitude(dx, dy)
    if np.count_nonzero(edge[4:28, 6:28] > 12) < 60:
        return None
    local = p - cv2.GaussianBlur(p, (15, 15), 4)
    mask = np.clip(cv2.GaussianBlur(edge, (5, 5), 1)/20, 0, 1)
    color = (p - p.mean(2, keepdims=True))*mask[:, :, None]
    planes = np.dstack([dx, dy, edge, local*.48, color*.33])
    f = cv2.resize(planes, (17, 17), interpolation=cv2.INTER_AREA)
    f[:3] *= .45  # Equipment row may overlap the upper part of a short unit.
    weights = np.array([.35, .6, .9, 1, 1, 1, 1, 1, .9, .6, .35], np.float32)
    views = np.stack([f[y:y+13, x:x+11] for y in range(5) for x in range(7)])
    views *= weights[None, None, :, None]
    views -= views.mean((1, 2), keepdims=True)
    vectors = body.unit_vectors(views.reshape(len(views), -1))
    return np.clip(np.rint(vectors * 508), -127, 127).astype(np.int8)


def scan(image, bars, covered=False, later=False):
    scale, cx = image.height/804, image.width/2
    result = []
    for x, y in bars[1][:14]:
        # Do not identify a banner, arena edge, or the body under another bar.
        center = abs(x-cx) <= 157*scale and y < 144*scale
        if (covered and center) or (later and y >= 144*scale) or abs(x-cx) > 307*scale or y > image.height*.37:
            continue
        if any(abs(a-x) < 41*scale and 7*scale < b-y < 62*scale for group in bars for a,b in group):
            continue
        patch = image.crop((x-34*scale, y+8*scale, x+34*scale, y+76*scale))
        features = describe(np.asarray(patch.convert('RGB')))
        if features is not None:
            result.append(body.Body(1, x/image.width, y/image.height, features))
    return result


def following(group, slot):
    """Use the recorded timeline. Never cross a possible scout switch."""
    times = group.get('frameTimes', {})
    if not isinstance(times, dict):
        return None
    start = times.get(slot)
    if slot not in OPENINGS or not isinstance(start, (int, float)) or not math.isfinite(start):
        return None
    choices = []
    for name in OPENINGS:
        stamp = times.get(name)
        if name not in group['frames'] or not isinstance(stamp, (int, float)):
            continue
        if 1 <= stamp-start <= 4.65:
            choices.append((stamp-start, name))
    if not choices:
        return None
    name = min(choices)[1]
    for blocked in group.get('compactShopFrames', ()):
        t = times.get(blocked)
        if not isinstance(t, (int, float)) or not math.isfinite(t) or start <= t <= times[name]:
            return None
    return name


def stable(before, after, scale):
    """Require stationary, one-to-one landmarks in both armies."""
    if len(before) != 2 or len(after) != 2:
        return False
    for left, right in zip(before, after):
        matches = []
        for x, y in left:
            near = [(a,b) for a,b in right if abs(a-x) < 17*scale and abs(b-y) < 17*scale]
            if len(near) == 1:
                matches.extend(near)
        if sum(n == 1 for n in Counter(matches).values()) < 2:
            return False
    return True


def supplement(directory, group, row, captured, strip):
    geometry = row.pop('_openingScene', None)
    if not geometry:
        return
    slot, size, bars = geometry
    following_slot = following(group, slot)
    if not following_slot:
        return
    path = captured(directory, group, following_slot)
    if not path:
        return
    try:
        with Image.open(path) as image:
            if image.size != size or compact_shop_button(image) or banner(image):
                return
            a, b = row['_strip'], strip(image)
            if min(a.std(), b.std()) < 20 or cv2.matchTemplate(
                    a, b[2:-2, 3:-3], cv2.TM_CCOEFF_NORMED).max() < .91:
                return
            later = board_cues.markers(image, equipment=True)
            if not stable(bars, later, image.height/804):
                return
            row['_uncovered'] = (following_slot, scan(image, later, later=True))
    except (OSError, ValueError, cv2.error):
        return


def identify(rows, samples, paused):
    bank = [(uid, vector, None) for side, uid, vector in samples if side == 1]
    for row in rows.values():
        for pose in row.get('_opponents', []):
            h = body.holder(row, pose)
            if (h and h.get('unitId') and h.get('unitSource') in body.DIRECT
                    and len(bank) < body.MAX_REFERENCES+96):
                bank.append((h['unitId'], pose.features[17], row))
    if not bank:
        return
    gallery = body.unit_vectors([vector for _, vector, _ in bank])
    labels = len({uid for uid, _, _ in bank})
    for row in rows.values():
        if paused():
            return
        resolve(row, row.get('_opponents', ()), None, bank, gallery, labels)
        if row.get('_uncovered'):
            slot, poses = row['_uncovered']
            resolve(row, poses, slot, bank, gallery, labels)


def resolve(row, poses, slot, bank, gallery, labels):
    # A later frame can add a name, never transfer a position or item to the opener.
    team = row['teams'][1]
    known = {u['id'] for u in team}
    occupied = {h.get('unitId') for h in row['gear']['holders'] if h['team']}
    marked = [m for m in row.get('bodyMatches', ()) if m['team']]
    proposals = {}
    for pose in poses:
        h = None if slot else body.holder(row, pose)
        if (h and h.get('unitId')) or any(abs(m['x']-pose.x)<.01 and abs(m['y']-pose.y)<.02 for m in marked):
            continue
        scores = np.einsum('ij,kj->ik', body.unit_vectors(pose.features), gallery).max(axis=0)
        # Replaying a reference image requires a second, independent pose.
        # An exact copy may veto a conflict but cannot vote for itself.
        copies = set()
        top, lead, runner, direct = None, 0, 0, False
        for j in np.argsort(-scores):
            uid, _, origin = bank[j]
            if origin is row:
                continue
            if origin is None and scores[j] > .9999:
                copies.add(uid)
                continue
            if top is None:
                top, lead, direct = uid, float(scores[j]), origin is not None
            elif top != uid:
                runner = float(scores[j])
                break
        if (top is None or top in occupied or copies - {top}
                or lead-runner < .135 or (direct and lead < .72)):
            continue
        if slot and abs(pose.x-.5)*row['gear']['aspect'] > 157/804 and lead < .65:
            continue
        if top in known:
            if not h or lead < (.51 if labels >= 6 else .72):
                continue
        elif (1 in row.get('confirmed', ()) or labels < 4 or len(team) >= row['bars'][1]
              or lead < (.505 if slot else .55) or (labels < 10 and lead < .72)):
            continue
        proposals.setdefault(top, []).append((pose, h, lead))
    unique = [(uid, choices[0]) for uid, choices in proposals.items() if len(choices) == 1]
    room = len(team)+sum(uid not in known for uid, _ in unique) <= row['bars'][1]
    for uid, (pose, rack, score) in unique:
        if uid not in known:
            if not room:
                continue
            team.append(dict(id=uid, source=AFTER if slot else body.SOURCE))
        if rack:
            rack.update(unitId=uid, unitSource=body.SOURCE)
        evidence = dict(team=1, id=uid, x=round(pose.x,5), y=round(pose.y,5),
                        equipped=bool(rack), similarity=round(score,3))
        if slot:
            evidence['frame'] = slot
            evidence['behindBanner'] = abs(pose.x-.5)*row['gear']['aspect'] <= 157/804
        row.setdefault('bodyMatches', []).append(evidence)
