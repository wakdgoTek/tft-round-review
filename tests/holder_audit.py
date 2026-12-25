"""Local, aggregate-only evaluation on detached copies. See README for the input layout."""
import argparse
import base64
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from unittest.mock import patch

import cv2
import numpy as np

import armory
import body_vision
import catalog
import enemy_vision
import pose_classifier
import unit_evidence


SOURCES = {'body-library.json': 'ally', 'opponent-library.json': 'enemy', 'opponent-extra.json': 'enemy'}
MODES = ('held-out', 'packaged', 'personal')


def read(path):
    return json.loads(path.read_bytes())


def samples(root, data, games):
    """An origin is required for every row. A skipped row would shift all subsequent labels."""
    origins = read(root / 'origins.json')
    roster = {u['id']: u for u in data['units']}
    library = defaultdict(list)
    seen = set()
    for name, side in SOURCES.items():
        path = root / name
        if not path.exists() and name not in origins:
            continue
        dim = enemy_vision.DIM if side == 'enemy' else body_vision.DIM
        loaded = body_vision.load(path, data, roster, dim)
        ids = origins.get(name)
        if not loaded or not isinstance(ids, list) or len(ids) != len(read(path)['samples']) or len(ids) != len(loaded):
            raise ValueError('Missing, invalid or misaligned reference rows')
        for game, (team, uid, vector) in zip(ids, loaded):
            if type(game) is not int or game not in games or (side == 'enemy' and team != 1):
                raise ValueError('Invalid reference source or team')
            # The legacy body library has both teams but only ally rows
            # have the right role for the ally classifier. Opponent
            # descriptors come from the dedicated higher-dimensional files.
            if side == 'ally' and team != 0:
                continue
            key = side, vector.tobytes()
            if key in seen:
                raise ValueError('Duplicate reference across the sample pool')
            seen.add(key)
            library[side].append((game, uid, vector))
    if not library['enemy']:
        raise ValueError('No opponent labels')
    return library


def fold_models(library, held_out):
    """Train both sides without any samples from the target game, including quantization."""
    models = {}
    for side in pose_classifier.SPECS:
        training = [(uid, v) for game, uid, v in library.get(side, ()) if game != held_out]
        if sum(n >= 2 for n in Counter(uid for uid, _ in training).values()) < 2:
            raise ValueError('Insufficient independent training samples')
        labels, weights = pose_classifier.train(training, side)
        packed = pose_classifier.encode(labels, weights)
        raw = np.frombuffer(base64.b64decode(packed['weights']), np.int8)
        models[side] = labels, raw.reshape(weights.shape).astype(np.float32)/240
    return models


@dataclass
class Counts:
    eligible: int = 0
    fights: int = 0
    observed: int = 0
    assigned: int = 0
    labeled: int = 0
    correct: int = 0
    wrong: int = 0
    abstained: int = 0
    hinted_abstentions: int = 0
    hint_hits: int = 0

    def observe(self, actual, expected, hints):
        self.observed += 1
        self.assigned += bool(actual)
        if not expected:
            return
        self.labeled += 1
        if not actual:
            self.abstained += 1
            self.hinted_abstentions += bool(hints)
            self.hint_hits += expected in hints
        elif actual == expected:
            self.correct += 1
        else:
            self.wrong += 1


def truth_for(row, labels):
    # Use exact reference descriptors from this game only. No nearest-neighbor
    # guesses, final roster substitutions or predictions are used as labels.
    hits = defaultdict(list)
    for pose in row.get('_opponents', ()):
        holder = body_vision.holder(row, pose)
        if holder is not None:
            hits[id(holder)].append(labels.get(pose.features[17].tobytes()))
    return {k: values[0] for k, values in hits.items() if len(values) == 1 and values[0]}


def count_row(row, truth, totals):
    counters = [totals['all']]
    if row['stage'].split('-')[0] in ('3', '4'):
        counters.append(totals['middle'])
    for c in counters:
        c.fights += 1
    gear = row['gear']
    for h in gear['holders']:
        if h['team'] != 1 or not h.get('items'):
            continue
        points = [p for p in gear.get('points', ()) if p['team'] == 1 and
                  enemy_vision.mana.same_point(p, h['x'], h['y'], gear['aspect'])]
        hints = [s['id'] for s in points[0].get('suggestions', ())[:3]] if len(points) == 1 else []
        for c in counters:
            c.observe(h.get('unitId'), truth.get(id(h)), hints)


def verify_origins(row, game, origins):
    # A shuffled origin list can leak a held-out pose into the training set
    # even when its length and every game number are individually valid.
    for side, name, index in (('ally', '_bodies', 0), ('enemy', '_opponents', 17)):
        for pose in row.get(name, ()):
            if pose.side == int(side == 'enemy'):
                source = origins[side].get(pose.features[index].tobytes())
                if source is not None and source != game:
                    raise ValueError('Reference appears in a different game')


