import json
import unittest
from unittest.mock import patch

import numpy as np

import local_parts as lp
from train_local_parts import fit


class PartRecognition(unittest.TestCase):
    def test_release_weights_require_exact_patch(self):
        catalog = json.loads(lp.MODEL.with_name('catalog.json').read_bytes())
        bank = lp.load(catalog['set'], catalog['dataVersion'])
        self.assertIsNotNone(bank)
        self.assertLessEqual(len(bank.ids), lp.LIMIT)
        self.assertLessEqual(set(bank.ids), {u['id'] for u in catalog['units']})
        self.assertIsNone(lp.load(catalog['set'], 'unseen'))
        self.assertIsNone(lp.load(-1, catalog['dataVersion']))

    def test_training_and_spatial_match(self):
        rng = np.random.default_rng(347)
        pixels = rng.integers(0, 256, (4,80,76,3), dtype=np.uint8)
        examples = [lp.parts(p) for p in pixels]
        labels = ['a','b','b','a']
        data = dict(units=[dict(id='a'),dict(id='b')], set=7, dataVersion='x')
        doc = fit(examples,labels,data)
        bank = lp.decode(doc,7,'x')
        for i,p in enumerate(pixels):
            scores = lp.compare(lp.encode(p,bank),bank.vectors,bank.colours)
            self.assertEqual(i,int(np.argmax(scores)))
        with self.assertRaises(ValueError):
            fit(examples[:3]+examples[:1],labels,data)
        with self.assertRaises(ValueError):
            lp.decode(dict(doc,vectors=''),7,'x')

    def test_insufficient_and_conflicting_evidence(self):
        stats = {name:dict(maxMana=100,startMana=25,range=4) for name in 'ab'}
        def choose(a,b,rack=True,fill=None):
            return lp.choose({'a':a,'b':b},{},set(),set(),stats,fill,.1,rack,set())
        self.assertIsNone(choose(1.,1.,False))
        self.assertIsNone(choose(1.,.1))
        self.assertIsNone(choose(3.,.1,True,0.))
        self.assertIsNone(choose(.01,.01,True,.25))
        self.assertEqual(choose(1.,.1,True,.25)[0],'a')

    def test_no_work_when_paused_or_no_opening(self):
        with patch.object(lp,'load') as model:
            lp.complete({}, {}, {}, lambda: True)
            model.assert_not_called()
        row = {}
        lp.collect(row,None,None)
        self.assertNotIn('_parts',row)

    def test_ambiguous_holders_do_not_supply_anchors(self):
        rack = dict(team=1,x=.5,y=.12,items=['a'])
        row = dict(gear=dict(aspect=2,holders=[rack,rack]))
        self.assertTrue(lp.landmarks(row,.5,.12)[-1])
        row['gear']['holders'] = [dict(rack,frame='mid')]
        self.assertTrue(lp.landmarks(row,.5,.12)[-1])
        row['gear']['holders'] = [dict(rack,unitId='known')]
        self.assertEqual(lp.landmarks(row,.5,.12)[0],{'known'})
