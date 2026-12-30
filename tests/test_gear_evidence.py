import base64
import json
import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np
from PIL import Image

import gear_evidence as gear


class GearTest(unittest.TestCase):
    def test_recovered_opponent_bar_and_rack_share_one_opening_point(self):
        _,version,*_=gear._index()
        image=Image.new('RGB',(1428,804))
        original=dict(team=0,x=.5,y=.4)
        info=dict(version=version,holders=[],points=[original])
        bars=[]
        items=[dict(id='a',similarity=.94)]*3
        with patch.object(gear,'_extra_markers',return_value=[(364,90)]), \
                patch.object(gear,'_icons',return_value=items):
            for _ in range(2):
                gear.recover_opponents(image,info,bars)
            self.assertEqual(len(info['holders']),1)
            self.assertEqual(bars,[(714,125)])
            self.assertEqual(info['points'],[original,dict(team=1,x=.5,y=round(125/804,4))])
            self.assertEqual(info['points'][1]['y'],info['holders'][0]['y'])
            # A duplicate edge on an existing bar must not add a second point.
            other=dict(version=version,holders=[],points=[original])
            gear.recover_opponents(image,other,[(715,126)])
            self.assertEqual(other['points'],[original])
            # Legacy boards restore all their points together in unit_evidence.
            legacy=dict(version=version,holders=[],points=[])
            gear.recover_opponents(image,legacy,[])
            self.assertFalse(legacy['points'])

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

        catalog = gear._index()[-1]
        def recover(known):
            return gear.complete_rack(img, 100, 50, known, keys, matrix, catalog)
        added = recover(found[:1])
        self.assertEqual([m['id'] for m in added], names[1:])
        self.assertTrue(added[0]['recovered'])
        self.assertEqual(recover(found), [])
        self.assertEqual(recover([dict(found[0], similarity=.61)]), [])
        self.assertEqual(recover([dict(found[0], id='not-in-set')]), [])
        img[58:74, 89:105] = 0
        self.assertEqual(recover(found[:1]), [])

    def test_withhold_mismatched_version(self):
        image = Image.new('RGB', (1200, 804))
        season, version, keys, _, items = gear._index()
        self.assertIsNone(gear.inspect(image, {'set': season, 'dataVersion': 'unknown'}, 2))
        self.assertIsNone(gear.inspect(image, {'set': season+1, 'dataVersion': version}, 2))
        self.assertTrue(set(keys).issubset(items))

    def test_two_clear_anchors_can_rescue_a_faint_trailing_icon(self):
        _, _, keys, matrix, _ = gear._index()
        features = json.loads(Path(gear.__file__).with_name('item-signatures.json').read_bytes())['features']
        ids = ['DA_Component_TearOfTheGoddess', 'DA_GuinsoosRageblade', 'DA_Bard19_UniqueItem']
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        for j, uid in enumerate(ids):
            icon = np.frombuffer(base64.b64decode(features[uid]), np.uint8).reshape(8, 8, 3)
            x = 69 + 20*j
            image[58:74, x:x+16] = icon.repeat(2, axis=0).repeat(2, axis=1)
        image[58:60, 109:125] = 170
        first = gear._icons(image, 100, 50, keys, matrix)
        self.assertEqual([m['id'] for m in first], ids[:2])
        resolved = gear._icons(image, 100, 50, keys, matrix, bridge=True)
        self.assertEqual([m['id'] for m in resolved], ids)
        self.assertEqual(first, resolved[:2])
        image[58:74, 109:125] = 0
        self.assertEqual(gear._icons(image, 100, 50, keys, matrix, bridge=True), first)