def replay(root, game, mode, library, data, totals, unreferenced):
    directory = root / 'recordings' / str(game)
    match = read(directory / 'match.json')
    labels = {v.tobytes(): uid for n, uid, v in library['enemy'] if n == game}
    scopes = [totals] if labels else [totals, unreferenced]
    for group in match['groups']:
        stage = group.get('stage') or ''
        if re.fullmatch(r'[2-9]-[12356]', stage):
            for scope in scopes:
                scope['all'].eligible += 1
                scope['middle'].eligible += stage[0] in '34'
        # Re-detect gear on disk. Do not score a previous inference or a user edit.
        if group.get('review'):
            group['review'].pop('gear', None)
    snapshot = directory / 'end-boards.json'
    boards = read(snapshot) if snapshot.exists() and not match.get('recoveredEnd') else []
    origins = {side: {v.tobytes(): n for n, _, v in library.get(side, ())} for side in pose_classifier.SPECS}
    models = (fold_models(library, game) if mode == 'held-out'
              else pose_classifier.load(data['set'], data['dataVersion']))
    if not models:
        raise ValueError('No matching model')
    reconcile = unit_evidence.reconcile
    truth = {}

    def before_inference(rows, *args, **kwargs):
        for row in rows.values():
            verify_origins(row, game, origins)
            truth.update(truth_for(row, labels))
        return reconcile(rows, *args, **kwargs)

    # Use the production pipeline. During held-out and packaged runs the
    # optional private galleries must stay empty, even for other matches.
    gallery = body_vision.load if mode == 'personal' else lambda *_: []
    with patch.object(body_vision, 'load', gallery), patch.object(pose_classifier, 'load', return_value=models), \
            patch.object(unit_evidence, 'reconcile', before_inference):
        result = unit_evidence.analyze(directory, match, data, root / 'logs', boards)
    if not result.get('groups'):
        raise ValueError('No replayable fights in a selected game')
    for row in result['groups'].values():
        for scope in scopes:
            count_row(row, truth, scope)


def audit(root, modes):
    root = root.resolve()
    if root.is_relative_to(catalog.DATA_DIR.resolve()) or root.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError('Use a detached copy outside the app and repository')
    games = sorted(int(p.name) for p in (root / 'recordings').iterdir() if p.is_dir() and p.name.isdecimal())
    if len(games) < 2 or min(games) < 1 or len(set(games)) != len(games):
        raise ValueError('At least two different numbered game folders are required')
    data = read(catalog.BUNDLED)
    library = samples(root, data, games)
    result = {'games': len(games), 'games_with_opponent_references': len({n for n, _, _ in library['enemy']})}
    with patch.object(catalog, 'DATA_DIR', root), patch.object(armory, 'CACHE', root / 'armory.local.json'), \
            patch.object(catalog, 'get_url', side_effect=AssertionError('Network disabled')):
        for mode in modes:
            if mode not in MODES:
                raise ValueError('Invalid model mode')
            totals = {'all': Counts(), 'middle': Counts()}
            unreferenced = {'all': Counts(), 'middle': Counts()}
            for game in games:
                replay(root, game, mode, library, data, totals, unreferenced)
            result[mode] = {group: asdict(c) for group, c in totals.items()}
            # This subset has no independent labels. Report coverage only.
            result[mode]['without_references'] = {
                group: {k: getattr(c, k) for k in ('eligible', 'fights', 'observed', 'assigned')}
                for group, c in unreferenced.items()
            }
            if not totals['all'].labeled:
                raise ValueError('No matching holder labels. Check season, origin order and samples.')
    return result


def compare(current, previous):
    # A higher number of assignments alone cannot pass a quality check.
    # Flag changes to the denominators for inspection, even on an apparent gain.
    for field in ('games', 'games_with_opponent_references'):
        if previous.get(field) != current[field]:
            raise ValueError('Different evaluation pool')
    for mode in MODES:
        if mode not in current:
            continue
        if mode not in previous:
            raise ValueError('Missing baseline mode: ' + mode)
        for part in ('all', 'middle'):
            new, old = current[mode][part], previous[mode][part]
            for key in ('eligible', 'observed', 'labeled'):
                if new[key] != old[key]:
                    raise ValueError(f'{mode}/{part}: check changed denominator {key}')
            if new['fights'] < old['fights'] or new['correct'] < old['correct'] or new['wrong'] > old['wrong']:
                raise ValueError(f'{mode}/{part}: fewer fights, fewer correct labels or more errors')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('copy', type=Path)
    parser.add_argument('--modes', nargs='+', choices=MODES, default=['held-out'])
    parser.add_argument('--baseline', type=Path, help='Compare with a previous JSON result on the same copies')
    args = parser.parse_args()
    cv2.setNumThreads(1)
    report = audit(args.copy, args.modes)
    print(json.dumps(report, indent=2))
    if args.baseline:
        try:
            compare(report, read(args.baseline))
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            parser.error(str(error))
