import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import body_vision
import catalog
import enemy_vision
import opponent_ai as ai
import train_opponent_ai as trainer


class OpponentTests(unittest.TestCase):
    def setUp(self):
        self.roster = {k: dict(id=k, stats={}) for k in 'AB'}
        self.data = dict(set=19, dataVersion='x', units=list(self.roster.values()))
        self.point = dict(team=1, x=.4, y=.24)
        self.rack = dict(self.point, items=[dict(id='armor')])
        self.pose = body_vision.Body(1, .4, .24, None, 160)
        self.row = dict(gear=dict(points=[self.point], holders=[self.rack], aspect=2),
                        bars=[2, 2], teams=[[], []], _trackable=True, _opponents=[self.pose])

    def run_vote(self, score=.7, gap=.2, agree=True, casts=None):
        with patch.object(ai, 'predict', return_value=('A', score, gap, agree)):
            ai.enrich(self.row, casts or {}, self.roster, None, lambda: False)

    def test_actual_fit_and_quantized_inference(self):
        rng = np.random.default_rng(7)
        base = rng.integers(-40, 41, (2, 1, enemy_vision.DIM), dtype=np.int8)
        x = base[[0, 0, 1, 1]] + rng.integers(-5, 6, (4, 35, enemy_vision.DIM), dtype=np.int8)
        doc = trainer.fit(x, list('AABB'), self.data)
        model = ai.decode(doc, 19, 'x')
        self.assertEqual(ai.predict(x[0], model)[0], 'A')
        self.assertEqual(ai.predict(x[3], model)[0], 'B')
        self.assertIsNone(ai.decode(doc, 20, 'x'))
        self.assertIsNone(ai.decode(doc, 19, 'y'))
        x[0] = x[1]
        with self.assertRaises(ValueError):
            trainer.fit(x, list('AABB'), self.data)

    def test_bundled_weights_and_memory_bound(self):
        data = catalog.read_snapshot(catalog.BUNDLED)
        labels, _, a, b = ai.load(data['set'], data['dataVersion'])
        self.assertTrue(set(labels) <= {u['id'] for u in data['units']})
        self.assertLessEqual(a.nbytes+b.nbytes, ai.WIDTH*ai.LIMIT*4)

    def test_missing_corrupt_and_active(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ai, 'MODEL', Path(tmp)/'model'):
            for i, raw in enumerate((None, b'no', b'{}', json.dumps(dict(
                    schema=1, season=19, version='3', labels=list('AABB'), filters='AA==')).encode())):
                if raw:
                    ai.MODEL.write_bytes(raw)
                self.assertIsNone(ai.load(19, str(i)))
        with patch.object(ai, 'load') as loader:
            ai.complete({}, {}, {}, self.data, lambda: True)
            loader.assert_not_called()

    def test_unique_estimate_preserves_equipment_and_own_team(self):
        self.run_vote()
        self.assertEqual(self.row['teams'], [[], [dict(id='A', source=ai.SOURCE)]])
        self.assertEqual(self.rack['unitId'], 'A')
        self.assertEqual(self.rack['items'], [dict(id='armor')])
        self.run_vote()
        self.assertEqual(len(self.row['bodyMatches']), 1)

    def test_uncertain_or_unstable_keeps_unknown(self):
        self.run_vote(agree=False)
        self.run_vote(gap=.01)
        self.run_vote(score=.37)
        self.row['_trackable'] = False
        self.run_vote()
        self.assertNotIn('bodyMatches', self.row)
        self.row['_trackable'] = True
        self.row['_partial'] = self.row.pop('_opponents')
        self.run_vote(score=.4)
        self.assertNotIn('unitId', self.rack)
        self.run_vote(score=.4, casts={'A':1})
        self.assertEqual(self.rack['unitId'], 'A')

    def test_collisions_and_confirmed_roster(self):
        self.row['confirmed'] = [1]
        self.run_vote()
        self.row['confirmed'] = []
        self.row['_opponents'].append(self.pose)
        self.run_vote()
        self.row['_opponents'].pop()
        self.row['gear']['holders'].append(self.rack.copy())
        self.run_vote()
        self.row['gear']['holders'].pop()
        self.rack['unitId'] = 'B'
        self.run_vote()
        self.assertEqual(self.rack['unitId'], 'B')
        self.assertNotIn('bodyMatches', self.row)

    def test_legacy_report_uses_real_bar_but_rejects_empty_floor(self):
        self.row['gear']['points'] = []
        self.pose.detail = 70
        self.run_vote()
        self.assertNotIn('unitId', self.rack)
        self.pose.detail = 160
        self.run_vote()
        self.assertEqual(self.rack['unitId'], 'A')
        self.assertEqual(self.row['gear']['points'], [])
