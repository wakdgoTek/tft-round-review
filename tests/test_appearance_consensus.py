import unittest
from dataclasses import replace
from unittest.mock import patch

import numpy as np

from appearance_consensus import View, collect, propose, score
from appearance_gate import Marker


class TestRoundConsensus(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c, self.d, self.e = np.eye(5, dtype=np.float32)
        model = ([], [(np.zeros((1, 5), np.float32), None)] * 2)
        self.banks = {i: (model, model) for i in (1, 2)}
        self.query = View(Marker(1, 'q', 1, .4, .2), '3-2', (self.a, self.a))
        self.one = self.round('2-1', .8*self.a + .6*self.b)
        self.two = self.round('4-1', .8*self.a + .6*self.c)

    def round(self, stage, target, name='unit', game=1, side=1):
        return [View(Marker(game, stage, side, i/10, .2), stage, (v, v), uid)
                for i, (v, uid) in enumerate(((target, name), (self.d, 'x'), (self.e, 'y')))]

    def trial(self, *groups, query=None, old=None):
        query = query or self.query
        views = [query, *(v for group in groups for v in group)]
        baseline = {v.marker: v.direct for v in views}
        baseline[query.marker] = old
        return baseline, propose(views, baseline, self.banks)

    def reason(self, *groups, **kwargs):
        return self.trial(*groups, **kwargs)[1]['reasons'][self.query.marker]

    def test_holds_out_query_and_other_games_and_sides(self):
        for other in (self.round('3-2', self.b), self.round('4-1', self.a, game=2),
                      self.round('4-1', self.a, side=0), self.two[:2]):
            self.assertEqual(self.reason(self.one, other), 'insufficient_rounds')
        self.assertEqual(self.reason(self.one, self.two), 'proposed')
        self.assertEqual(self.trial(self.one, self.two, old='already')[1]['reasons'], {})
        self.assertEqual(self.reason(self.one, self.two, query=replace(self.query, allowed=frozenset())),
                         'board_conflict')

    def test_near_matches_and_repeated_stages_do_not_contribute_twice(self):
        clone = self.round('4-1', .81*self.a + .59*self.b)
        self.assertEqual(self.reason(self.one, clone), 'near_duplicate')
        self.assertEqual(self.reason(self.one, self.round('4-1', self.a)), 'near_duplicate')
        same = [replace(v, stage='2-1') for v in self.two]
        self.assertEqual(self.reason(self.one, same), 'insufficient_rounds')
        self.assertEqual(self.reason(self.one, self.two, [self.two[0]]), 'insufficient_rounds')

    def test_no_majority_override_and_independent_thresholds(self):
        self.assertEqual(self.reason(self.one, self.two, self.round('4-2', .7*self.a+.7*self.c, 'z')),
                         'conflict')
        disagreement = replace(self.two[0], features=(self.two[0].features[0], self.d))
        self.assertEqual(self.reason(self.one, [disagreement, *self.two[1:]]), 'one_vote')
        close = .77*self.a + .64*self.b
        runner_up = replace(self.two[1], features=(close, close))
        self.assertEqual(self.reason(self.one, [self.two[0], runner_up, self.two[2]]), 'one_vote')

    def test_two_destinations_abstain_and_unknowns_never_become_references(self):
        extra = replace(self.query, marker=replace(self.query.marker, x=.6))
        _, trial = self.trial(self.one, self.two, [extra])
        self.assertEqual(trial['changes'], {})
        self.assertEqual(set(trial['reasons'].values()), {'ambiguous_slot'})
        self.assertNotIn(extra.marker, trial['compared'])

    def test_scoring_keeps_truth_separate_and_reports_contamination(self):
        baseline, trial = self.trial(self.one, self.two)
        p = self.query.marker
        labels = {k: (uid or 'unit', True, False) for k, uid in baseline.items()}
        self.assertEqual(trial['stages'][p], ('2-1', '4-1'))
        clean = score(labels, baseline, trial, games=[1])
        self.assertTrue(clean['eligible'])
        self.assertEqual(clean['support']['middle_enemy', 'two_verified'], 1)
        labels[self.one[0].marker] = ('other', True, False)
        result = score(labels, baseline, trial, games=[1])
        self.assertTrue(result['improved'])
        self.assertFalse(result['eligible'])
        self.assertEqual(result['support']['all', 'two_verified'], 0)
        self.assertEqual(result['support']['all', 'two_named'], 1)
        for group in result['references'].values():
            self.assertEqual(group['wrong'], 1)
        del labels[self.one[0].marker]
        self.assertFalse(score(labels, baseline, trial, games=[1])['eligible'])
        labels[p] = ('other', True, False)
        self.assertFalse(score(labels, baseline, trial, games=[1])['passes'])
        del labels[p]
        self.assertEqual(score(labels, baseline, trial, games=[1])['unverified'], 1)
        with self.assertRaises(ValueError):
            score(labels, {**baseline, p: 'already'}, trial, games=[1])

    def test_oracle_compares_availability_even_when_no_name_is_recovered(self):
        baseline, trial = self.trial(self.round('2-2', self.b), self.round('3-3', self.c))
        labels = {k: (uid or 'unit', True, True) for k, uid in baseline.items()}
        result = score(labels, baseline, trial, games=[1])
        self.assertEqual(result['gaps']['all', 'no_vote'], 1)
        self.assertEqual(result['support']['middle_enemy_wearer', 'two_verified'], 1)
        self.assertFalse(result['eligible'])
        self.assertFalse(result['improved'])

    def test_only_direct_unobstructed_opening_markers_supply_names(self):
        point = dict(team=1, x=.4, y=.2)
        source = dict(point, id='unit', source='스킬·시작 마나 추정')
        row = dict(stage='3-2', gear=dict(points=[point], holders=[], aspect=2),
                   positionMatches=[source])
        def read():
            return list(collect(1, {'q': row}, {'q': [(1, .4, .2, None)]}, {'unit': {}}, {}))
        with patch('appearance_bank.features', return_value=(self.a, self.a)):
            self.assertEqual(read()[0].direct, 'unit')
            source['source'] = '기물 외형 추정'
            self.assertEqual(read(), [])
            source['frame'] = 1
            self.assertEqual(read(), [])
            row['positionMatches'] = []
            self.assertIsNone(read()[0].direct)
            row['gear']['holders'] = [dict(point, items=[dict(id='DA_ThiefsGloves')])]
            self.assertEqual(read(), [])
