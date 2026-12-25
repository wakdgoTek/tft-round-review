from collections import Counter
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import body_vision
import catalog
import enemy_vision
import silhouettes as ss
from unit_evidence import equipment_fits


def pose(x=.5):
    return body_vision.Body(1, x, .24, np.ones((35, enemy_vision.DIM), np.int8))


def rack(x=.5, item='armor'):
    return dict(team=1, x=x, y=.24, items=[dict(id=item, similarity=.95)])


class SilhouetteTests(unittest.TestCase):
    def setUp(self):
        self.stats = dict(maxMana=100, startMana=40, range=1)
        self.roster = {'A':dict(stats=self.stats), 'B':dict(stats=self.stats)}
        self.one = self.row(1)
        self.two = self.row(2)
        self.two['gear']['holders'][0].update(unitId='A')

    def row(self,i):
        return dict(_trackable=True, _opponents=[pose()], _readings=[(.5,.24,.4)],
                    teams=[[],[]], bars=[3,3], index=i, stage=f'3-{i}',
                    gear=dict(aspect=2, capture=1, holders=[rack()]))

    def apply(self,rows,pairs,guess=None):
        with patch.object(ss,'predict',return_value=guess), patch.object(
                enemy_vision,'opening_similarity',return_value=(.81,.8)):
            ss.complete(dict(enumerate(rows)),pairs,{i:Counter() for i in range(len(rows))},
                        self.roster,{},lambda:False,equipment_fits)

    def test_model_scoped_to_set_and_version_and_corruption_is_optional(self):
        data=json.loads(catalog.BUNDLED.read_bytes())
        self.assertIsNone(ss.model(0, data['dataVersion']))
        bank=ss.model(data['set'],data['dataVersion'])
        self.assertEqual(len(set(bank[0])),48)
        self.assertTrue(set(bank[0]) <= {u['id'] for u in data['units']})
        with tempfile.TemporaryDirectory() as d, patch.object(ss,'MODEL',Path(d)/'bad'):
            ss.MODEL.write_bytes(b'{}')
            self.assertIsNone(ss.model(99,'bad'))
        ss.model.cache_clear()

    def test_no_propagation_through_another_round(self):
        third=self.row(3)
        self.apply([self.one,self.two,third],{0:[1],2:[0]})
        first=self.one['gear']['holders'][0]
        self.assertEqual(first['unitId'],'A')
        self.assertEqual(first['witness']['index'],2)
        self.assertNotIn('unitId',third['gear']['holders'][0])

    def test_exclude_scout_bad_mana_or_conflicting_items(self):
        for case in ('scout','gauge','gear','gloves','confirmed'):
            r=self.row(1)
            if case=='scout':r['_trackable']=False
            if case=='gauge':r['_readings']=[(.5,.24,None)]
            if case=='gear':r['gear']['holders']=[rack(item='bow')]
            if case=='gloves':r['gear']['holders']=[rack(item='DA_ThiefsGloves')]
            if case=='confirmed':r['confirmed']=[1]
            self.apply([r,self.two],{0:[1]})
            self.assertNotIn('unitId',r['gear']['holders'][0],case)

    def test_two_possible_positions_or_conflicting_names(self):
        r=self.one
        r['_opponents'].append(pose(.6))
        r['_readings'].append((.6,.24,.4))
        self.apply([r],{},('A',.8))
        self.assertFalse(r.get('bodyMatches'))
        other=self.row(1)
        self.apply([other,self.two],{0:[1]},('B',.8))
        self.assertNotIn('unitId',other['gear']['holders'][0])
        self.assertEqual(self.two['gear']['holders'][0]['unitId'],'A')

    def test_followup_keeps_correction_indices_and_only_links_stable_mana(self):
        for fill in (.4,.9,None):
            row=self.row(1)
            h=row['gear']['holders'][0]
            row['_readings']=[(.5,.24,fill)]
            row['_stationary']=[(h,.4,('A',.7),'opening')]
            self.apply([row],{})
            self.assertEqual('unitId' in h,fill==.4)
            if fill==.4:
                self.assertEqual(h['witness']['frame'],'opening')
                self.assertEqual(h['items'][0]['id'],'armor')

    def test_no_repeat_without_distinct_support(self):
        self.apply([self.one,self.two],{})
        self.assertFalse(self.one.get('bodyMatches'))
        self.one['_partial']=self.one.pop('_opponents')
        self.apply([self.one],{},('A',.9))
        self.assertFalse(self.one.get('bodyMatches'))
