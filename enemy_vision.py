"""Extra opponent-only evidence from saved opening images. No live capture."""
import math
from collections import Counter

import cv2
import numpy as np
from PIL import Image

import body_vision as body
import board_cues
import opening_mana as mana
from recordings import compact_shop_button, reviewed_combat_span, view_breaks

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
    return _descriptor(pixels)[0]


def opponent_pose(pixels, x, y):
    features, detail = _descriptor(pixels)
    if features is not None:
        return body.Body(1, x, y, features, detail)


def _descriptor(pixels):
    """Match small top-facing models whose heads fall above the normal crop."""
    p = cv2.resize(pixels, (34, 34), interpolation=cv2.INTER_AREA).astype(np.float32)
    gray = cv2.cvtColor(p, cv2.COLOR_RGB2GRAY)
    dx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, scale=.125)
    dy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, scale=.125)
    edge = cv2.magnitude(dx, dy)
    if np.count_nonzero(edge[4:28, 6:28] > 12) < 60:
        return None, 0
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
    return np.clip(np.rint(vectors * 508), -127, 127).astype(np.int8), int(np.count_nonzero(edge[5:26, 8:26] > 12))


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
        pose = opponent_pose(np.asarray(patch.convert('RGB')), x/image.width, y/image.height)
        if pose is not None:
            result.append(pose)
    return result


def following(group, slot):
    """Use the recorded timeline. Never cross a possible scout switch."""
    if group.get('captureUnavailable') or group.get('captureGaps') or group.get('unreadableFrames'):
        return None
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
    if not reviewed_combat_span(group, slot, name):
        return None
    if any(start <= t <= times[name] for t in view_breaks(group)):
        return None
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


def same_stage(image, group):
    """A matching board background does not rule out a new round."""
    import round_hud
    stage = group.get('stage')
    return not stage or round_hud.stage_number(image) in (None, stage)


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
            if image.size != size or compact_shop_button(image) or banner(image) or not same_stage(image, group):
                return
            a, b = row['_strip'], strip(image)
            if min(a.std(), b.std()) < 20 or cv2.matchTemplate(
                    a, b[2:-2, 3:-3], cv2.TM_CCOEFF_NORMED).max() < .91:
                return
            later = board_cues.markers(image, equipment=True)
            if not stable(bars, later, image.height/804):
                return
            poses = scan(image, later, later=True)
            row['_uncovered'] = (following_slot, poses)
            if row.get('_coveredParts'):
                import local_parts
                local_parts.refresh_covered(row, image, later, poses)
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


def central_vectors(features):
    """Balance edges, contrast and colour, discarding the equipment-heavy top."""
    a = np.asarray(features, np.float32).reshape(-1, 13, 11, 9)[:, 2:12, 1:10]
    colour = a[..., 6:]
    colour = colour - colour.mean((1, 2), keepdims=True)
    def normalize(v):
        return body.unit_vectors(v.reshape(len(v), -1))
    return np.concatenate([normalize(a[..., :3])*.5, normalize(a[..., 3:6])*.5,
                           normalize(colour)*np.sqrt(np.float32(.5))], axis=1)


def paired_gallery(samples):
    refs = [(uid, v) for side, uid, v in samples if side == 1]
    if len({uid for uid, _ in refs}) < 10:
        return None
    labels, vectors = zip(*refs)
    return np.array(labels), body.unit_vectors(vectors), central_vectors(vectors)


def consistent_shape(pose, gallery):
    """Both the original and masked descriptors must vote for the same label."""
    labels, original, central = gallery
    full = np.einsum('ij,kj->ik', body.unit_vectors(pose.features), original).max(axis=0)
    copies = full > .9999
    full[copies] = -1
    j = full.argmax()
    uid = str(labels[j])
    others = labels != uid
    if full[j] < .43 or copies[others].any() or full[j]-full[others].max() < .01:
        return
    features = central_vectors(pose.features)
    masked = np.einsum('ij,kj->ik', features, central).max(axis=0)
    masked[copies] = -1
    lead = masked[~others].max()
    if lead >= .53 and lead-masked[others].max() >= .09:
        return uid, round(float(lead), 3)


def opening_similarity(pose, peer, minimum):
    """Independent whole/centre scores. Reject copied frames at either review threshold."""
    def strongest(a, b):
        return cv2.gemm(a, b, 1, None, 0, flags=cv2.GEMM_2_T).max()
    full = strongest(body.unit_vectors(pose.features), body.unit_vectors(peer.features))
    if not minimum <= full < .9999:
        return None
    return full, strongest(central_vectors(pose.features), central_vectors(peer.features))


