"""Compact pose matching for finished TFT captures. No screenshots are stored here."""
import base64
from dataclasses import dataclass
import json

import cv2
import numpy as np


# A small collar around the 48x40 central area absorbs camera/idle motion.
# The crop starts below the health bar, item strip and star badge.
WIDTH, HEIGHT = 64, 56
DIM = 10 * 12 * 6
OFFSETS = ((2, 2), (1, 2), (3, 2), (2, 1), (2, 3), (1, 1), (1, 3), (3, 1), (3, 3), (2, 4), (1, 4), (3, 4))
SCHEMA = 1
MAX_REFERENCES = 440


@dataclass(eq=False)
class Body:
    side: int
    x: float
    y: float
    features: np.ndarray
    detail: int | None = None


def describe(pixels):
    """Shape, local luminance and opponent colors. Ignore broad board lighting."""
    gray, cr, cb = cv2.split(cv2.cvtColor(pixels, cv2.COLOR_RGB2YCrCb))
    dx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3, scale=.125)
    dy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3, scale=.125)
    edge = cv2.magnitude(dx, dy)
    center = edge[8:-8, 12:-12]
    if np.count_nonzero(center >= 14) < 115 or np.count_nonzero(np.abs(dx[8:-8, 12:-12]) > 10) < 65:
        return None
    # Suppress flat floor colors. Pool high-frequency detail before downsampling.
    planes = cv2.merge((dx, dy, edge, gray.astype(np.float32), cr.astype(np.float32), cb.astype(np.float32)))
    planes = cv2.resize(planes, (16, 14), interpolation=cv2.INTER_AREA)
    planes[:, :, 3:] -= cv2.GaussianBlur(planes[:, :, 3:], (9, 9), 2)

    views = np.stack([planes[y:y+10, x:x+12] for x, y in OFFSETS])
    views -= views.mean(axis=(1, 2), keepdims=True)
    # Joint normalization keeps weak color noise from dominating grayscale units.
    views *= np.array([1, 1, 1.35, .53, .9, .9], np.float32)
    views *= np.array([.45, .65, .85, 1, 1, 1, 1, 1, 1, .85, .65, .45], np.float32)[None, None, :, None]
    vectors = views.reshape(len(OFFSETS), DIM)
    vectors /= np.maximum(1, np.linalg.norm(vectors, axis=1, keepdims=True))
    return np.clip(np.rint(vectors * 508), -127, 127).astype(np.int8)


def banner_overlap(x, y, aspect):
    """Conservative bounds in normalized bar coordinates, including rounding."""
    return abs(x-.5)*aspect <= .196 and y < .18


def scan(image, bars, covered=False):
    scale = image.height / 804
    bodies = []
    for side, markers in enumerate(bars):
        for x, y in markers[:14]:
            # Don't let the shared combat title become an appearance template.
            if covered and side == 1 and banner_overlap(x/image.width, y/image.height, image.width/image.height):
                continue
            # An overlapping bar would teach the matcher its equipment instead.
            if any(abs(x-a) < 34*scale and 9*scale < b-y < 65*scale
                   for group in bars for a, b in group):
                continue
            box = (x-32*scale, y+26*scale, x+32*scale, y+82*scale)
            if min(box) < 0 or box[2] > image.width or box[3] > image.height:
                continue
            patch = image.crop(box)
            if patch.size != (WIDTH, HEIGHT):
                patch = patch.resize((WIDTH, HEIGHT))
            vector = describe(np.asarray(patch))
            if vector is not None:
                bodies.append(Body(side, x/image.width, y/image.height, vector))
    return bodies


# Indices, player details, coordinates, and raw pixels are deliberately absent
# from the optional, local-only, season-bound appearance library.
def encode(samples, data):
    if len(samples) > MAX_REFERENCES:
        raise ValueError('Too many body samples')
    return dict(schema=SCHEMA, season=data['set'], version=data['dataVersion'],
                samples=[[side, uid, base64.b64encode(vector.tobytes()).decode('ascii')]
                         for side, uid, vector in samples])


