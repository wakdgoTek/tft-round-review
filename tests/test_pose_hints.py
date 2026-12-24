import copy
import unittest

import pose_classifier


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.units = {
            'tank': {'stats': dict(range=1, maxMana=100, startMana=40)},
            'other': {'stats': dict(range=4, maxMana=100, startMana=40)},
        }
        self.point = dict(team=1, x=.5, y=.24)
        self.row = dict(
            _readings=[(.5, .24, .40)],
            gear=dict(aspect=2, points=[self.point], holders=[dict(self.point, items=[dict(id='a')])]),
            teams=[[], [{'id':'tank'}, {'id':'other'}]])

    def test_candidate_never_becomes_a_holder_or_team_entry(self):
        original = copy.deepcopy(self.row)
        pose_classifier.suggest(self.row, self.units, {})
        self.assertEqual(self.point.pop('suggestions'), [dict(id='tank', basis='명단·마나')])
        self.assertEqual(self.row, original)

    def test_do_not_mix_unknown_mana_lanes_or_existing_assignments(self):
        for change in [
            dict(_readings=[(.5, .24, None)]), dict(_readings=[(.5,.24,.2)]),
            dict(positionMatches=[dict(self.point, id='other')]),
            dict(bodyMatches=[dict(self.point, x=.6, id='tank')]),
        ]:
            row = copy.deepcopy(dict(self.row, **change))
            pose_classifier.suggest(row, self.units, {})
            self.assertNotIn('suggestions', row['gear']['points'][0])
        self.row['gear']['holders'][0]['unitId'] = 'other'
        pose_classifier.suggest(self.row, self.units, {})
        self.assertNotIn('suggestions', self.point)
