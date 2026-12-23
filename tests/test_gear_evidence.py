import base64
import json
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import gear_evidence as gear


class GearTest(unittest.TestCase):
    def test_conservative_matching(self):
        _, _, keys, matrix, _ = gear._index()
        img = np.zeros((100, 200, 3), dtype=np.uint8)
        self.assertEqual(gear._icons(img, 100, 50, keys, matrix), [])
        features = json.loads(Path(gear.__file__).with_name('item-signatures.json').read_bytes())['features']
        names = ['DA_TitansResolve', 'DA_HandOfJustice']
        for k, name in enumerate(names):
            icon = np.frombuffer(base64.b64decode(features[name]), dtype=np.uint8).reshape(8, 8, 3)
            left = 70 + 19*k
            img[58:74, left:left+16] = icon.repeat(2, axis=0).repeat(2, axis=1)
        found = gear._icons(img, 100, 50, keys, matrix)
        self.assertEqual([m['id'] for m in found], names)
        self.assertEqual(gear._icons(img, 100, 90, keys, matrix), [])

    def test_withhold_mismatched_version(self):
        image = Image.new('RGB', (1200, 804))
        season, version, keys, _, items = gear._index()
        self.assertIsNone(gear.inspect(image, {'set': season, 'dataVersion': 'unknown'}, 2))
        self.assertIsNone(gear.inspect(image, {'set': season+1, 'dataVersion': version}, 2))
        self.assertTrue(set(keys).issubset(items))
