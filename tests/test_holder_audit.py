import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import body_vision
from tests import holder_audit as audit


class HolderAuditTests(unittest.TestCase):
    def test_unlabeled_links_abstentions_and_manual_hints_are_separate(self):
        c = audit.Counts()
        c.observe('a', 'a', [])
        c.observe('b', 'a', [])
        c.observe('a', None, [])
        c.observe(None, 'c', ['a', 'c'])
        c.observe(None, 'c', ['a', 'b'])
        c.observe(None, None, ['a'])
        self.assertEqual((c.observed, c.assigned), (6, 3))
        self.assertEqual((c.labeled, c.correct, c.wrong, c.abstained), (4, 1, 1, 2))
        self.assertEqual((c.hinted_abstentions, c.hint_hits), (2, 1))

    def test_both_classifiers_exclude_the_entire_target_match(self):
        items = [(2, 'held', np.array([10, 1])), (2, 'held', np.array([20, 3]))]
        items += [(1, unit, np.array([n, 3])) for unit in ('a', 'b') for n in (1, 2)]
        with patch.object(audit.pose_classifier, 'train', return_value=(
                ['a','b'], np.array([[0, .125], [-.125, 0]]))) as train:
            result = audit.fold_models({'ally': items, 'enemy': items}, 2)
        self.assertEqual(train.call_count, 2)
        for call in train.call_args_list:
            self.assertEqual([u for u, _ in call.args[0]], ['a', 'a', 'b', 'b'])
        self.assertEqual(set(result), {'ally', 'enemy'})
        with self.assertRaises(ValueError):
            audit.fold_models({'ally': items, 'enemy': items}, 1)

    def test_only_unique_exact_enemy_pose_can_label_a_holder(self):
        v = np.ones((18, 3), np.int8)
        pose = body_vision.Body(1, .6, .2, v)
        h = dict(team=1, x=.6, y=.2, items=['bow'])
        point = dict(team=1, x=.6, y=.2, suggestions=[{'id': u} for u in 'abcd'])
        row = dict(stage='3-2', gear=dict(holders=[h, dict(h, team=0)], points=[point], aspect=2),
                   _opponents=[pose])
        labels = {v[17].tobytes(): 'd'}
        truth = audit.truth_for(row, labels)
        self.assertEqual(truth, {id(h): 'd'})
        counters = {k: audit.Counts() for k in ('middle', 'all')}
        audit.count_row(row, truth, counters)
        self.assertEqual(counters['all'], counters['middle'])
        self.assertEqual(counters['middle'].labeled, 1)
        self.assertEqual(counters['middle'].hint_hits, 0)
        self.assertEqual(counters['middle'].hinted_abstentions, 1)
        v[17, 1] += 1
        self.assertEqual(audit.truth_for(row, labels), {})
        v[17, 1] -= 1
        row['_opponents'].append(pose)
        self.assertEqual(audit.truth_for(row, labels), {})
        row.update(stage='5-1')
        audit.count_row(row, {}, counters)
        self.assertEqual((counters['all'].fights, counters['middle'].fights), (2, 1))

    def test_valid_but_swapped_match_ids_are_rejected(self):
        v = np.ones((18, 3), np.int8)
        row = dict(_opponents=[body_vision.Body(1, .6, .2, v)])
        sources = {'ally': {}, 'enemy': {v[17].tobytes(): 3}}
        audit.verify_origins(row, 3, sources)
        with self.assertRaisesRegex(ValueError, 'different game'):
            audit.verify_origins(row, 2, sources)

    def test_reject_duplicate_or_misaligned_samples(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = 'opponent-library.json'
            vector = np.ones(3, np.int8)
            (root/name).write_text(json.dumps({'samples': [0, 1]}))
            for ids, rows in [
                    ([1], [(1, 'a', vector), (1, 'a', vector+1)]),
                    ([1, 2], [(1, 'a', vector)]),
                    ([1, 2], [(1, 'a', vector), (1, 'b', vector)]),
                    ([1, 3], [(1, 'a', vector), (1, 'b', vector+1)])]:
                (root/'origins.json').write_text(json.dumps({name: ids}))
                with patch.object(body_vision, 'load', return_value=rows), self.assertRaises(ValueError):
                    audit.samples(root, {'units': []}, [1, 2])

    def test_more_links_cannot_mask_lost_truth_or_more_errors(self):
        def result(**updates):
            row = dict(eligible=8, fights=7, observed=15, labeled=5, assigned=6, correct=4, wrong=0)
            return dict(games=4, games_with_opponent_references=3,
                        packaged=dict(all=row, middle=dict(row, **updates)))
        audit.compare(result(assigned=5), result())
        audit.compare(result(assigned=10, correct=5), result())
        for change in [dict(fights=6), dict(wrong=1), dict(correct=3), dict(labeled=4),
                       dict(eligible=7), dict(observed=16)]:
            with self.assertRaises(ValueError):
                audit.compare(result(assigned=12, **change), result())
        with self.assertRaises(ValueError):
            audit.compare(result(), dict(result(), games=5))

    def test_never_run_on_live_data_or_in_the_repository(self):
        for path in (audit.catalog.DATA_DIR, Path(__file__).parent):
            with self.assertRaisesRegex(ValueError, 'detached copy'):
                audit.audit(path, ['held-out'])