def load(path, data, roster, dimension=DIM):
    try:
        if path.stat().st_size > (320_000 if dimension == DIM else 810_000):
            return []
        obj = json.loads(path.read_bytes())
        if (obj['schema'] != SCHEMA or obj['season'] != data['set'] or
                obj['version'] != data['dataVersion'] or len(obj['samples']) > MAX_REFERENCES):
            return []
        samples = []
        for side, uid, text in obj['samples']:
            if type(side) is not int or side not in (0, 1) or uid not in roster:
                continue
            v = np.frombuffer(base64.b64decode(text, validate=True), np.int8)
            if v.size == dimension and 400 <= np.linalg.norm(v.astype(np.float32)) <= 540:
                samples.append((side, uid, v))
        return samples
    except (KeyError, OSError, TypeError, ValueError, RecursionError):
        return []


def holder(row, body):
    racks = [h for h in row['gear']['holders'] if h['team'] == body.side
             and abs(h['x']-body.x)*row['gear'].get('aspect', 2) < .006 and abs(h['y']-body.y) < .006]
    return racks[0] if len(racks) == 1 else None


DIRECT = {'결과 장비 대조', '교전 장비·결과 대조', '교전 스킬·장비 추정', '스킬·시작 마나 추정', '성급·사거리 추정'}
SOURCE = '기물 외형 추정'


def unit_vectors(values):
    matrix = np.array(values, np.float32, copy=True)
    matrix /= np.maximum(1, np.linalg.norm(matrix, axis=-1, keepdims=True))
    return matrix


def identify(rows, samples, paused=lambda: False):
    """Rank per champion, not per pose. Never feed predictions back into the bank."""
    ordered = list(rows.values())
    for side in (0, 1):
        bank = [(uid, v, None, None) for team, uid, v in samples if team == side]
        for row in ordered:
            for body in row.get('_bodies', ()):
                if side != body.side:
                    continue
                h = holder(row, body)
                if (h and h.get('unitId') and h.get('unitSource') in DIRECT
                        and len(bank) < MAX_REFERENCES+96):
                    bank.append((h['unitId'], body.features[0], row, body))
        if not bank:
            continue
        labels = {v[0] for v in bank}
        gallery = unit_vectors([v[1] for v in bank])
        for row in ordered:
            if paused():
                return
            entries = row['teams'][side]
            known = {u['id'] for u in entries}
            occupied = {h['unitId'] for h in row['gear']['holders'] if h['team'] == side and h.get('unitId')}
            proposals = {}
            for body in row.get('_bodies', ()):
                if body.side != side:
                    continue
                h = holder(row, body)
                if h and h.get('unitId'):
                    continue
                # Small single-thread contraction. Do not dispatch to a threaded
                # BLAS implementation or allocate a full fight-by-fight matrix.
                scores = np.einsum('ij,kj->ik', unit_vectors(body.features), gallery).max(axis=0)
                best = {}
                for j in np.argsort(-scores):
                    uid, _, origin, _ = bank[j]
                    if origin is row or (origin is None and scores[j] > .9999):
                        continue
                    if uid not in best:
                        best[uid] = (float(scores[j]), j)
                        if len(best) == 2:
                            break
                if not best:
                    continue
                uid = next(iter(best))
                score, j = best[uid]
                margin = score - max((v for k, (v, _) in best.items() if k != uid), default=0)
                # These are similarity cutoffs, not probabilities. A new roster
                # entry needs a wider lead than locating an already known unit.
                if uid in occupied or margin < .12:
                    continue
                if uid in known:
                    if h is None or score < (.50 if len(labels) >= 4 else .7):
                        continue
                elif (score < (.55 if len(labels) >= 8 else .72) or margin < .16
                      or len(labels) < 4 or side in row.get('confirmed', ())
                      or len(entries) >= row['bars'][side]):
                    continue
                proposals.setdefault(uid, []).append((score, body, h, *bank[j][2:]))
            unique = [(uid, opts[0]) for uid, opts in proposals.items() if len(opts) == 1]
            room = len(entries) + sum(uid not in known for uid, _ in unique) <= row['bars'][side]
            for uid, (score, body, rack, origin, anchor) in unique:
                if uid not in known:
                    if not room:
                        continue
                    entries.append(dict(id=uid, source=SOURCE))
                if rack is not None:
                    rack.update(unitId=uid, unitSource=SOURCE)
                    if origin is not None:
                        rack['witness'] = dict(index=origin['index'], stage=origin['stage'],
                                               capture=origin['gear']['capture'], aspect=origin['gear']['aspect'],
                                               x=anchor.x, y=anchor.y)
                row.setdefault('bodyMatches', []).append(dict(
                    team=side, id=uid, x=round(body.x, 5), y=round(body.y, 5),
                    similarity=round(score, 3), equipped=rack is not None))
