import unittest
from collections import Counter

import numpy as np

import enemy_vision as ev
import opening_mana as mana


def champion(distance, initial, maximum):
    return dict(stats=dict(range=distance, startMana=initial, maxMana=maximum))


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.roster = {'tank': champion(1, 75, 135), 'other': champion(1, 30, 90),
                       'carry': champion(4, 0, 30), 'DA_Bard19': champion(4, 20, 80)}
        self.rack = dict(team=1, x=.5, y=.25, items=[dict(id='item', similarity=.93)])
        self.row = dict(gear=dict(holders=[self.rack], aspect=2), bars=[6, 6],
                        teams=[[], [dict(id='tank', source='교전 스킬 추정')]])
        self.samples = [(.5, .25, .54), (.6, .25, 0.), (.4, .24, .36)]
        self.casts = Counter(tank=1)

    def enrich(self):
        ev.enrich(self.row, self.casts, self.samples, self.roster, None)

    def test_no_reference_gallery_needed_for_distinctive_mana(self):
        self.enrich()
        self.assertEqual(self.rack['unitId'], 'tank')
        self.assertEqual(self.rack['openingMana'], 54)
        self.assertEqual(len(self.row['teams'][1]), 1)

    def test_unplaced_caster_can_be_located_without_inventing_an_item(self):
        self.row['gear']['holders'] = []
        self.enrich()
        self.assertEqual(self.row['positionMatches'][0]['id'], 'tank')
        self.assertFalse(self.row['gear']['holders'])

    def test_ambiguity_does_not_reassign(self):
        for case in ('same mana', 'duplicate', 'other caster', 'wrong lane', 'unreadable',
                     'other holder', 'marked', 'emblem', 'own', 'uncertain', 'no cast'):
            with self.subTest(case=case):
                self.setUp()
                if case == 'same mana':
                    self.samples.append((.55, .21, .55))
                elif case == 'duplicate':
                    self.casts['tank'] += 1
                elif case == 'other caster':
                    self.casts['other'] = 1
                    self.roster['other'] = champion(1, 50, 90)
                elif case == 'wrong lane':
                    self.roster['tank'] = champion(4, 75, 135)
                elif case == 'unreadable':
                    self.samples[1:] = [(.6, .25, None), (.4, .21, None)]
                elif case == 'other holder':
                    self.row['gear']['holders'].append(dict(self.rack, x=.6, unitId='tank'))
                elif case == 'marked':
                    self.row['bodyMatches'] = [dict(team=1, id='other', x=.5, y=.25)]
                elif case == 'emblem':
                    self.rack['items'][0]['id'] = 'DA_Example_Emblem'
                elif case == 'own':
                    self.rack['team'] = 0
                elif case == 'uncertain':
                    self.rack['items'][0]['similarity'] = .71
                else:
                    self.casts.clear()
                self.enrich()
                self.assertNotIn('unitId', self.rack)

    def test_existing_assignment_stays_intact(self):
        self.rack.update(unitId='other', unitSource='other source')
        self.enrich()
        self.assertEqual(self.rack['unitId'], 'other')
        self.assertEqual(self.rack['unitSource'], 'other source')

    def test_a_single_dark_bar_is_insufficient(self):
        self.rack['y'] = .09
        self.row['teams'][1].append(dict(id='carry', source='교전 스킬 추정'))
        self.samples = [(.5, .09, 0)] + self.samples
        self.casts.update(carry=1, other=1)
        self.enrich()
        self.assertNotIn('unitId', self.rack)
        self.rack['items'].append(dict(id='next', similarity=.88))
        self.samples.append((.6, .08, 0))
        self.enrich()
        self.assertNotIn('unitId', self.rack)
        self.samples.pop()
        self.enrich()
        self.assertEqual(self.rack['unitId'], 'carry')

    def test_exclusive_equipment_needs_extra_support_if_faint(self):
        self.rack.update(y=.09, items=[dict(id='DA_Bard19_UniqueItem', similarity=.74)])
        self.samples = [(.5, .09, .10)]
        self.enrich()
        self.assertNotIn('unitId', self.rack)
        self.rack['items'].extend([dict(id='a', similarity=.91), dict(id='b', similarity=.89)])
        self.enrich()
        self.assertEqual(self.rack['unitId'], 'DA_Bard19')
        self.assertEqual(self.row['teams'][1][-1]['source'], '전용 장비 대조')

    def test_no_extra_member_on_confirmed_or_full_team(self):
        self.rack['items'][0]['id'] = 'DA_Bard19_UniqueItem'
        self.row['confirmed'] = [1]
        self.enrich()
        self.assertNotIn('unitId', self.rack)
        self.row['confirmed'] = []
        self.row['bars'][1] = 1
        self.enrich()
        self.assertNotIn('unitId', self.rack)

    def test_no_self_match_or_conflict_with_duplicate_photo(self):
        rng = np.random.default_rng(20)
        vec = rng.normal(size=(11, ev.DIM)).astype(np.float32)
        pose = ev.body.Body(1, .5, .2, vec[:1])
        bank = [(1, str(i), v) for i, v in enumerate(vec)]
        self.assertIsNone(ev.paired_gallery(bank[:2]))
        self.assertIsNone(ev.consistent_shape(pose, ev.paired_gallery(bank)))
        similar = vec[0] + .1 * vec[3]
        bank.append((1, 'another', similar))
        self.assertIsNone(ev.consistent_shape(pose, ev.paired_gallery(bank)))
        bank[-1] = (1, '0', similar)
        self.assertEqual(ev.consistent_shape(pose, ev.paired_gallery(bank))[0], '0')
        self.assertFalse(ev.shape_fits(self.roster['tank']['stats'], .11, .55))
        self.assertFalse(ev.shape_fits(self.roster['tank']['stats'], .24, None))
        self.assertTrue(ev.shape_fits(self.roster['tank']['stats'], .24, .54))

    def test_lane_boundaries_ignore_uncertain_rows(self):
        for y in (.03, .175, .36):
            self.assertIsNone(mana.lane(y))
