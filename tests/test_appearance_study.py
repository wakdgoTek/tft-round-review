"""Opening-only research inputs. No screenshots, files or network."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

import numpy as np

import appearance_study
import beta_stats
import recognition_stats


class StudyEvidence(unittest.TestCase):
    def setUp(self):
        slots = ['opening', 'both-bars', 'opening-alt', 'opening-late']
        views = [dict(number=n, view='내 실제 교전') for n in range(1, 5)]
        self.group = dict(index=2, stage='3-2', frames=slots, reviewFrames=slots,
                          frameTimes=dict(zip(slots, (1, 2, 3, 4))),
                          review=dict(perspectives=views, factors=[dict(captureNumber=1)]))
        self.match = dict(ended=True, inMemory=True, groups=[self.group])
        self.point = dict(team=1, x=.45, y=.16)
        self.holder = dict(self.point, unitSource='결과 장비 대조', unitId='B',
                           items=[dict(id=k, similarity=.9) for k in ('a','b')])
        self.gear = dict(capture=3, aspect=2, holders=[self.holder], points=[self.point])
        pose = SimpleNamespace(side=1, x=.45, y=.16, features=np.full((35,1287),14,np.int8))
        self.row = dict(index=2, stage='3-2', bars=[0,1], recoveredFrom=1,
                        gear=self.gear, _opponents=[pose])
        self.results = {'2':self.row}

    def study(self):
        return appearance_study.select(self.match, self.results, dict(units=[dict(id='B')]), lambda:False)

    def test_an_alternate_needs_an_unbroken_link_for_both_diagnostics_and_research(self):
        def evidence():
            mid = beta_stats.metrics(self.match, self.results)[1][1]
            counts = recognition_stats.counts(self.match, self.results)
            return len(self.study()), mid[0], counts[1][0] if counts else 0
        self.assertEqual(evidence(), (1,1,1))
        # The final two own views remain valid in isolation. They cannot
        # vouch for the original opening if scouting broke the connection.
        self.group['review']['perspectives'][1]['view'] = '정찰'
        self.assertEqual(evidence(), (0,0,0))
        self.group['review']['perspectives'][1]['view'] = '내 실제 교전'
        self.row['recoveredFrom'] = 2
        self.assertEqual(evidence(), (0,0,0))
        self.row.pop('recoveredFrom')
        self.assertEqual(evidence(), (1,1,1))

    def test_research_requires_a_unique_clear_anchor_and_no_contradictory_name(self):
        for change in (dict(bannerOverlap=True), dict(capture=1), dict(opening=False)):
            with self.subTest(change=change):
                self.gear['points'] = [dict(self.point, **change)]
                self.assertEqual(self.study(), [])
        self.gear['points'] = [self.point,dict(self.point,x=.451)]
        self.assertEqual(self.study(), [])
        self.gear['points'] = [self.point]
        self.row['bodyMatches'] = [dict(self.point,id='C')]
        self.assertEqual(self.study(), [])
        self.row['bodyMatches'][0]['frame'] = 'last'
        self.assertEqual(len(self.study()), 1)

    def test_provisional_or_manual_gear_does_not_teach_a_name(self):
        original = deepcopy(self.holder)
        for flags in (dict(recovered=True), dict(fromResult=True), dict(frame='last'),
                      dict(capture=1), dict(similarity=1.1), dict(id='DA_ThiefsGlovesRadiant')):
            with self.subTest(flags=flags):
                self.holder['items'] = deepcopy(original['items'])
                self.holder['items'].append(dict({'id':'c','similarity':.9}, **flags))
                self.assertEqual(self.study(), [])
        self.holder['items'] = original['items']
        self.holder['manualGear'] = True
        self.assertEqual(self.study(), [])
        del self.holder['manualGear']
        self.assertEqual([s[:3] for s in self.study()], [[1,'B',1]])
