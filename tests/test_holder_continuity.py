"""Corroboration must be identical for saved and newly processed fights."""
from copy import deepcopy
import unittest

import lineup_review as lr
from tests.test_lineup_review import fixture


def inventory(*names):
    return [dict(id=k, similarity=.91) for k in names]


def setup():
    m, b, roster = fixture()
    b.update(lineupRevision=3, dictionary=dict(roster=dict(
        units=list(roster.values()), patchAtSync='19.2', dataVersion='1.2.3')))
    for i, row in enumerate(b['groups'].values()):
        row.update(teams=[[], []], bodyMatches=[], bars=[1, 3])
        gear = row['gear']
        actor = dict(team=1, x=.37, y=.1, badge=2)
        p = dict(team=1, x=.45, y=.1, badge=2)
        q = dict(team=1, x=.53, y=.1, badge=2)
        gear['points'] = [gear['points'][0], p, q, actor]
        gear['holders'] = [dict(p, items=inventory('a','b')), dict(q, items=inventory('c','d'))]
        if i:
            for h, uid in zip(gear['holders'], 'BC'):
                h.update(unitId=uid, unitSource='교전 장비·결과 대조')
            row['bodyMatches'] = [dict(actor, id='A')]
        else:
            row['teams'][1].append(dict(id='A', source='교전 스킬 추정'))
            actor['suggestions'] = [dict(id='A', basis='명단·마나')]
            p['suggestions'] = deepcopy(actor['suggestions'])
    return m, b, roster


def names(m, b):
    row = lr.archived(m, b)['groups']['1']
    return [s.name for s in lr.markers(row, 1)]


def bracket():
    m,b,_ = setup()
    for i,row in enumerate(b['groups'].values()):
        row['teams'][1] = [dict(id=k,source='교전 스킬 추정') for k in 'ABC']
        gear = row['gear']
        gear['points'][1].pop('suggestions', None)
        gear['points'][-1].pop('suggestions', None)
        gear['holders'][0] = dict(gear['points'][1], items=inventory(
            *[('a','DA_Component_Belt'), ('a','b'), ('a','b','e')][i]))
        gear['holders'][1].update(unitId='C',items=inventory('c'))
        if i != 1:
            gear['holders'][0].update(unitId='B',unitSource='외형 추정')
    return m,b


def mana_pair():
    m,b,_ = setup()
    row = b['groups']['1']
    row['teams'][1].append(dict(id='B', source='교전 스킬 추정'))
    row['gear']['points'][-1]['suggestions'].append(dict(id='B', basis='명단·마나'))
    point = row['gear']['points'][1]
    point.pop('suggestions')
    row['bodyMatches'] = [dict(point,id='B',source='교전 명단·국소 외형 추정')]
    return m,b


