"""Synthetic shapes and vectors only. Never read the player's library."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

import body_vision as vision


def features(seed):
    pixels = np.random.default_rng(seed).integers(0, 256, (56, 64, 3), np.uint8)
    return vision.describe(pixels)


def fight(seed=0, side=1, equipped=True):
    h = dict(team=side, x=.53, y=.2, items=[])
    return dict(index=seed, stage='3-2', bars=[4, 4], teams=[[], []],
                gear=dict(holders=[h] if equipped else [], capture=1, aspect=2),
                _bodies=[vision.Body(side,.53,.2,features(seed))])


def gallery():
    return [(1, str(i), features(i)[0]) for i in range(8)]


class BodyVision(unittest.TestCase):
    def test_banner_skips_only_the_hidden_opponent_template(self):
        image = Image.fromarray(np.random.default_rng(7).integers(0,256,(804,1440,3),np.uint8))
        bars = [[(720,400)], [(720,90), (1030,90), (720,205)]]
        clear = vision.scan(image, bars)
        covered = vision.scan(image, bars, covered=True)
        self.assertEqual(len(clear), 4)
        self.assertEqual(len(covered), 3)
        for found, original in zip(covered, [clear[0], clear[2], clear[3]]):
            self.assertEqual((found.side, found.x, found.y), (original.side, original.x, original.y))
            np.testing.assert_array_equal(found.features, original.features)

    def test_flat_crops_occlusion_and_health_bar_icons(self):
        self.assertIsNone(vision.describe(np.zeros((56,64,3), np.uint8)))
        image = Image.fromarray(np.random.default_rng(8).integers(0,256,(804,1280,3),np.uint8))
        markers = [[],[(400,180)]]
        body, = vision.scan(image, markers)
        image.paste('red', (365,180,435,206))
        np.testing.assert_array_equal(body.features, vision.scan(image, markers)[0].features)
        markers[0].append((406,207))
        self.assertFalse(any(b.side for b in vision.scan(image, markers)))

    def test_independent_pose_restores_unarmed_champion_and_equipment(self):
        for equipped in (True, False):
            row = fight(equipped=equipped)
            row['_bodies'][0].features = np.roll(features(0), 1, axis=0).copy()
            row['_bodies'][0].features[1] //= 2
            row['_bodies'][0].features[1, :40] = 0
            vision.identify({'1':row}, gallery())
            self.assertEqual(row['teams'][1][0]['id'], '0')
            self.assertEqual(row['bodyMatches'][0]['equipped'], equipped)
            if equipped:
                self.assertEqual(row['gear']['holders'][0]['unitId'], '0')

    def test_no_transfer_between_teams_no_ties_or_overwrite(self):
        for case in ('same', 'ambiguous', 'duplicate', 'occupied', 'confirmed', 'capacity', 'side', 'paused'):
            with self.subTest(case=case):
                row = fight(side=0 if case == 'side' else 1)
                refs = gallery()
                if case != 'same':
                    refs[0][2][:40] = 0
                if case == 'ambiguous':
                    refs.append((1, 'twin', refs[0][2]))
                if case == 'duplicate':
                    row['_bodies'].append(vision.Body(1,.63,.25,features(0)))
                if case == 'occupied':
                    row['gear']['holders'][0]['unitId'] = 'X'
                if case == 'confirmed':
                    row['confirmed'] = [1]
                if case == 'capacity':
                    row['bars'][1] = 0
                vision.identify({'1':row}, refs, lambda:case == 'paused')
                self.assertNotIn('bodyMatches', row)
                self.assertEqual(row['teams'], [[],[]])

    def test_direct_anchor_only_and_no_reference_file_needed(self):
        for direct in (True,False):
            first, last = fight(), fight()
            first['teams'][1].append(dict(id='X'))
            last['gear']['holders'][0].update(unitId='X', unitSource='결과 장비 대조' if direct else vision.SOURCE)
            last['index'] = 8
            vision.identify({'1':first, '8':last}, [])
            h = first['gear']['holders'][0]
            self.assertEqual('unitId' in h, direct)
            if direct:
                self.assertEqual(h['witness']['index'], 8)

    def test_local_features_are_optional_bounded_and_version_specific(self):
        data = dict(set=19, dataVersion='a')
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'body-library.json'
            self.assertFalse(vision.load(path, data, {}))
            path.write_text(json.dumps(vision.encode(gallery(),data)))
            self.assertEqual(len(vision.load(path, data, {'1':{}})), 1)
            for current in (dict(data,set=20), dict(data,dataVersion='b')):
                self.assertFalse(vision.load(path, current, {'1':{}}))
            for bad in ('[]', '!', '{}', 'x'*320001):
                path.write_text(bad)
                self.assertFalse(vision.load(path, data, {}))