def similar_openings(pose, peer):
    scores = opening_similarity(pose, peer, .60)
    return scores is not None and scores[1] >= .65


def shape_fits(stats, y, fill):
    band = mana.lane(y)
    distance = stats.get('range') or 0
    if not distance or not band or fill is None:
        return False
    if (band == 'rear' and distance < 4) or (band == 'front' and distance > 2):
        return False
    ratio = mana.expected(stats)
    if stats.get('maxMana') == 0:
        return fill == 0
    return ratio is not None and abs(fill-ratio) <= .04


def complete_openings(groups, cast_counts, roster, samples, paused):
    """Local observations only. Do not add these estimates to the training gallery."""
    gallery = paired_gallery(samples)
    for key, row in groups.items():
        if paused():
            return
        readings = row.get('_readings')
        if not readings:
            continue
        enrich(row, cast_counts[key], readings, roster, gallery)


def enrich(row, casts, readings, roster, gallery):
    gear = row['gear']
    aspect = gear['aspect']
    team = row['teams'][1]
    known = {u['id'] for u in team}
    spells = {u['id'] for u in team if u['source'] == '교전 스킬 추정'}
    racks = [h for h in gear['holders'] if h['team']]
    marks = [m for m in row.get('bodyMatches', ()) if m['team']]
    used = {h.get('unitId') for h in racks} | {m['id'] for m in marks}
    poses = row.get('_opponents', ())
    choices = []
    for x, y, fill in readings:
        here = [h for h in racks if mana.same_point(h, x, y, aspect)]
        if len(here) > 1 or any(h.get('unitId') for h in here):
            continue
        if any(not m.get('frame') and mana.same_point(m, x, y, aspect) for m in marks):
            continue
        rack = here[0] if here else None
        votes = {}
        similarity = None
        if rack:
            items = [it['id'] for it in rack['items'] if it['similarity'] >= .80]
            if not items:
                continue
            # The exclusive horn changes Bard's mana cost from 80 to 210.
            horn = max((it['similarity'] for it in rack['items'] if it['id'] == 'DA_Bard19_UniqueItem'), default=0)
            if 'DA_Bard19' in roster and (horn >= .80 or
                    (horn >= .72 and len(items) >= 2 and fill is not None and abs(fill-20/210) < .025)):
                votes['DA_Bard19'] = '전용 장비 대조'
            elif (not horn and (fill != 0 or len(items) >= 2)
                  and not any(it['id'].endswith('_Emblem') for it in rack['items'])):
                for uid in spells:
                    if mana.spell_match(uid, roster, casts, readings, y, fill):
                        votes[uid] = '교전 스킬·마나·위치 추정'
        elif fill and fill >= .18 and all(v is not None for _, sy, v in readings if mana.lane(sy) == mana.lane(y)):
            for uid in spells:
                if mana.spell_match(uid, roster, casts, readings, y, fill):
                    votes[uid] = '교전 스킬·마나·위치 추정'
        if gallery and fill is not None:
            body_here = [p for p in poses if abs(p.x-x)*aspect < .006 and abs(p.y-y) < .006]
            if len(body_here) == 1:
                visual = consistent_shape(body_here[0], gallery)
                if visual and shape_fits(roster[visual[0]]['stats'], y, fill):
                    uid, similarity = visual
                    votes.setdefault(uid, '외형·마나·위치 추정')
        if len(votes) != 1:
            continue
        uid, source = next(iter(votes.items()))
        if uid in used or casts[uid] > 1 or (uid not in known and 1 in row.get('confirmed', ())):
            continue
        choices.append((uid, source, rack, x, y, fill, similarity))
    counts = Counter(c[0] for c in choices)
    room = len(team) + sum(n == 1 and u not in known for u, n in counts.items()) <= row['bars'][1]
    for uid, source, rack, x, y, fill, score in choices:
        if counts[uid] != 1:
            continue
        if uid not in known:
            if not room:
                continue
            team.append(dict(id=uid, source=source))
        if rack:
            rack.update(unitId=uid, unitSource=source)
            if fill is not None and source != '전용 장비 대조':
                rack['openingMana'] = round(fill*100)
        if not rack and score is None:
            row.setdefault('positionMatches', []).append(dict(team=1, id=uid, x=round(x,5), y=round(y,5),
                openingMana=round(fill*100), source=source))
        if score is not None:
            row.setdefault('bodyMatches', []).append(dict(team=1, id=uid, x=round(x,5), y=round(y,5),
                equipped=bool(rack), similarity=score, source=source))
