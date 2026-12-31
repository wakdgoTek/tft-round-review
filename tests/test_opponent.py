"""Fictional, anonymous racks and portraits. No match files are needed."""
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

import gear_evidence as gear
import unit_evidence as units


def rack(*items, team=1, x=.51, y=.20):
    return dict(team=team, x=x, y=y, back=False, items=[dict(id=k, similarity=.92) for k in items])


def fight(names, racks):
    return dict(gear=dict(holders=racks), teams=[[], [dict(id=k) for k in names]], bars=[5, 6])


def piece(uid, *items):
    return dict(id=uid, items=list(items))


class OpponentEvidenceTests(unittest.TestCase):
    def test_reconstructed_or_result_icon_cannot_prove_a_rack_or_a_rematch(self):
        for flag in ('recovered', 'fromResult'):
            with self.subTest(flag=flag):
                wearer = rack('a', 'b')
                wearer['items'][1][flag] = True
                row = fight(['A'], [wearer])
                units.bind_rival(row, self.board)
                self.assertNotIn('unitId', wearer)
                self.assertEqual(units.overlap(row, 1, self.board), (1, 1, 0))
                self.assertEqual(len(wearer['items']), 2)
                glove = rack('a', 'b', 'DA_ThiefsGloves')
                glove['items'][2][flag] = True
                self.assertEqual(units.evidence(glove), [])
                self.assertEqual(units.evidence(rack('a','a')), ['a','a'])

    def test_a_third_inferred_icon_cannot_choose_between_two_real_owners(self):
        board = [piece('A','a','a','b'),piece('B','a','a','c')]
        for side in (0, 1):
            for flag in ('recovered', 'fromResult', None):
                with self.subTest(side=side,flag=flag):
                    wearer = rack('a','a','b',team=side)
                    if flag:
                        wearer['items'][2].update({flag: True, 'similarity': .68})
                    row = fight(['A','B'], [wearer])
                    row['teams'][0] = [dict(id='A'),dict(id='B')]
                    roster={u['id']:dict(stats=dict(range=1)) for u in board}
                    units.bind_equipment(row, side, roster, board)
                    self.assertEqual(wearer.get('unitId'), None if flag else 'A')

    def setUp(self):
        self.board = [piece('A', 'a', 'b', 'c'), piece('B', 'd', 'e', 'f'), piece('C', 'g'),
                      piece('D', 'DA_ThiefsGloves', 'h', 'i')]
        self.sample = np.random.default_rng(19).integers(0, 256, (24, 26, 3), dtype=np.uint8)

    @staticmethod
    def last_pair():
        boards=[[piece('A','a','b'),piece('B','c','d','e'),piece('C')],
                [piece('D','f','g'),piece('E','h','i','j'),piece('F')]]
        first=fight([], [rack('a','b',team=0)])
        last=fight(['D','E'],[rack('a','b',team=0,x=.3),rack('c','d','e',team=0,x=.6),
                             rack('f','g',x=.32),rack('h','i','j',x=.61)])
        timeline=[]
        for index,stage,row,names in ((1,'3-1',first,'A'),(3,'3-2',last,'AB')):
            row.update(index=index,stage=stage,bars=[3,3])
            row['gear'].update(capture=1,aspect=2)
            row['teams'][0]=[dict(id=n) for n in names]
            timeline.append(dict(index=index,stage=stage,frames=['opening'],reviewFrames=['opening'],
                                 review=dict(perspectives=[dict(number=1,view='내 실제 교전')])))
        return boards,first,last,timeline

    def test_conflicting_or_failed_tail_is_not_a_result_or_an_earlier_wearer_witness(self):
        for case in ('clean','repeat','reverse','reused index','failed','scout','other stage','gap'):
            with self.subTest(case=case):
                boards,first,last,timeline=self.last_pair()
                if case in ('repeat','reverse'):
                    timeline.insert(1,dict(index=2,stage='3-2' if case=='repeat' else '3-3',reviewFailed=True))
                elif case=='reused index':
                    timeline.insert(1,dict(index=3,stage=None))
                elif case=='failed':
                    timeline[-1]['reviewFailed']=True
                elif case=='scout':
                    timeline[-1]['review']['perspectives'][0]['view']='정찰'
                elif case=='other stage':
                    timeline[-1]['review']['perspectives'][0]['visibleStage']='4-2'
                elif case=='gap':
                    timeline[-1]['captureUnavailable']=True
                roster={name:dict(stats=dict(range=1)) for name in 'ABC'}
                result=units.reconcile({1:first,3:last},boards,roster,timeline=timeline,eligible_last=True)
                valid=case=='clean'
                self.assertEqual(first['gear']['holders'][0].get('unitId'),'A' if valid else None)
                self.assertEqual(result,dict(own=boards[0],opponent=boards[1]) if valid else {})
                self.assertEqual(last.get('confirmed',[]),[0,1] if valid else [])
                self.assertEqual([e['id'] for e in last['teams'][1]],list('DEF' if valid else 'DE'))

    def test_last_physical_capture_cannot_be_replaced_by_an_earlier_independent_board(self):
        for case in ('disputed','missed'):
            with self.subTest(case=case):
                boards,first,last,timeline=self.last_pair()
                first['teams'][0].append(dict(id='B'))
                first['gear']['holders'].append(rack('c','d','e',team=0,x=.63))
                if case=='disputed':
                    timeline.insert(1,dict(index=2,stage='3-2',reviewFailed=True))
                else:
                    timeline.append(dict(index=4,stage='3-3',reviewFailed=True))
                result=units.reconcile({1:first,3:last},boards,{},timeline=timeline,eligible_last=True)
                self.assertEqual(result,dict(own=boards[0]))
                self.assertFalse(first.get('confirmed'))
                self.assertFalse(last.get('confirmed'))

    def test_duplicate_cannot_supply_only_roster_support_for_an_item_match(self):
        boards,first,last,timeline=self.last_pair()
        middle=fight([],[])
        middle.update(index=2,stage='3-2')
        middle['teams'][0]=[dict(id=k) for k in 'AB']
        last.update(index=4,stage='3-3')
        last['teams'][0]=[]
        timeline[-1].update(index=4,stage='3-3')
        timeline[1:1]=[dict(index=2,stage='3-2'),dict(index=3,stage='3-2',reviewFailed=True)]
        result=units.reconcile({1:first,2:middle,4:last},boards,{},timeline=timeline,eligible_last=True)
        self.assertEqual(result,{})
        self.assertNotIn('unitId',first['gear']['holders'][0])

    def test_edge_needs_red_band_and_dark_mana_not_just_color(self):
        img = np.full((90, 200, 3), 235, dtype=np.uint8)
        img[12:16, 45:94] = (160, 21, 22)
        self.assertEqual(gear._extra_markers(img), [])
        img[16:20, 45:94] = (14, 24, 49)
        x, y = gear._extra_markers(img)[0]
        self.assertLess(abs(x-70), 3)
        self.assertLess(abs(y-13), 3)
        self.assertIsNone(units.augment_patch(Image.new('RGB', (1280, 720), 'white')))

    def test_distinct_racks_work_without_spell_and_do_not_invent_missing_items(self):
        row = fight([], [rack('a','b'), rack('d','e','f'), rack('g')])
        self.assertEqual(units.match_board(row, 1, [self.board]), 0)
        units.bind_rival(row, self.board)
        self.assertEqual([h.get('unitId') for h in row['gear']['holders']], ['A','B',None])
        self.assertEqual(len(row['gear']['holders'][0]['items']), 2)
        self.assertEqual({x['id'] for x in row['teams'][1]}, {'A','B'})

    def test_single_item_requires_spell_and_no_ambiguity(self):
        for extra, expected in [([], 'C'), ([piece('E', 'g')], None)]:
            row = fight(['C'], [rack('a','b'), rack('d','e','f'), rack('g')])
            units.bind_rival(row, self.board+extra)
            self.assertEqual(row['gear']['holders'][2].get('unitId'), expected)
        row = fight(['C'], [rack('a','b'), rack('d','e','f'), rack('g'), rack('g')])
        units.bind_rival(row, self.board)
        self.assertNotIn('unitId', row['gear']['holders'][2])

    def test_last_board_cannot_supply_a_missing_cast_for_single_item_or_tie(self):
        own = [piece('X','x1','x2'), piece('Y','y1','y2','y3')]
        for tied in (False, True):
            for cast in (False, True):
                with self.subTest(tied=tied, cast=cast):
                    # A and B independently identify the opponent. In the tie,
                    # C's pair also fits D, even though only C matches exactly.
                    board = self.board[:2]+([piece('C','g','h'), piece('D','g','h','j')]
                                            if tied else [piece('C','g')])
                    focus = rack('g','h',x=.55) if tied else rack('g',x=.55)
                    racks = [rack('x1','x2',team=0,x=.3),rack('y1','y2','y3',team=0,x=.6),
                             rack('a','b','c',x=.3),rack('d','e','f',x=.42),focus]
                    if tied:
                        racks.append(rack('j',x=.7))
                    names = ['A','B'] + (['C'] if cast else [])
                    row = fight(names, racks)
                    row.update(index=1, stage='4-3', bars=[2,len(board)],
                               _casts={(str(i),uid) for i,uid in enumerate(names)})
                    row['teams'][0] = [dict(id=p['id']) for p in own]
                    for entry in row['teams'][1]:
                        entry['source'] = '교전 스킬 추정'
                    units.reconcile({'1':row}, [own,board], {}, eligible_last=True)
                    self.assertIn(1,row['confirmed'])
                    self.assertIn('C',{p['id'] for p in row['teams'][1]})
                    self.assertEqual(focus.get('unitId'),'C' if cast else None)
                    if not cast:
                        self.assertNotIn('unitSource',focus)
                    self.assertNotIn('_casts',row)

    def test_final_mana_cannot_create_enemy_cast_or_override_conflicting_equipment(self):
        # C is also on our board. Its unclaimed spell is not enemy evidence
        # until the original team identification independently supports it.
        own = [piece('X','x1','x2'), piece('C','y1','y2','y3')]
        for paired in (False, True):
            for case, items, expected in (
                    ('unresolved', ['h'], None),
                    ('unresolved_fit', ['g','h'], None),
                    ('changed', ['h'], None),
                    ('rolled', ['DA_ThiefsGloves','g','h'], None),
                    ('tied', ['g','h'], None),
                    ('added', ['g','h'], 'C'),
                    ('earlier', ['h'], 'C')):
                with self.subTest(paired=paired, case=case):
                    board = self.board[:2] + [piece('C', *items), piece('D','g')]
                    focus = rack('g', x=.55, y=.10)
                    second = rack('d','e','f', x=.42, y=.10 if paired else .20)
                    racks = [rack('x1','x2',team=0,x=.3),rack('y1','y2','y3',team=0,x=.6),
                             rack('a','b','c',x=.3),second,focus]
                    names = ['A','B'] if case.startswith('unresolved') else ['A','B','C']
                    row = fight(names, racks)
                    row.update(index=1, stage='4-3', bars=[2,4], _size=(1000,800),
                               _casts={('1','A'), ('2','B'), ('3','C')},
                               _opening=[(550,80,0)], _readings=[(.55,.10,0)])
                    if paired:
                        row['_opening'].append((420,80,.5))
                        row['_readings'].append((.42,.10,.5))
                    if case == 'tied':
                        # Removing unclaimed D must not break an existing tie
                        # between two casters with the same mana and item.
                        row['_casts'].add(('4','D'))
                    row['teams'][0] = [dict(id=p['id']) for p in own]
                    for entry in row['teams'][1]:
                        entry['source'] = '교전 스킬 추정'
                    roster = {k:dict(stats=dict(range=4 if k in 'CD' or (paired and k=='B') else 1,
                                                startMana=30 if k=='B' else 0,maxMana=60))
                              for k in 'ABCD'}
                    units.reconcile({'1':row}, [own,board], roster, eligible_last=case!='earlier')
                    self.assertEqual(1 in row.get('confirmed',()), case!='earlier')
                    self.assertEqual(second['unitId'], 'B')
                    self.assertEqual(focus.get('unitId'), expected)
                    self.assertEqual('unitSource' in focus, bool(expected))
                    self.assertEqual([i['id'] for i in focus['items']], ['g'])

    def test_later_pair_needs_direct_unique_cast_before_result_substitution(self):
        # Enough other racks to confirm the last opponent independently.
        anchors = self.board[:2] + [piece('E','j','k','l'),piece('F','m','n','o')]
        for final in (False,True):
            for case in ('direct','unclaimed','tie','two actors','no spell','inferred','mirror','matching'):
                with self.subTest(final=final,case=case):
                    ally = 'C' if case=='mirror' else 'Y'
                    own = [piece('X','x1','x2'),piece(ally,'y1','y2','y3')]
                    board = anchors + [piece('C','g','h')]
                    if case=='tie':
                        board.append(piece('D','g','h'))
                    racks = [rack(*p['items'],team=0) for p in own] + [rack(*p['items']) for p in anchors]
                    names = ['A','B','E','F']
                    if case not in ('unclaimed','matching'):
                        names.append('C')
                    row = fight(names,racks)
                    row['teams'][0] = [dict(id=p['id']) for p in own]
                    for p in row['teams'][1]:
                        p['source'] = '교전 스킬 추정'
                    if case=='inferred':
                        row['teams'][1][-1]['source']='교전 스킬·상대 덱 대조'
                    spells = {(uid,uid) for uid in 'ABEF'}
                    if case not in ('no spell','matching'):
                        spells.add(('1','C'))
                    if case=='two actors':
                        spells.add(('2','C'))
                    later = rack('g','h') if case in ('matching','mirror') else rack('g','h','z')
                    row.update(index=1,stage='3-5',bars=[2,len(board)],_casts=spells,
                               _later=('opening-alt',[later]))
                    if case=='unclaimed':
                        row['teams'][0].append(dict(id='C',source='특성 조합'))
                        row['bars'][0]+=1
                    units.reconcile({'1':row},[own,board],{},eligible_last=final)
                    self.assertEqual(1 in row.get('confirmed',()),final)
                    self.assertNotIn('_later',row)
                    self.assertNotIn('_casts',row)
                    self.assertEqual(len(row['gear']['holders']),len(racks))
                    if case in ('direct','matching','mirror'):
                        self.assertEqual(row.get('followup'),[dict(id='C',items=['g','h'],frame='opening-alt')])
                    else:
                        self.assertNotIn('followup',row)

    def test_later_gear_preserves_duplicates_and_rejects_competing_wearers(self):
        def later(racks, opening=()):
            row=fight([],list(opening))
            row['_later']=('opening-late',racks)
            units.resolve_hidden(row,[piece('C','g','g','i')])
            return row.get('followup')
        expected=[dict(id='C',items=['g','g'],frame='opening-late')]
        self.assertEqual(later([rack('g','g')]),expected)
        self.assertEqual(later([rack('g','g')],[dict(team=0,unitId='C')]),expected)
        self.assertIsNone(later([rack('g','g')],[dict(team=1,unitId='C')]))
        for pair in (['g','g'],['g','i']):
            self.assertIsNone(later([rack(*pair),rack(*reversed(pair))]))
        self.assertIsNone(later([rack('DA_ThiefsGloves','g','g')]))

    def test_unknown_later_racks_are_review_only_and_preserve_no_coordinates(self):
        def clues(*extras):
            row=fight(['A'],[])
            row['_later']=('opening-alt',extras)
            units.resolve_hidden(row,None)
            self.assertNotIn('_later',row)
            self.assertNotIn('followup',row)
            self.assertEqual(row['gear']['holders'],[])
            self.assertEqual(row['teams'],[[],[dict(id='A')]])
            return row.get('followupGear',[])
        observed=rack('g','g','k')
        self.assertEqual(clues(observed,rack('g','k','g'),rack('x','y'),rack('w','z')),[
            dict(frame='opening-alt',items=['g','g','k']),dict(frame='opening-alt',items=['x','y'])])
        for update in (dict(similarity=.79),dict(recovered=True),dict(fromResult=True)):
            weak=rack('g','h')
            weak['items'][0].update(update)
            self.assertFalse(clues(weak))
        self.assertFalse(clues(rack('g','h',team=0),rack('DA_Component_A','h','j'),
                               rack('DA_ThiefsGloves','g','h'),dict(observed,bannerOverlap=True)))

    def test_glove_rolls_never_identify_another_unit(self):
        row = fight(['A','B'], [rack('a','b','c'), rack('d','e'), rack('a','b','DA_ThiefsGloves')])
        self.assertEqual(units.overlap(row, 1, self.board), (2, 6, 2))
        units.bind_rival(row, self.board)
        self.assertEqual(row['gear']['holders'][2]['unitId'], 'D')
        self.assertEqual(units.evidence(row['gear']['holders'][2]), ['DA_ThiefsGloves'])
        ambiguous = fight(['A'], [rack('DA_ThiefsGloves','a','b')])
        self.assertIsNone(units.match_board(ambiguous, 1, [self.board]))

    def test_nonadjacent_repeat_rejects_scout_and_swapped_gear(self):
        for wrong_actor, extra, expected in [(False, [], 'A'), (True, [], None), (False, ['d'], None)]:
            first = fight(['A'], [dict(rack('a', *extra), _patch=self.sample)])
            middle = fight([], [rack('g')])
            last = fight(['A','B'], [dict(rack('a','b','c'), _patch=self.sample), rack('e','f')])
            first['_casts'] = {('112','A')}
            last['_casts'] = {('113' if wrong_actor else '112','A')}
            rows = [first, middle, last]
            for i, row in enumerate(rows, 1):
                row.update(index=i, stage=f'3-{i}')
                row['gear'].update(capture=1, aspect=1.8)
            boards = [[], self.board]
            targets = units.rival_boards(rows, boards, 0)
            units.bind_rival(last, self.board)
            units.revisit_opponents(rows, targets, boards)
            self.assertEqual(first['gear']['holders'][0].get('unitId'), expected)
            self.assertIsNone(targets[1])

    def test_one_augment_or_identical_racks_do_not_make_two_pieces(self):
        first = fight(['A'], [rack('a')])
        second = fight(['A'], [rack('a','b','c'), rack('a','b','c')])
        first['_augment'] = second['_augment'] = self.sample[:, :, 0].copy()
        self.assertFalse(units.rematch(first, second))
        self.assertEqual(units.overlap(second, 1, self.board)[2], 0)
        self.assertIsNone(units.match_board(second, 1, [self.board]))

    def test_actor_matches_are_time_bounded_and_never_cached(self):
        events = [(2,'Purchase','1','A'), (11,'Spell','1','A'), (12,'Spell','2','C'),
                  (13,'Spell','2','B'), (15,'Spell','3','C')]
        self.assertEqual(units.opponent_casts(events, 10, 12), {('2','C')})
        row = fight(['C'], [dict(rack('g'), _patch=self.sample)])
        row.update(_casts={('2','C')}, _augment=self.sample)
        units.reconcile({'1': row}, [], {})
        self.assertNotIn('_casts', row)
        self.assertNotIn('_augment', row)
        self.assertNotIn('_patch', row['gear']['holders'][0])

    def test_witness_is_only_a_pointer_to_a_recorded_fight(self):
        first = fight(['A'], [dict(rack('a'), _patch=self.sample)])
        last = fight(['A','B'], [dict(rack('a','b'), _patch=self.sample), rack('d','e','f')])
        last.update(index=13, stage='3-1')
        last['gear'].update(capture=2, aspect=1.8)
        first['_casts'] = last['_casts'] = {('113','A')}
        units.bind_rival(last, self.board)
        units.revisit_opponents([first,last], [1,1], [[],self.board])
        holder = first['gear']['holders'][0]
        self.assertEqual(holder['witness'], dict(index=13, stage='3-1', capture=2, aspect=1.8, x=.51, y=.20))
        self.assertEqual([x['id'] for x in holder['items']], ['a'])

    def test_loading_slots_and_scout_rejection(self):
        frame = np.full((804, 1200, 3), 150, dtype='uint8')
        frame[109:127, 270:295] = 0
        self.assertTrue(units.loading_racks(Image.fromarray(frame), [(300, 100)]))
        self.assertFalse(units.loading_racks(Image.fromarray(frame), [(500, 100)]))
        before = fight([], [rack('a','b'),rack('z',team=0)])
        after = fight([], [rack('b','a'),rack('d','e'),rack('z',team=0)])
        before['_strip'] = after['_strip'] = self.sample[:,:,1].copy()
        self.assertTrue(units.same_fight(before, after))
        after['gear']['holders'][-1] = rack('x', team=0)
        self.assertFalse(units.same_fight(before, after))
        after['gear']['holders'][-1] = rack('z', team=0)
        after['gear']['holders'][0] = rack('a', 'q')
        self.assertFalse(units.same_fight(before, after))

    def test_retry_uses_exposure_interval_not_delayed_jpeg_write(self):
        slots = ['both-bars', 'opening-alt']
        group = dict(index=1, stage='3-2', frames=slots, reviewFrames=slots,
                     review=dict(factors=[dict(captureNumber=1)],
                                 perspectives=[dict(number=n,view='내 실제 교전') for n in (1,2)]))
        before = fight([], [rack('a','b'), rack('z',team=0)])
        before['gear']['capture'] = 1
        for times, stamps, saved, accept in [
                ([20,22], [100,102], 108, True),    # slow encoding
                ([20,20], [100,100], 102, False),   # alias of the primary frame
                ([20,18], [100,98], 102, False),    # delayed earlier frame
                ([20,24.6], [], 108, True),
                ([20,24.7], [], 102, False),
                ([], [100,102], 108, True),
                ([], [100], 102, False),            # no second exposure stamp
                ([], [], 102, True),                # old JPEG pair
                ([], [], 108, False)]:
            with self.subTest(times=times, stamps=stamps, saved=saved):
                group.update(frameTimes=dict(zip(slots,times)), captureTimes=dict(zip(slots,stamps)))
                after = fight([], [rack('a','b'), rack('d','e'), rack('z',team=0)])
                after['gear']['capture'] = 2
                before['_strip'] = after['_strip'] = self.sample[:,:,1].copy()
                path = Mock()
                path.stat.return_value.st_mtime = saved
                with patch.object(units,'captured',return_value=path), \
                        patch.object(units,'inspect_group',return_value=after) as inspect:
                    result = units.retry_opening(None,group,{},[],set(),{},(0,200),before,100)
                self.assertIs(result, after if accept else before)
                self.assertEqual(inspect.call_count, int(accept))
                if accept:
                    self.assertEqual(inspect.call_args.kwargs['retry'], 2)
                    self.assertEqual(result['recoveredFrom'], 1)
                if times or stamps:
                    path.stat.assert_not_called()

    def test_mixed_cached_gear_is_read_again_on_the_original_frame(self):
        later = dict(rack('a','b'), frame='opening-late')
        group = dict(index=1, stage='3-2', frames=['opening','opening-late'], reviewFrames=['opening'],
                     review=dict(analysisProvider='local', factors=[dict(captureNumber=1)],
                                 gear=dict(capture=1, version='v', holders=[later])))
        bars = [[(350,100),(500,100)],[(350,200),(500,200)]]
        with patch.object(units,'captured',return_value='synthetic'), \
                patch.object(Image,'open',return_value=Image.new('RGB',(1200,804))) as opened, \
                patch.object(units,'compact_shop_button',return_value=False), \
                patch.object(units.board_cues,'markers',return_value=bars), \
                patch.object(gear,'inspect',return_value=None) as inspect:
            self.assertIsNone(units.inspect_group(None,group,{},[],set(),{'dataVersion':'v'},(0,200)))
            opened.assert_called_once_with('synthetic')
            inspect.assert_called_once()
            self.assertEqual(inspect.call_args.args[2], 1)
        self.assertEqual(group['review']['gear']['holders'], [dict(rack('a','b'), frame='opening-late')])

    def test_overlapping_tank_pairs_require_cast_before_tie_break(self):
        board = [piece('A','a','b','c'), piece('B','d','e'),piece('C','d','e','f')]
        row = fight(['A','B'],[rack('a','b','c'),rack('d','e'),rack('e','f')])
        units.bind_rival(row,board)
        self.assertEqual(row['gear']['holders'][1]['unitId'],'B')
        self.assertNotIn('unitId',row['gear']['holders'][2])
