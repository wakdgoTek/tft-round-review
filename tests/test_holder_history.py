"""Anonymous, generated data only. No screenshots or player records."""
import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np
from PIL import Image

import gear_evidence as gear
import unit_evidence as units


def rack(*items, team=0, uid=None, x=.45):
    h = dict(team=team, x=x, y=.4, back=True, items=[dict(id=i, similarity=.96) for i in items])
    h['_patch'] = np.random.default_rng(44).integers(0, 256, (24, 26, 3), dtype=np.uint8)
    if uid:
        h.update(unitId=uid, unitSource='결과 장비 대조')
    return h


def fight(stage, *holders):
    return dict(stage=stage, index=int(stage[-1]), teams=[[dict(id='A')], []],
                gear=dict(holders=list(holders), capture=1, aspect=1.8), bars=[3, 3])


class HolderHistory(unittest.TestCase):
    def test_ally_wearer_needs_independent_origin_and_target_for_both_links(self):
        for items in (('bow',),('bow','sword')):
            for label in (None,'3-1','3-2','3-3'):
                with self.subTest(items=items,label=label):
                    start=fight('3-1',rack(*items,uid='A'))
                    end=fight('3-2',rack(*items))
                    start.update(index=1,_casts=set())
                    end.update(index=3,_casts=set())
                    timeline=[start,dict(index=2,stage=label,reviewFailed=True),end]
                    units.reconcile({1:start,3:end},[],{},timeline=timeline)
                    self.assertEqual(start['gear']['holders'][0]['unitId'],'A')
                    self.assertEqual(end['gear']['holders'][0].get('unitId'),'A' if label is None else None)
                    self.assertNotIn('_patch',repr(timeline))

    def test_ally_appearance_cannot_bridge_a_disputed_middle_round(self):
        for stage in ('3-2',None):
            rows=[fight(s,rack('bow',uid='A' if s=='3-1' else None)) for s in ('3-1','3-2','3-3')]
            for i,row in zip((1,2,4),rows):
                row.update(index=i,_casts=set())
            timeline=rows[:2]+[dict(index=3,stage=stage,reviewFailed=True),rows[2]]
            units.reconcile(dict(enumerate(rows)),[],{},timeline=timeline)
            self.assertEqual(rows[-1]['gear']['holders'][0].get('unitId'),'A' if stage is None else None)
            self.assertNotIn('_patch',repr(rows))

    def test_repeated_tile_and_unique_item_need_visual_support_and_a_real_anchor(self):
        start = rack('sword')
        end = rack('sword', 'armor', uid='A')
        rows = [fight('3-3', start), fight('3-5', rack('sword')), fight('3-6', end)]
        units.carry_links(dict(enumerate(rows)))
        self.assertEqual(start['unitId'], 'A')
        self.assertEqual(start['witness']['stage'], '3-6')
        self.assertEqual(len(start['items']), 1)
        self.assertNotIn('_patch', repr(rows))

    def test_movement_gap_new_holder_badge_drop_and_flat_portrait_break_the_trail(self):
        for case in ('lost', 'moved', 'absent', 'duplicate', 'badge', 'swapped', 'rolled', 'copied', 'flat'):
            with self.subTest(case=case):
                first, middle, anchor = rack('a','b'), rack('a','b'), rack('a','b', uid='A')
                rows = [fight('3-1', first), fight('3-2', middle), fight('3-3', anchor)]
                if case == 'lost':
                    rows.pop(1)
                elif case == 'moved':
                    middle['x'] += .055
                elif case == 'absent':
                    rows[1]['teams'][0] = []
                elif case == 'duplicate':
                    rows[1]['gear']['holders'].append(rack('a','b', x=.75))
                elif case == 'badge':
                    first['badge'], anchor['badge'] = 3, 2
                elif case == 'swapped':
                    first['items'].append(dict(id='other',similarity=.69))
                    anchor['items'].append(dict(id='changed',similarity=.97))
                elif case == 'rolled':
                    middle['items'].append(dict(id='DA_ThiefsGloves',similarity=.65))
                elif case == 'copied':
                    anchor['unitSource'] = '직전 교전 장비·위치'
                elif case == 'flat':
                    anchor['_patch'][:] = (255,0,0)
                units.carry_links(dict(enumerate(rows)))
                self.assertNotIn('unitId', first)

    def test_user_side_does_not_identify_a_glove_roll_or_conflicting_third_slot(self):
        for glove in gear.GLOVES:
            h = rack('a','b',glove)
            h['items'][-1]['similarity'] = .68
            self.assertEqual(units.evidence(h), [])
            row = fight('3-2', h)
            units.bind_equipment(row, 0, {}, [dict(id='A',items=['a','b'])], [rack('a','b',uid='A')])
            self.assertNotIn('unitId', h)
        h = rack('a','b','c')
        h['items'][-1]['similarity'] = .65
        units.bind_equipment(fight('3-2',h), 0, {}, [dict(id='A',items=['a','b','x'])], [rack('a','b','x',uid='A')])
        self.assertNotIn('unitId', h)

    def test_glove_guess_needs_cast_or_matching_fight_and_appearance(self):
        for repeat in (False, True):
            a = rack('a','b','DA_ThiefsGloves',team=1,uid='X')
            b = rack('x','y','DA_ThiefsGloves',team=1,uid='X')
            rows = [fight('4-1', a), fight('5-3', b)]
            for row in rows:
                row['gear']['holders'][0]['unitSource'] = '도적의 장갑·상대 덱 추정'
                row['teams'][1].append(dict(id='X',source='도적의 장갑·상대 덱 추정'))
                if repeat:
                    row['_casts'] = {('1','C'),('2','B')}
            units.corroborate_gloves(rows, [1,1])
            self.assertEqual(bool(a.get('unitId')), repeat)
            self.assertEqual(bool(a.get('witness')), repeat)
            self.assertEqual(bool(rows[0]['teams'][1]), repeat)

    def test_long_path_needs_recurring_pair_and_rejects_gaps(self):
        for case in ('clean', 'hidden', 'gap', 'swap', 'one', 'duplicate'):
            with self.subTest(case=case):
                stages = ['3-1','3-2','3-3','3-5','3-6','4-1','4-2']
                trail = [rack('a', 'b') for _ in stages]
                trail[-1].update(unitId='A', unitSource='결과 장비 대조')
                rows = [fight(stage, holder) for stage, holder in zip(stages, trail)]
                if case == 'gap':
                    rows.pop(3)
                elif case == 'swap':
                    trail[3]['items'] = rack('a', 'x')['items']
                elif case == 'hidden':
                    trail[3]['items'].pop()
                elif case == 'one':
                    for h in trail:
                        h['items'].pop()
                elif case == 'duplicate':
                    rows[4]['gear']['holders'].append(rack('a', 'b', x=.75))
                units.carry_links(dict(enumerate(rows)))
                self.assertEqual(bool(trail[0].get('unitId')), case in ('clean', 'hidden'))

    def test_repeat_spell_requires_original_enemy_actor_and_permanent_equipment(self):
        for case in ('clean', 'ally', 'actor', 'glove', 'target', 'indirect', 'full',
                     'same_stage', 'unknown_stage', 'two_actors_here', 'two_actors_there'):
            with self.subTest(case=case):
                a, b = [fight(stage, rack('sword', team=1)) for stage in ('2-6', '3-6')]
                a['index'], b['index'] = 4, 9
                a['_casts'] = b['_casts'] = {('1', 'X')}
                a['teams'][1].append(dict(id='X', source='교전 스킬 추정'))
                if case == 'actor':
                    b['_casts'] = {('2', 'X')}
                elif case == 'ally':
                    b['teams'][0].append(dict(id='X'))
                elif case == 'glove':
                    for row in (a,b):
                        row['gear']['holders'][0]['items'] += rack('DA_ThiefsGloves')['items']
                elif case == 'indirect':
                    a['teams'][1][0]['source'] = '재대결 장비·배치 추정'
                elif case == 'full':
                    b['bars'][1] = 0
                elif case == 'same_stage':
                    b['stage'] = a['stage']
                elif case == 'unknown_stage':
                    a.pop('stage')
                elif case == 'two_actors_here':
                    b['_casts'] = {('1', 'X'), ('2', 'X')}
                elif case == 'two_actors_there':
                    a['_casts'] = {('1', 'X'), ('2', 'X')}
                units.restore_casts([a,b], [0,1] if case == 'target' else [None,None], [[dict(id='X')]]*2)
                self.assertEqual(bool(b['teams'][1]), case == 'clean')

    def test_final_board_preserves_only_direct_unique_rematch_cast_as_a_name(self):
        for case in ('direct', 'result_only', 'unresolved', 'indirect', 'duplicate_actor', 'different_actor', 'sold'):
            with self.subTest(case=case):
                early = fight('3-2', rack('bow', team=1))
                last = fight('5-6', rack('a1', 'a2'), rack('bow', 'y1', 'y2', team=1),
                             rack('z1', 'z2', team=1, x=.75))
                early['_casts'] = {('1', 'X')}
                last['_casts'] = {('2', 'Y'), ('3', 'Z')}
                last['teams'][0].append(dict(id='B'))
                last['teams'][1] = [dict(id=uid, source='교전 스킬 추정') for uid in ('Y', 'Z')]
                if case != 'result_only':
                    last['_casts'].add(('4' if case == 'different_actor' else '1', 'X'))
                if case not in ('result_only', 'unresolved'):
                    source = '재대결 장비·배치 추정' if case == 'indirect' else '교전 스킬 추정'
                    last['teams'][1].append(dict(id='X', source=source))
                if case == 'duplicate_actor':
                    last['_casts'].add(('4', 'X'))
                final_id = 'W' if case == 'sold' else 'X'
                boards = [[dict(id='A', items=['a1', 'a2']), dict(id='B', items=[])],
                          [dict(id='Y', items=['bow', 'y1', 'y2']), dict(id='Z', items=['z1', 'z2']),
                           dict(id=final_id, items=[], stars=2)]]
                units.reconcile({0: early, 1: last}, boards, {}, eligible_last=True)
                self.assertIn(1, last['confirmed'])
                self.assertEqual(last['teams'][1][-1], dict(id=final_id, stars=2, source='최종 결과 대조'))
                for row in (early, last):
                    self.assertFalse(any(h.get('unitId') == 'X' for h in row['gear']['holders']))
                    self.assertFalse(row.get('positionMatches'))
                self.assertNotIn('unitId', early['gear']['holders'][0])
                expected = [dict(id='X', source='재대결 스킬·장비 추정')] if case == 'direct' else []
                self.assertEqual(early['teams'][1], expected)

    def test_no_end_board_requires_three_consistent_openings_and_a_unique_caster(self):
        roster = {'X': dict(stats=dict(range=4, startMana=0, maxMana=50))}
        for case in ('clean', 'moved', 'actor', 'mana', 'mixed', 'glove', 'rank'):
            with self.subTest(case=case):
                rows = []
                for i in range(3):
                    h = rack('bow', team=1)
                    h['y'] = .1
                    r = fight(f'{i+2}-3', h)
                    r.update(index=2*i+1, _size=(1000,800), _opening=[(450,80,0)], _casts={('1','X')})
                    r['teams'][1] = [dict(id='X', source='교전 스킬 추정')]
                    rows.append(r)
                if case == 'moved':
                    h['x'] = .52
                    r['_opening'] = [(520,80,0)]
                elif case == 'actor':
                    r['_casts'] = {('2','X')}
                elif case == 'mana':
                    r['_opening'] = [(450,80,.5)]
                elif case == 'mixed':
                    for row in rows:
                        row['_opening'].append((500,80,0))
                elif case == 'glove':
                    h['items'] += rack('DA_ThiefsGloves')['items']
                elif case == 'rank':
                    rows[0]['gear']['holders'][0]['badge'] = 3
                    h['badge'] = 2
                units.trace_backline(rows, [None]*3, roster)
                self.assertEqual(bool(h.get('unitId')), case == 'clean')

    def test_backline_needs_distinct_ordered_fights_and_unambiguous_gauges(self):
        roster = {'X': dict(stats=dict(range=4, startMana=0, maxMana=50))}
        for case, stages, expected in [
                ('skips', '3-2 3-3 3-5', [1,3,5]),
                ('same', '3-2 3-2 3-2', []),
                ('repeat', '3-2 3-2 3-5', []),
                ('reverse', '3-2 3-1 2-6', []),
                ('same index', '2-6 3-3 4-3', []),
                ('non combat', '3-2 3-4 3-6', []),
                ('unrelated repeat', '2-3 3-3 3-3 4-3 5-3', [1,7,9]),
                ('same mana', '2-3 3-3 4-3 5-3', [1,5,7]),
                ('unreadable', '2-3 3-3 4-3 5-3', [1,5,7]),
                ('different mana', '2-3 3-3 4-3 5-3', [1,3,5,7])]:
            with self.subTest(case=case):
                rows = []
                for i, stage in enumerate(stages.split()):
                    h = rack('bow', team=1)
                    h['y'] = .1
                    r = fight(stage, h)
                    r.update(index=1 if case == 'same index' else 2*i+1,
                             _size=(1000,800), _opening=[(450,80,0)], _casts={('1','X')})
                    r['teams'][1] = [dict(id='X', source='교전 스킬 추정')]
                    rows.append(r)
                other = {'same mana':0, 'unreadable':None, 'different mana':.4}
                if case in other:
                    rows[1]['_opening'].append((550,80,other[case]))
                units.trace_backline(rows, [None]*len(rows), roster)
                linked = [(r['index'], h['witness']['index']) for r in rows
                          for h in r['gear']['holders'] if h.get('unitId')]
                self.assertEqual([i for i, _ in linked], expected)
                self.assertTrue(all(i != j and j in expected for i, j in linked))

    def test_conflicting_rounds_cannot_supply_cross_fight_names_or_witnesses(self):
        for stages, supported in [('3-2 3-3 3-5', True), ('3-2 3-2 3-5', False), ('3-3 3-2 3-5', False)]:
            with self.subTest(stages=stages):
                rows = {}
                for i, stage in enumerate(stages.split()):
                    row = fight(stage, rack('bow', team=1))
                    row.update(index=2*i+1, _casts={('1','X')}, _trackable=True)
                    if i == 0:
                        row['teams'][1] = [dict(id='X', source='교전 스킬 추정')]
                    rows[i] = row
                tracks, linked = {}, {}
                units.reconcile(rows, [], {}, tracks=tracks, linked=linked)
                self.assertEqual(bool(tracks), supported)
                self.assertEqual(bool(linked), supported)
                self.assertEqual(bool(rows[2]['teams'][1]), supported)
                self.assertEqual(rows[0]['teams'][1], [dict(id='X', source='교전 스킬 추정')])

    def test_unreadable_duplicate_still_blocks_a_rematch_but_an_unknown_gap_does_not(self):
        for stage, supported in [(None, True), ('3-2', False), ('3-1', False), ('3-3', True)]:
            with self.subTest(stage=stage):
                first, last = [fight(s, rack('bow', team=1)) for s in ('3-2', '3-5')]
                for index, r in [(1, first), (3, last)]:
                    r.update(index=index, _casts={('1','X')}, _trackable=True)
                first['teams'][1] = [dict(id='X', source='교전 스킬 추정')]
                timeline = [first, dict(stage=stage, index=2), last]
                tracks, linked = {}, {}
                units.reconcile({1:first, 3:last}, [], {}, timeline=timeline, tracks=tracks, linked=linked)
                self.assertEqual(bool(tracks), supported)
                self.assertEqual(bool(linked), supported)
                self.assertEqual(bool(last['teams'][1]), supported)

    def test_isolated_future_label_does_not_hide_other_independent_fights(self):
        # The early, unsupported jump is followed by a gap and two coherent
        # readings. Never choose between the two reports of 4-1 itself.
        stages = ['2-6','4-1',None,'3-1','3-2','3-3','3-5','3-6','3-7','4-1','4-2']
        timeline = []
        for i, stage in enumerate(stages,1):
            review = dict(analysisProvider='cloud', state=dict(stage=stage), verdict='승리',
                          factors=[dict(captureNumber=1)],
                          perspectives=[dict(number=1, view='내 실제 교전')])
            timeline.append(dict(index=i, stage=stage, frames=['opening'], reviewFrames=['opening'],
                                 review=review if stage else None))
        leap = timeline[1]
        leap.update(frames=['first','last'],reviewFrames=['first','last'])
        leap['review'].update(verdict='판단 보류',factors=[],
                              perspectives=[dict(number=i,view='판별 불가') for i in (1,2)])
        for case in ('clean','local','positive','one_view','scout','stage_seen','gear','slot','gap',
                     'duplicate_index','reverse_index','second_jump','missing_return','nonconsecutive',
                     'no_later_fight','extra_duplicate','failed','no_gap','wrong_clock','long_gap',
                     'gap_report','bad_slot','streak','mixed_scout','later_failure'):
            with self.subTest(case=case):
                groups = deepcopy(timeline)
                jump = groups[1]
                r = jump['review']
                if case=='local': r['analysisProvider']='local'
                if case=='positive': r['verdict']='패배'
                if case=='one_view': r['perspectives'].pop()
                if case=='scout': r['perspectives'][0]['view']='정찰'
                if case=='stage_seen': r['perspectives'][0]['visibleStage']='4-1'
                if case=='gear': r['gear']=dict(holders=[{}])
                if case=='slot': r['factors']=[dict(captureNumber=1)]
                if case=='gap': jump['captureGaps']=[dict(after=1,seconds=12)]
                if case=='duplicate_index': jump['index']=groups[3]['index']
                if case=='reverse_index': jump['index']=20
                if case=='second_jump': groups[6]['stage']='5-1'
                if case=='missing_return': groups[4]['stage']=None
                if case=='nonconsecutive': groups[3]['stage']='2-7'
                if case=='no_later_fight': groups[9]['review']['factors']=[]
                if case=='extra_duplicate': groups[10]['stage']='4-1'
                if case=='failed': groups[1]['reviewFailed']=True
                if case=='no_gap': groups.pop(2)
                if case=='wrong_clock': r['state']['stage']='3-1'
                if case=='long_gap': groups[3]['stage']=None
                if case=='gap_report': groups[2]['review']=dict(verdict='승리')
                if case=='bad_slot': jump['frames']=['last']
                if case=='streak': r['streakReadings']=dict(last=1)
                if case=='mixed_scout': groups[9]['review']['perspectives'].append(dict(number=2,view='정찰'))
                if case=='later_failure': groups[9]['reviewFailed']=True
                frozen = deepcopy(groups)
                rows = [dict(index=g['index'],stage=g['stage']) for g in groups if g['stage']]
                valid = units.independent_fights(rows,groups)
                self.assertEqual(any(rows[i]['stage']=='3-5' for i in valid),case in ('clean','local'))
                self.assertFalse(any(rows[i]['stage']=='4-1' for i in valid))
                self.assertEqual(groups,frozen)
                if case in ('positive','failed','streak','wrong_clock','later_failure'):
                    self.assertNotEqual(units.recognition_key(dict(groups=timeline)),
                                        units.recognition_key(dict(groups=groups)))

    def test_unique_complete_rack_needs_independent_cast_and_second_rack(self):
        h = rack('a','a','c', team=1)
        row = fight('4-6', h, rack('x','y',team=1))
        row['_casts'] = {('2','Y')}
        row['teams'][1] = [dict(id='Y')]
        board = [dict(id='X',items=['a','c','a']),dict(id='Y',items=['y','x','z'])]
        self.assertEqual(units.exact_loadout(row, [[], board], 0), 1)
        self.assertIsNone(units.exact_loadout(row, [[], board, board], 0))
        self.assertIsNone(units.exact_loadout(row, [board], 0))
        row['gear']['holders'].pop()
        self.assertIsNone(units.exact_loadout(row, [[], board], 0))

    def test_two_direct_opponent_witnesses_can_recover_an_animated_pose(self):
        for case in ('clean', 'different', 'competing', 'cast', 'low', 'duplicate_stage', 'duplicate_actor'):
            with self.subTest(case=case):
                h = rack('a',team=1)
                f = fight('3-3', h)
                anchors = [fight(stage, rack('a','b',team=1,uid='X')) for stage in ('4-3','5-3')]
                for r in [f, *anchors]:
                    r['_casts'] = {('2','Y'),('3','Z')}
                for a in anchors:
                    a['_casts'].add(('1','X'))
                    a['gear']['holders'][0]['unitSource'] = '교전 장비·결과 대조'
                if case == 'competing':
                    f['gear']['holders'].append(rack('a', team=1, x=.75))
                elif case == 'duplicate_stage':
                    anchors[1]['stage'] = anchors[0]['stage']
                elif case == 'duplicate_actor':
                    anchors[1]['_casts'].add(('4','X'))
                elif case == 'cast':
                    anchors[0]['_casts'].remove(('1','X'))
                elif case == 'different':
                    anchors[1]['gear']['holders'][0]['x'] = .9
                with patch.object(units,'visual_match',return_value=.36 if case == 'low' else .60):
                    units.revisit_opponents([f,*anchors], [0]*3, [[dict(id='X',items=['a','b'])]])
                self.assertEqual(bool(h.get('unitId')), case == 'clean')

    def test_temporary_icons_stay_visible_but_not_in_coach_counts(self):
        image = Image.new('RGB', (1280, 804))
        season, version, *_ = gear._index()
        for glove in gear.GLOVES:
            matches = rack('DA_InfinityEdge', 'DA_Deathblade', glove)['items']
            with patch.object(gear, '_icons', return_value=matches):
                result = gear.inspect(image, {'set':season,'dataVersion':version,'patchAtSync':'19.2'}, 1,
                                      bars=[[(640,450)],[(640,150)]])
            self.assertEqual(result['counts'], [0]*6)
            self.assertTrue(all(len(h['items'])==3 for h in result['holders']))
