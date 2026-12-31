"""Opening-only enemy corroboration, with and without transient appearance data."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

import enemy_lineup as el
import lineup_review as lr
import unit_evidence
from tests.test_holder_continuity import inventory, setup


def fixture():
    m, result, roster = setup()
    del result['groups']['3']
    m['groups'].pop()
    result['lineupRevision'] = 7
    for i, row in enumerate(result['groups'].values()):
        target = dict(team=1, x=.61, y=.11, badge=2)
        carry = dict(team=1, x=.4, y=.11, badge=2)
        peer = dict(team=1, x=.5, y=.25, badge=2)
        rack = dict(carry, unitId='B', unitSource='기물 외형 추정', items=inventory('sword', 'bow'))
        marks = [dict(peer, id='C', source='기물 외형 추정')]
        if i:
            marks.append(dict(target, id='A', source='기물 외형 추정'))
        row.update(teams=[[], [dict(id=k, source='교전 스킬 추정') for k in 'AB']],
                   bars=[0, 3], bodyMatches=marks)
        row['gear'].update(holders=[rack], points=[target, carry, peer])
    return m, result, roster


def run(result, roster, **kwargs):
    return el.complete(list(result['groups'].values()), roster, lambda: False, **kwargs)


def views():
    return ({'1': [(1, .61, .11, np.zeros((80, 76, 3), np.uint8))]},
            {}, {}, {'1': [(1, .61, .11, None)]})


class Enemies(unittest.TestCase):
    def test_covered_witness_cannot_confirm_another_fight_but_cast_can_fill_target(self):
        for case in ('target', 'witness', 'mark'):
            with self.subTest(case=case):
                m, result, _ = fixture()
                x, y = result['groups'].values()
                blocked = {'target': x['gear']['points'][0], 'witness': y['gear']['points'][0],
                           'mark': y['bodyMatches'][1]}[case]
                blocked['bannerOverlap'] = True
                row = lr.archived(m, result)['groups']['1']
                self.assertEqual(lr.markers(row, 1)[0].name, 'A' if case == 'target' else None)

    @patch.object(el, '_visual')
    def test_skip_visual_comparison_on_hidden_target(self, visual):
        _, result, roster = fixture()
        x = result['groups']['1']
        x['teams'][1].clear()
        x['gear']['points'][0]['bannerOverlap'] = True
        self.assertTrue(run(result, roster, observations=views()))
        visual.assert_not_called()
        self.assertIsNone(lr.markers(x, 1)[0].name)

    def test_legacy_disk_cache_uses_no_pixels_or_writes(self):
        m, result, _ = fixture()
        m.update(status='complete')
        result.update(indices=[1, 2], revision=unit_evidence.CACHE_REVISION, bodyLibrary=[0, 0, 0],
                      evidenceKey=unit_evidence.recognition_key(m))
        before = deepcopy(result)
        with tempfile.TemporaryDirectory() as root, patch.object(unit_evidence.catalog, 'DATA_DIR', Path(root)), \
                patch.object(unit_evidence, 'read_json', return_value=result), \
                patch.object(unit_evidence, 'analyze', side_effect=AssertionError), \
                patch.object(unit_evidence, 'write_json', side_effect=AssertionError):
            recorder = Mock(active=False, root=Path(root))
            recorder.shutdown.is_set.return_value = False
            recorder.match.return_value = m
            fresh = unit_evidence.cached(recorder, 'demo', result['dictionary']['roster'])
        self.assertEqual(fresh['lineupRevision'], lr.REVISION)
        self.assertEqual(fresh['groups']['1']['bodyMatches'][-1]['id'], 'A')
        self.assertEqual(result, before)

    @patch('formation_model.describe', return_value=np.zeros(1))
    @patch('formation_model.scores', return_value=[{'A': .76, 'B': .35}])
    @patch('appearance_bank.features', return_value=())
    @patch('appearance_bank.classify')
    def test_one_inconsistent_translation_blocks_the_shape_vote(self, classify, *_):
        first = ('A', .67, .15, .55, False)
        rival = ('B', .67, .15, .55, False)
        pixels = np.zeros((80, 76, 3), np.uint8)
        for last in (first, rival):
            classify.side_effect = [iter([first]), iter([first] * 3 + [last])]
            self.assertEqual(el._shape(pixels, None, None), 'A' if last == first else None)

    def test_archived_cast_is_placed_at_observed_bar_without_moving_items(self):
        m, result, _ = fixture()
        before = deepcopy(result)
        updated = lr.archived(m, result)
        self.assertEqual(result, before)
        row = updated['groups']['1']
        self.assertEqual(row['gear'], before['groups']['1']['gear'])
        self.assertEqual([p.name for p in lr.markers(row, 1)], list('ABC'))
        hit = row['bodyMatches'][-1]
        self.assertFalse(hit['equipped'])
        self.assertTrue(hit['source'].startswith('재대결 후열·'))
        self.assertIs(lr.archived(m, updated), updated)

    def test_last_empty_slot_needs_three_repeated_allies_and_complete_headcount(self):
        m, result, roster = fixture()
        for r in result['groups'].values():
            p = dict(team=1,x=.32,y=.21)
            r['gear']['points'].append(p)
            r['gear']['holders'] = []
            r['bodyMatches'].extend([dict(p,id='D'), dict(r['gear']['points'][1],id='B')])
            r['teams'][1].extend([dict(id=k,source='교전 스킬 추정') for k in 'CD'])
            r['bars'][1] += 1
        original = deepcopy(result)
        self.assertTrue(run(result, roster))
        self.assertEqual(result['groups']['1']['bodyMatches'][-1]['id'], 'A')
        for case in ('count','cast','duplicate'):
            trial = deepcopy(original)
            x, y = trial['groups'].values()
            if case=='count': x['bars'][1] += 1
            if case=='cast': y['teams'][1].pop()
            if case=='duplicate': x['bodyMatches'][-1]['id'] = 'D'
            before = deepcopy(trial)
            self.assertTrue(run(trial, roster))
            self.assertEqual(trial,before)

    def test_refuses_ambiguous_or_conflicting_evidence(self):
        for case in ('moved', 'rank', 'cast', 'peer', 'holder', 'borrowed', 'recovered', 'lane',
                     'hint', 'late', 'manual', 'provisional', 'scout', 'duplicate', 'confirmed'):
            with self.subTest(case=case):
                m, result, roster = fixture()
                x, y = result['groups'].values()
                rack = y['gear']['holders'][0]
                if case == 'moved':
                    y['gear']['points'][0]['x'] = y['bodyMatches'][1]['x'] = .56
                if case == 'rank':
                    y['gear']['points'][0]['badge'] = 1
                if case == 'cast':
                    y['teams'][1][0]['source'] = '배너 후 외형 추정'
                if case == 'peer':
                    x['bodyMatches'].clear()
                if case == 'holder':
                    x['gear']['holders'].append(dict(x['gear']['points'][0], items=inventory('vest')))
                if case == 'borrowed':
                    rack['items'][0]['fromResult'] = True
                if case == 'recovered':
                    rack['items'][0]['recovered'] = True
                if case == 'lane':
                    roster['A']['stats']['range'] = 1
                if case == 'hint':
                    x['gear']['points'][0]['suggestions'] = [dict(id='C')]
                if case == 'late':
                    x['bodyMatches'].append(dict(x['gear']['points'][0], id='D', frame='opening-alt'))
                if case == 'manual':
                    rack['manualGear'] = True
                if case == 'provisional':
                    rack['unitSource'] = '3-1 장비 착용자 교차 확인 추정'
                if case == 'scout':
                    m['groups'][1]['review']['perspectives'][0]['view'] = '상대 정찰'
                if case == 'duplicate':
                    x['teams'][1].append(dict(x['teams'][1][0]))
                if case == 'confirmed':
                    x['confirmed'] = [1]
                    x['teams'][1].pop(0)
                before = deepcopy(result)
                self.assertTrue(run(result, roster, captures={g['index']:g for g in m['groups']}))
                self.assertEqual(result, before)

    def test_pause_before_commit_loses_no_data(self):
        _, result, roster = fixture()
        before = deepcopy(result)
        # A second board has no gaps, so the final call cancels after voting.
        checks = iter([False] * 8 + [True])
        self.assertFalse(el.complete(list(result['groups'].values()), roster, lambda: next(checks)))
        self.assertEqual(result, before)

    @patch('formation_model.load', return_value=object())
    @patch('appearance_bank.load', return_value=(None, (['A', 'B'], ())))
    @patch('enemy_lineup._shape', return_value='A')
    def test_two_models_need_visible_reference_and_no_conflicting_mana(self, shape, *_):
        for case in ('match', 'blocked', 'context', 'mana', 'archive', 'missing', 'scout', 'noise'):
            with self.subTest(case=case):
                m, result, roster = fixture()
                x, y = result['groups'].values()
                x['teams'][1].clear()
                obs = views()
                if case == 'blocked':
                    y['bodyMatches'][1]['behindBanner'] = True
                if case == 'context':
                    obs[2]['1'] = {(1, .61, .11): {'C'}}
                if case == 'mana':
                    roster['A']['stats'].update(maxMana=100, startMana=30)
                    obs[3]['1'] = [(1, .61, .11, 0)]
                if case == 'archive':
                    obs = None
                if case == 'missing':
                    obs[0].clear()
                if case == 'scout':
                    m['groups'][0]['viewBreaks'] = [1]
                shape.side_effect = ValueError if case == 'noise' else None
                before = deepcopy(result)
                self.assertTrue(run(result, roster, observations=obs, captures={g['index']:g for g in m['groups']}))
                if case == 'match':
                    self.assertEqual(x['bodyMatches'][-1]['id'], 'A')
                    self.assertEqual(x['gear'], before['groups']['1']['gear'])
                else:
                    self.assertEqual(result, before)

    @patch('formation_model.load', return_value=object())
    @patch('appearance_bank.load', return_value=(None, (['A', 'B'], ())))
    @patch('local_parts.load')
    @patch('local_parts.compare')
    @patch('local_parts.encode')
    @patch('enemy_lineup._shape', return_value=None)
    def test_rematch_still_needs_a_local_body_vote(self, shape, encode, compare, bank, *_):
        bank.return_value.ids = ['A', 'B']
        for case in ('match', 'one_strip', 'tie', 'single'):
            with self.subTest(case=case):
                _, result, roster = fixture()
                x, y = result['groups'].values()
                x['teams'][1].clear()
                if case != 'one_strip':
                    for row in (x, y):
                        row['gear']['holders'].append(dict(row['gear']['points'][2], items=inventory('tear')))
                compare.return_value = [.65, .6 if case == 'tie' else .1]
                if case == 'single':
                    x['gear']['holders'][0]['items'].pop()
                run(result, roster, observations=views())
                self.assertEqual(len(x['bodyMatches']), 2 if case == 'match' else 1)