class HolderContinuity(unittest.TestCase):
    def carry(self):
        m,b,_ = setup()
        b['lineupRevision'] = 5
        for v in b['dictionary']['roster']['units']:
            v['stats']['range'] = 4 if v['id']=='A' else 1
        del b['groups']['3']
        m['groups'].pop()
        for i, row in enumerate(b['groups'].values()):
            row['teams'][1] = [dict(id=k,source='교전 스킬 추정') for k in 'ABC']
            row['bodyMatches'] = []
            gear = row['gear']
            p = dict(team=1,x=.43,y=.11,badge=2)
            gear['points'] = [p,dict(team=1,x=.53,y=.21),dict(team=1,x=.59,y=.22)]
            gear['holders'] = [dict(p,items=inventory('x','y','x') if i else inventory('x'))]
            if i:
                p['suggestions'] = [dict(id='A',basis='명단·마나')]
        return m,b

    def test_repeated_ranged_caster_and_completed_duplicate_equipment(self):
        m,b=self.carry()
        before = deepcopy(b)
        out = lr.archived(m,b)
        self.assertEqual(b,before)
        self.assertEqual(out['lineupRevision'],lr.REVISION)
        self.assertIs(lr.archived(m,out),out)
        for i,row in out['groups'].items():
            h = row['gear']['holders'][0]
            self.assertEqual(h['unitId'],'A')
            self.assertIn('3-2' if i=='1' else '3-1', h['unitSource'])
            self.assertEqual(h['items'],b['groups'][i]['gear']['holders'][0]['items'])
        for rev in (3,4):
            self.assertEqual(lr.archived(m,dict(b,lineupRevision=rev)),out)

    def test_abstain_on_rack_conflict_and_noncombat(self):
        for change in ('removed','wrongHint','duplicate','earlyTie','rank','delayed',
                       'aspect','recycled','scout','cover','glove','stale'):
            with self.subTest(change=change):
                m,b = self.carry()
                first,last = b['groups'].values()
                g=last['gear']
                if change=='removed':
                    first['gear']['holders'][0]['items'] = inventory('other')
                elif change=='wrongHint':
                    g['points'][0]['suggestions'][0]['id']='C'
                elif change=='duplicate':
                    g['holders'].append(dict(g['points'][1], items=inventory('x')))
                elif change=='earlyTie':
                    first['gear']['points'][1]['y']=.12
                elif change=='rank':
                    g['points'][0]['badge']=1
                elif change=='delayed':
                    g['holders'][0]['frame']='opening'
                elif change=='aspect':
                    g['aspect']=1.6
                elif change=='recycled':
                    first['teams'][1][0]['source']='재대결 스킬·장비 추정'
                elif change=='scout':
                    m['groups'][0]['review']['viewBlocked']=True
                elif change=='cover':
                    m['groups'][0]['captureGaps']=True
                elif change=='glove':
                    g['holders'][0]['items'][-1]['id']='DA_ThiefsGloves'
                else:
                    g['holders'][0]['items'][1]['fromResult']=True
                result=lr.archived(m,b)
                for row in result['groups'].values():
                    self.assertNotIn('unitId',row['gear']['holders'][0])

    def test_two_matching_frontliners_do_not_place_earlier_owner_without_cast(self):
        m,b = self.carry()
        first,last = b['groups'].values()
        first['teams'][1]=[]
        for r in (first,last):
            r['bodyMatches']=[dict(p,id=k,source='외형 추정')
                              for k,p in zip('BC',r['gear']['points'][1:])]
        out=lr.archived(m,b)
        self.assertNotIn('unitId',out['groups']['1']['gear']['holders'][0])
        self.assertEqual(out['groups']['2']['gear']['holders'][0]['unitId'],'A')
        last['bodyMatches'][0]['source']='교전 스킬·시작 마나·동료 외형 추정'
        self.assertNotIn('unitId',lr.archived(m,b)['groups']['2']['gear']['holders'][0])

    def test_pair_transfer_requires_separate_equipped_caster(self):
        m,b,_=setup()
        b['lineupRevision']=5
        del b['groups']['3']
        m['groups'].pop()
        first,last=b['groups'].values()
        first['teams'][1]=[dict(id=k,source='교전 스킬 추정') for k in 'BC']
        first['gear']['points'][1].pop('suggestions')
        first['gear']['holders'][1]['unitId']='C'
        self.assertEqual(names(m,b)[0],'B')
        last['gear']['holders'][1]['items'][0]['id']='different'
        self.assertIsNone(names(m,b)[0])

    def test_bracket_item_completion_on_saved_and_current_evidence(self):
        for rev in (3,4):
            m,b = bracket()
            b['lineupRevision'] = rev
            before = deepcopy(b)
            out = lr.archived(m,b)
            self.assertEqual(out['lineupRevision'], lr.REVISION)
            self.assertEqual(out['groups']['2']['gear']['holders'][0]['unitId'], 'B')
            self.assertIs(lr.archived(m,out), out)
            self.assertEqual(b,before)

    def test_bracket_rejects_another_possible_owner_of_either_witness(self):
        # The earlier build is just 'a'. The return match needs the whole 'a,b'.
        for stage, build, flags in (
                ('1', ('a',), {}), ('2', ('a',), {}), ('2', ('a','b'), {}),
                ('3', ('a','b'), {}), ('3', ('b','a'), dict(recovered=True, similarity=.64)),
                ('1', ('c',), {}), ('2', ('c',), dict(similarity=.70)), ('3', ('c',), {})):
            with self.subTest(stage=stage, build=build, flags=flags):
                m,b = bracket()
                b['lineupRevision'] = 4
                gear = b['groups'][stage]['gear']
                items = inventory(*build)
                items[-1].update(flags)
                gear['holders'].append(dict(gear['points'][-1], items=items))
                before = deepcopy(b)
                out = lr.archived(m,b)['groups']
                self.assertEqual(b, before)
                self.assertNotIn('unitId', out['2']['gear']['holders'][0])
                for key in ('1','3'):
                    self.assertEqual(out[key]['gear']['holders'][0]['unitId'], 'B')

    def test_bracket_keeps_distinct_build_and_second_unique_peer_icon(self):
        for stage, build in (('1', ('z',)), ('2', ('b',)), ('3', ('a',)), ('2', ('c',))):
            with self.subTest(stage=stage, build=build):
                m,b = bracket()
                for row in b['groups'].values():
                    row['gear']['holders'][1]['items'] = inventory('c','d')
                gear = b['groups'][stage]['gear']
                gear['holders'].append(dict(gear['points'][-1], items=inventory(*build)))
                out = lr.archived(m,b)['groups']
                self.assertEqual(out['2']['gear']['holders'][0]['unitId'], 'B')

    def test_unplaced_opening_rack_can_veto_but_never_supply_a_wearer(self):
        for stage, build in (('1', ('a',)), ('2', ('c',)), ('3', ('b','a'))):
            for case in ('noBar','twoBars','twoRacks','conflictingNames'):
                with self.subTest(stage=stage, case=case):
                    m,b = bracket()
                    b['lineupRevision'] = 4
                    row = b['groups'][stage]
                    gear = row['gear']
                    p = dict(team=1, x=.69, y=.12)
                    rack = dict(p, items=inventory(*build))
                    rack['items'][0].update(recovered=True, similarity=.65)
                    gear['holders'].append(rack)
                    if case != 'noBar':
                        gear['points'].append(p)
                    if case == 'twoBars':
                        gear['points'].append(dict(p, x=.691))
                    elif case == 'twoRacks':
                        gear['holders'].append(dict(p, items=inventory('z')))
                    elif case == 'conflictingNames':
                        row['bodyMatches'].extend(dict(p, id=k) for k in ('A','C'))
                    before = deepcopy(b)
                    out = lr.archived(m,b)
                    self.assertEqual(out['lineupRevision'], lr.REVISION)
                    self.assertNotIn('unitId', out['groups']['2']['gear']['holders'][0])
                    self.assertNotIn('unitId', out['groups'][stage]['gear']['holders'][2])
                    self.assertEqual(b, before)

    def test_only_one_opposing_opening_strip_can_contest_the_whole_build(self):
        for case in ('ally','split','other','unreadable','frame','later','capture','opening',
                     'iconCapture','iconLater'):
            with self.subTest(case=case):
                m,b = bracket()
                b['lineupRevision'] = 4
                gear = b['groups']['3']['gear']
                rack = dict(team=1, x=.69, y=.12, items=inventory('a','b'))
                gear['holders'].append(rack)
                if case == 'ally':
                    rack['team'] = 0
                elif case == 'split':
                    gear['holders'].append(dict(rack, x=.77, items=[rack['items'].pop()]))
                elif case == 'other':
                    rack['items'] = inventory('a','a')
                elif case == 'unreadable':
                    del rack['items'][1]['id']
                elif case.startswith('icon'):
                    rack['items'][1].update({'capture':2} if case == 'iconCapture' else {'later':True})
                else:
                    rack[case] = dict(frame='later', later=True, capture=2, opening=False)[case]
                out = lr.archived(m,b)['groups']
                self.assertEqual(out['2']['gear']['holders'][0]['unitId'], 'B')

    def test_unplaced_carry_conflict_counts_duplicate_items_on_one_wearer(self):
        for build, expected in ((('x','y'), 'A'), (('x','x','y'), None)):
            with self.subTest(build=build):
                m,b = self.carry()
                for row in b['groups'].values():
                    row['gear']['holders'][0]['items'] = inventory('x','x','y')
                gear = b['groups']['2']['gear']
                gear['holders'].append(dict(team=1, x=.69, y=.12, items=inventory(*build)))
                out = lr.archived(m,b)['groups']
                for row in out.values():
                    self.assertEqual(row['gear']['holders'][0].get('unitId'), expected)

    def test_bracket_needs_two_independent_witnesses_and_stable_peer(self):
        for change in ('scout','removed','rank','peer','conflict','missing','previous','wrongItem','blur'):
            with self.subTest(change=change):
                m,b = bracket()
                b['lineupRevision'] = 4
                gear = b['groups']['3']['gear']
                if change == 'scout':
                    m['groups'][0]['review']['viewBlocked'] = True
                elif change == 'removed':
                    gear['holders'][0]['items'].pop(0)
                elif change == 'rank':
                    gear['points'][1]['badge'] = 1
                elif change == 'peer':
                    gear['points'][2]['x'] = gear['holders'][1]['x'] = .6
                elif change == 'conflict':
                    gear['holders'][0]['unitId'] = 'A'
                elif change == 'missing':
                    b['groups']['2']['teams'][1].pop()
                elif change == 'previous':
                    b['groups']['1']['bodyMatches'].append(dict(
                        b['groups']['1']['gear']['points'][1],id='B',source='세 교전 장비·동료·착용 위치 추정'))
                elif change == 'wrongItem':
                    gear['holders'][1]['items'] = inventory('d')
                else:
                    gear['holders'][0]['items'][0]['similarity'] = .71
                out = lr.archived(m,b)
                self.assertNotIn('unitId',out['groups']['2']['gear']['holders'][0])
                self.assertEqual(out['groups']['1']['gear']['holders'][0]['unitId'], 'B')

    def test_mana_tie_requires_distinct_appearance_witness(self):
        for change in ('stable','rank','other','invalid','fallback','double','duplicate','candidate'):
            with self.subTest(change=change):
                m,b = mana_pair()
                row = b['groups']['1']
                pts = row['gear']['points']
                if change == 'rank':
                    pts[1]['badge'] = 1
                elif change == 'other':
                    pts[-1]['y'] = .26
                elif change == 'invalid':
                    row['bodyMatches'][0]['source'] = '외형·마나 추정'
                elif change == 'fallback':
                    row['bodyMatches'][0]['frame'] = 2
                elif change == 'double':
                    pts[2]['suggestions'] = [dict(id='A',basis='명단·마나')]
                elif change == 'duplicate':
                    row['teams'][1].append(dict(row['teams'][1][1]))
                elif change == 'candidate':
                    pts[-1]['suggestions'][0]['basis'] = '외형·장비 후보'
                self.assertEqual(names(m,b)[-1], 'A' if change == 'stable' else None)

    def test_two_known_wearers_back_a_third_cast_but_not_a_substitute(self):
        m,b,_ = setup()
        for row in b['groups'].values():
            gear = row['gear']
            row['teams'][1] = [dict(id=k,source='교전 스킬 추정') for k in 'ABC']
            for h,uid in zip(gear['holders'],'BC'):
                h.update(unitId=uid)
            row['bodyMatches'] = []
            new = dict(gear['points'][-1],items=inventory('z','DA_Component_Tear'))
            if row['index'] != 1:
                new.update(unitId='A',unitSource='교전 스킬·마나·위치 추정')
            gear['holders'].append(new)
        self.assertEqual(names(m,b), ['B','C','A'])
        b['groups']['1']['teams'][1].pop(0)
        self.assertEqual(names(m,b), ['B','C',None])

    def test_three_encounters_and_shared_mana_hint(self):
        m,b,r = setup()
        old = deepcopy(b)
        self.assertEqual(names(m,b), ['B','C','A'])
        result = lr.archived(m,b)
        self.assertIs(lr.archived(m,result), result)
        self.assertEqual(b,old)
        self.assertEqual(result['groups']['1']['gear']['holders'][0]['unitId'], 'B')
        self.assertIs(lr.enrich(m,b,r,lambda:True), b)
        self.assertIs(lr.archived(dict(m,patch='19.3'),b), b)

    def test_each_rematch_needs_direct_and_uncontested_equipment(self):
        for key in ('1', '2', '3'):
            for case in ('clean','other','late','capture','manual','confirmed','weakTwin',
                         'recoveredTwin','manualTwin','duplicate','lostDuplicate'):
                with self.subTest(key=key, case=case):
                    m,b,_ = setup()
                    row = b['groups'][key]
                    gear = row['gear']
                    rack = gear['holders'][0]
                    if case == 'late':
                        rack['items'][0]['later'] = True
                    elif case in ('clean','capture'):
                        rack['items'][0]['capture'] = 1 if case == 'clean' else 2
                    elif case == 'manual':
                        rack['manualName'] = True
                    elif case == 'confirmed':
                        rack['gearConfirmed'] = True
                    elif case in ('duplicate','lostDuplicate'):
                        for i, battle in b['groups'].items():
                            if case == 'duplicate' or i != key:
                                battle['gear']['holders'][0]['items'] = inventory('a','a','b')
                    else:
                        p = dict(team=1, x=.62, y=.11, badge=2)
                        twin = dict(p, items=inventory('a','z' if case=='other' else 'b'))
                        if case == 'weakTwin':
                            twin['items'][1]['similarity'] = .71
                        elif case == 'manualTwin':
                            twin['manualGear'] = True
                        else:
                            twin['items'][1]['recovered'] = True
                        gear['points'].append(p)
                        gear['holders'].append(twin)
                        row['bars'][1] += 1
                    original = deepcopy(b)
                    # Two later purchases of a second copy are consistent.
                    valid = case in ('clean','other','duplicate') or (case=='lostDuplicate' and key=='1')
                    self.assertEqual(names(m,b)[0], 'B' if valid else None)
                    self.assertEqual(b, original)

    def test_reject_incomplete_inventory_scouting_and_hidden_changes(self):
        for change in ('scouting','gap','blur','recovered','substitute','clash','rank','glove'):
            with self.subTest(change=change):
                m,b,_ = setup()
                row = b['groups']['1']
                rack = row['gear']['holders'][0]
                if change == 'scouting':
                    m['groups'][0]['review']['viewBlocked'] = True
                elif change == 'gap':
                    m['groups'][0]['captureGaps'] = True
                elif change == 'blur':
                    rack['items'][1]['similarity'] = .72
                elif change == 'recovered':
                    rack['items'][0]['recovered'] = True
                elif change == 'substitute':
                    rack['items'][0]['fromResult'] = True
                elif change == 'clash':
                    rack['items'][0]['id'] = 'c'
                elif change == 'rank':
                    row['gear']['points'][1]['badge'] = 3
                else:
                    rack['items'].append(inventory('DA_ThiefsGloves')[0])
                self.assertEqual(names(m,b), [None]*3)

    def test_require_unique_witness_and_preserve_other_names(self):
        m,b,_ = setup()
        b['groups']['3']['gear']['holders'][0]['unitId'] = 'D'
        self.assertIsNone(names(m,b)[0])
        b['groups']['1']['gear']['holders'][0]['unitId'] = 'E'
        self.assertEqual(names(m,b)[0], 'E')
        m,b,_ = setup()
        b['groups']['1']['gear']['points'][1]['suggestions'][0]['basis'] = '외형·장비 후보'
        self.assertIsNone(names(m,b)[0])
        m,b,_ = setup()
        b['groups']['1']['teams'][1].clear()
        self.assertEqual(names(m,b), [None]*3)

    def test_do_not_reuse_an_inferred_holder_as_a_witness(self):
        m,b,_ = setup()
        m['groups'][2]['review']['viewBlocked'] = True
        self.assertEqual(names(m,b), [None, None, 'A'])
        m,b,_ = setup()
        for row in list(b['groups'].values())[1:]:
            for h in row['gear']['holders']:
                h['unitSource'] = '외형 추정'
        self.assertEqual(names(m,b), [None, None, 'A'])

    def test_glove_bridge_uses_position_and_rank_not_rolled_gear(self):
        m,b,r = fixture()
        b['lineupRevision'] = 3
        for i,row in enumerate(b['groups'].values()):
            h = dict(row['gear']['points'][0], items=inventory('DA_ThiefsGloves', str(i), str(i+3)))
            if i != 1:
                h.update(unitId='A', unitSource='시작 마나·명단 대조 추정')
            else:
                row['teams'][0].clear()
            row['gear']['holders'].append(h)
        def read():
            return lr.enrich(m,b,r)['groups']['2']['gear']['holders'][1].get('unitId')
        self.assertEqual(read(), 'A')
        middle = b['groups']['2']
        middle['gear']['points'][0]['badge'] = 3
        self.assertIsNone(read())
        middle['gear']['points'][0]['badge'] = 2
        m['groups'][2]['captureGaps'] = True
        self.assertIsNone(read())
        del m['groups'][2]['captureGaps']
        b['final'] = dict(own=[dict(id='C', items=['DA_ThiefsGloves'])])
        self.assertIsNone(read())
        del b['final']
        middle['gear']['holders'].append(dict(team=0, x=.6, y=.48, items=inventory('DA_ThiefsGloves')))
        self.assertIsNone(read())

    def test_three_item_carry_does_not_cross_a_sale(self):
        m,b,r = fixture()
        b['lineupRevision'] = 3
        for i,row in enumerate(b['groups'].values()):
            h = dict(row['gear']['points'][0], items=inventory('x','y','z'))
            if i != 1:
                h.update(unitId='A')
            row['gear']['holders'].append(h)
        def read():
            return lr.enrich(m,b,r)['groups']['2']['gear']['holders'][1].get('unitId')
        self.assertEqual(read(),'A')
        b['groups']['2']['teams'][0] = [dict(id='C')]
        self.assertIsNone(read())
