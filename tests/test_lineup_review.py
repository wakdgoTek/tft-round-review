from copy import deepcopy
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np

import appearance_study
import lineup_review as lr


def fixture():
    match = dict(ended=True, inMemory=True, patch='19.2', groups=[])
    result = dict(groups={}, patch='19.2', version='1.2.3')
    for i in (1,2,3):
        slots=['both-bars','opening','opening-alt']
        views=[dict(number=n, view='내 실제 교전') for n in (1,2,3)]
        g=dict(index=i, stage=f'3-{i}', reviewFrames=slots, frames=slots, frameTimes=dict(zip(slots,(1,3,5))),
               review=dict(perspectives=views,factors=[dict(captureNumber=1)]))
        match['groups'].append(g)
        p=dict(team=0,x=.4,y=.49,badge=2)
        q=dict(team=1,x=.4,y=.11)
        rack=dict(q,items=[dict(id=k,similarity=.9) for k in ('a','b')])
        gear=dict(aspect=2,capture=1,holders=[rack],points=[p,q])
        result['groups'][str(i)]=dict(index=i,stage=g['stage'],gear=gear,bars=[1,1],
            teams=[[dict(id='A',stars=2)],[dict(id='B')]],bodyMatches=[] if i==2 else [dict(p,id='A')])
    roster={k:dict(id=k,stats=dict(range=4)) for k in 'ABC'}
    return match,result,roster


class Lineups(unittest.TestCase):
    def test_study_rejects_conflicting_or_unverified_opening_sources(self):
        m,b,r=fixture()
        original=b['groups']['2']
        original['_opponents']=[SimpleNamespace(side=1,x=.4,y=.11,features=np.full((35,1287),14,np.int8))]
        original['gear']['holders'][0].update(unitId='B',unitSource='결과 장비 대조')
        def sample(groups,row=original):
            return appearance_study.select(dict(m,groups=groups),{'2':row},
                dict(units=list(r.values())),lambda:False)
        g=m['groups'][1]
        self.assertEqual(len(sample([g])),1)
        for case in ([g,dict(g,index=4)], [g,dict(g,index=4,review=None)],
                     [g,dict(g,stage='3-5')], [dict(g,reviewFailed=True)]):
            with self.subTest(case=case):
                self.assertEqual(sample(case),[])
        self.assertEqual(sample([g],dict(original,index=1)),[])
        altered=deepcopy(original)
        altered['gear']['holders'][0]['items'][1]['fromResult']=True
        self.assertEqual(sample([g],altered),[])

    def _rematch_fixture(self):
        m,b,r=fixture()
        for i,row in b['groups'].items():
            gear=row['gear']
            p=dict(team=1,x=.61,y=.12)
            gear['points'].append(p)
            gear['holders'].append(dict(p,unitId='C',items=[
                dict(id=k,similarity=.91) for k in 'xyz']))
            row['bars'][1]=2
            if i!='1':
                gear['holders'][0].update(unitId='B',unitSource='기물 외형 추정')
                gear['holders'][0]['items'].append(dict(id='c',similarity=.9))
        return m,b,r

    def test_banner_is_not_an_independent_wearer_or_carry_observation(self):
        from unit_evidence import mark_banner
        direct = '교전 장비·결과 대조'
        for source in ('기물 외형 추정', direct):
            for hidden in ((), (1,), (2,), (3,), (2,3)):
                with self.subTest(source=source, hidden=hidden):
                    m, b, r = self._rematch_fixture()
                    b['lineupRevision'] = 2
                    for i in (1,2,3):
                        gear = b['groups'][str(i)]['gear']
                        gear['points'][1]['x'] = gear['holders'][0]['x'] = .41
                        if i > 1:
                            gear['holders'][0]['unitSource'] = source if i == 2 else direct
                        mark_banner(gear['points'], i in hidden, gear['aspect'])
                    out = lr.enrich(m,b,r,defer=True)['groups']['1']['gear']['holders'][0]
                    self.assertEqual(out.get('unitId'), None if 2 in hidden and source != direct else 'B')
        m, b, r = self._rematch_fixture()
        b['lineupRevision'] = 2
        b['groups']['3']['gear']['holders'][0]['unitSource'] = direct
        anchor = b['groups']['2']['gear']['holders'][1]
        anchor.update(bannerOverlap=True, unitSource='기물 외형 추정')
        for source, expected in [('기물 외형 추정', None), (direct, 'B')]:
            anchor['unitSource'] = source
            out = lr.enrich(m,b,r,defer=True)['groups']['1']['gear']['holders'][0]
            self.assertEqual(out.get('unitId'), expected)

    def test_rematch_requires_two_other_fights_and_independent_owner(self):
        m,b,r=self._rematch_fixture()
        b['lineupRevision']=2
        def resolve():
            return lr.enrich(m,b,r)['groups']['1']['gear']['holders'][0].get('unitId')
        self.assertIsNone(resolve())
        third=b['groups']['3']['gear']['holders']
        third[0]['unitSource']='교전 장비·결과 대조'
        self.assertEqual(resolve(),'B')
        self.assertNotIn('unitId',b['groups']['1']['gear']['holders'][0])
        third[0]['unitId']='A'
        self.assertIsNone(resolve())
        third[0]['unitId']='B'
        third[1]['items'][0]['recovered']=True
        self.assertIsNone(resolve())
        third[1]['items'][0].pop('recovered')
        m['groups'][1]['review']['perspectives'][0]['view']='정찰'
        self.assertIsNone(resolve())
        m['groups'][1]['review']['perspectives'][0]['view']='내 실제 교전'
        for row in b['groups'].values():
            row['gear']['holders'][0]['items']=[dict(id='token_Emblem',similarity=.9)]
            row['gear']['points'][1]['badge']=2
        self.assertEqual(resolve(),'B')
        b['groups']['2']['gear']['points'][1]['badge']=1
        self.assertIsNone(resolve())

    def _check_rematch_owner(self, stage, change, expected):
        m,b,r = self._rematch_fixture()
        b['lineupRevision'] = 2
        b['dictionary'] = dict(roster=dict(units=list(r.values()), patchAtSync='19.2', dataVersion='1.2.3'))
        b['groups']['3']['gear']['holders'][0]['unitSource'] = '교전 장비·결과 대조'
        change(b['groups'][stage]['gear'])
        original = deepcopy((m,b))
        for review, revision in ((lr.enrich(m,b,r,defer=True), 3), (lr.archived(m,b), lr.REVISION)):
            self.assertEqual(review['lineupRevision'], revision)
            first = review['groups']['1']
            self.assertEqual(first['gear']['holders'][0].get('unitId'), expected)
            self.assertEqual([v['id'] for v in first['bodyMatches'] if v['team']==1],
                             [expected] if expected else [])
            for key in ('2','3'):
                self.assertEqual(review['groups'][key]['gear']['holders'][0],
                                 original[1]['groups'][key]['gear']['holders'][0])
        self.assertEqual((m,b), original)

    def test_rematch_requires_unique_anchor_and_earlier_build_in_each_fight(self):
        for stage in ('1','2','3'):
            # The wearer gains 'c' later. A second 'ab' still contests that earlier pair.
            for build in ('ba','zyx'):
                for case in ('unplaced','recovered','weak','result','otherTeam','otherFrame','partial'):
                    with self.subTest(stage=stage, build=build, case=case):
                        def change(gear):
                            p = dict(team=0 if case=='otherTeam' else 1, x=.74, y=.14)
                            rack = dict(p, items=[dict(id=k,similarity=.9) for k in build])
                            gear['holders'].append(rack)
                            if case == 'otherFrame':
                                rack['capture'] = 2
                            elif case == 'partial':
                                rack['items'].pop()
                            elif case in ('recovered','weak','result'):
                                gear['points'].append(p)
                                rack['items'][0].update({'recovered':dict(recovered=True),
                                                         'weak':dict(similarity=.6),
                                                         'result':dict(fromResult=True)}[case])
                        clean = case in ('otherTeam','otherFrame','partial')
                        self._check_rematch_owner(stage, change, 'B' if clean else None)

    def test_rematch_needs_direct_opening_icons_on_owner_and_anchor(self):
        for stage in ('1','2','3'):
            for index in (0,1):
                for flags in (dict(capture=1), dict(capture=2), dict(later=True)):
                    with self.subTest(stage=stage, index=index, flags=flags):
                        def change(gear):
                            gear['holders'][index]['items'][0].update(flags)
                        self._check_rematch_owner(stage, change, 'B' if flags.get('capture')==1 else None)

    def test_rematch_uses_only_opening_parts_on_both_ends(self):
        for index in (1, 3):
            for part in ('rack','point','anchor','bodyMatches','positionMatches'):
                for flags,valid in [({},True), (dict(capture=1,opening=True),True),
                                    (dict(capture=2),False), (dict(capture=3),False), (dict(capture=True),False),
                                    (dict(later=True),False), (dict(opening=False),False)]:
                    with self.subTest(index=index,part=part,flags=flags):
                        m,b,r=self._rematch_fixture()
                        b['lineupRevision']=2
                        b['dictionary']=dict(roster=dict(units=list(r.values()),patchAtSync='19.2',dataVersion='1.2.3'))
                        b['groups']['3']['gear']['holders'][0]['unitSource']='교전 장비·결과 대조'
                        # The first two frames verify the opening. The last is scouting.
                        m['groups'][index-1]['review']['perspectives'][2]['view']='정찰'
                        row=b['groups'][str(index)]
                        gear=row['gear']
                        if part in ('bodyMatches','positionMatches'):
                            anchor=gear['holders'][1]
                            row.setdefault(part,[]).append(dict(team=1,x=anchor['x'],y=anchor['y'],
                                                              id=anchor.pop('unitId'),**flags))
                        else:
                            source={'rack':gear['holders'][0],'point':gear['points'][1],
                                    'anchor':gear['holders'][1]}[part]
                            source.update(flags)
                        original=deepcopy((m,b))
                        expected=[v['id'] for v in b['groups']['1']['bodyMatches'] if v['team']==1]
                        if valid:
                            expected.append('B')
                        for review in (lr.enrich(m,b,r,defer=True),lr.archived(m,b)):
                            result=review['groups']['1']
                            self.assertEqual(result['gear']['holders'][0].get('unitId'),'B' if valid else None)
                            self.assertEqual([v['id'] for v in result['bodyMatches'] if v['team']==1],expected)
                        self.assertEqual((m,b),original)

    def test_rematch_keeps_unrelated_fights_and_rejects_conflicting_witnesses(self):
        reason='재대결 동료 장비·착용 위치 추정'
        for case,tail,linked in [('repeat',('3-5','3-5'),True),('reverse',('3-6','3-5'),True),
                                 ('failed repeat',('3-3',),False),('duplicate index',('3-5','3-6'),False)]:
            with self.subTest(case=case):
                m,b,r=self._rematch_fixture()
                b['groups']['3']['gear']['holders'][0]['unitSource']='교전 장비·결과 대조'
                b['dictionary']=dict(roster=dict(units=list(r.values()),patchAtSync='19.2',dataVersion='1.2.3'))
                for i,stage in enumerate(tail,4):
                    if case=='failed repeat':
                        # No board was read, but the timeline still disputes witness 3.
                        m['groups'].append(dict(index=i,stage=stage,reviewFailed=True))
                        continue
                    index=4 if case=='duplicate index' else i
                    m['groups'].append(dict(deepcopy(m['groups'][0]),index=index,stage=stage))
                    b['groups'][str(index)]=dict(deepcopy(b['groups']['1']),index=index,stage=stage)
                original=deepcopy((m,b))
                for result in (lr.enrich(m,b,r,defer=True),lr.archived(m,b)):
                    if case=='duplicate index':
                        self.assertIs(result,b)
                    row=result['groups']['1']
                    holder=row['gear']['holders'][0]
                    self.assertEqual(holder.get('unitId'),'B' if linked else None)
                    self.assertEqual(holder.get('unitSource'),reason if linked else None)
                    self.assertEqual([v for v in row['bodyMatches'] if v['team']==1],
                                     [dict(team=1,id='B',x=.4,y=.11,source=reason,equipped=True)] if linked else [])
                    # Excluding a witness must leave its own observation intact.
                    self.assertEqual(result['groups']['3']['gear']['holders'][0],
                                     b['groups']['3']['gear']['holders'][0])
                    for key in b['groups'].keys()-{'1','2','3'}:
                        self.assertEqual(result['groups'][key],b['groups'][key])
                    self.assertEqual((m,b),original)

    def test_upgrade_old_archive_once_and_respect_camera_cuts(self):
        m,b,r=fixture()
        b.update(lineupRevision=1,dictionary=dict(roster=dict(
            units=list(r.values()),patchAtSync='19.2',dataVersion='1.2.3')))
        b['groups']['2']['teams'][0]=[]
        r['A']['traits']=['one','two']
        row=b['groups']['2']
        row['traits']={'one':1,'two':1}
        original=deepcopy(b)
        res=lr.archived(m,b)
        self.assertEqual(res['lineupRevision'],lr.REVISION)
        self.assertEqual(res['groups']['2']['bodyMatches'][0]['id'],'A')
        self.assertEqual(original,b)
        self.assertIs(lr.archived(m,res),res)
        m['groups'][0]['review']['viewBlocked']=True
        self.assertFalse(lr.archived(m,b)['groups']['2']['bodyMatches'])
        m['groups'][0]['review']['viewBlocked']=False
        row['traits'].pop('two')
        self.assertFalse(lr.archived(m,b)['groups']['2']['bodyMatches'])

    def test_three_item_comparison_requires_two_unedited_opening_strips(self):
        for side in ('1','2'):
            for field,flags,valid in (
                ('item',dict(capture=1),True),
                ('item',dict(fromResult=True),False),
                ('item',dict(recovered=True),False),
                ('item',dict(similarity=.75),False),
                ('item',dict(later=True),False),
                ('item',dict(capture=2),False),
                ('holder',dict(manualGear=True),False),
                ('holder',dict(gearConfirmed=True),False),
                ('holder',dict(manualName=True),False)):
                with self.subTest(side=side,field=field,flags=flags):
                    m,b,r=fixture()
                    b['dictionary']=dict(roster=dict(units=list(r.values()),patchAtSync='19.2',dataVersion='1.2.3'))
                    racks={key:b['groups'][key]['gear']['holders'][0] for key in ('1','2')}
                    for h in racks.values():
                        h['items'].append(dict(id='c',similarity=.95))
                    racks['1']['comparison']=dict(index=2,stage='3-2',capture=1,x=.4,y=.11,sharedItems=3)
                    racks['2'].update(unitId='B',unitSource='교전 장비·결과 대조')
                    h=racks[side]
                    (h if field=='holder' else h['items'][2]).update(flags)
                    original=deepcopy(b)
                    for out in (lr.enrich(m,b,r,defer=True),lr.archived(m,b)):
                        first=out['groups']['1']['gear']['holders'][0]
                        self.assertEqual(first.get('unitId'),'B' if valid else None)
                        self.assertEqual(first['items'],racks['1']['items'])
                        self.assertEqual(out['groups']['2']['gear']['holders'][0],racks['2'])
                    self.assertEqual(b,original)

    def test_rival_requires_shared_spells_unique_gear_and_location(self):
        m,b,r=fixture()
        b['lineupRevision']=1
        for row in b['groups'].values():
            row['teams'][1]=[dict(id=u,source='교전 스킬 추정') for u in 'ABC']
        ref=b['groups']['3']['gear']['holders'][0]
        ref.update(unitId='B')
        ref['items'].append(dict(id='c',similarity=.91))
        target=b['groups']['1']['gear']['holders'][0]
        def identify():
            return lr.enrich(m,b,r)['groups']['1']['gear']['holders'][0].get('unitId')
        self.assertEqual(identify(),'B')
        self.assertNotIn('unitId',target)
        target['items'][0]['recovered']=True
        self.assertIsNone(identify())
        target['items'][0].pop('recovered')
        ref['items'][1]['id']='d'
        self.assertIsNone(identify())
        ref['items'][1]['id']='b'
        b['groups']['1']['teams'][1]=[dict(id='C',source='교전 스킬 추정')]
        self.assertIsNone(identify())

    def test_delayed_owner_requires_two_anchors_and_no_scouting(self):
        m,b,r=fixture()
        b['lineupRevision']=1
        row=b['groups']['2']
        gear=row['gear']
        gear['holders'][0]['x']=gear['points'][1]['x']=.33
        row['bodyMatches']=[dict(team=1,id='B',x=.33,y=.11,frame='opening',similarity=.80)]
        def resolved():
            return lr.enrich(m,b,r)['groups']['2']
        for name,x in [('A',.55),('C',.65)]:
            p=dict(team=1,x=x,y=.2)
            gear['points'].append(p)
            gear['holders'].append(dict(p,unitId=name,unitSource='결과 장비 대조',
                items=[dict(id=name+k,similarity=.9) for k in '12']))
            row['bars'][1]+=1
            if name=='A':
                self.assertNotIn('unitId',resolved()['gear']['holders'][0])
        result=resolved()
        self.assertEqual(result['gear']['holders'][0]['unitId'],'B')
        self.assertTrue(result['bodyMatches'][0]['equipped'])
        gear['holders'][-1]['later']=True
        self.assertNotIn('unitId',resolved()['gear']['holders'][0])
        gear['holders'][-1].pop('later')
        m['groups'][1]['viewBreaks']=[2]
        self.assertNotIn('unitId',resolved()['gear']['holders'][0])

    def test_last_owner_requires_continuity_and_a_second_wearer(self):
        m,b,r=fixture()
        b['lineupRevision']=1
        b['final']=dict(own=[dict(id='A',items=list('abc')),dict(id='C',items=list('de'))])
        for row in list(b['groups'].values())[1:]:
            row['bodyMatches']=[]
            p=dict(team=0,x=.55,y=.50)
            row['gear']['points'].append(p)
            row['bars'][0]=2
            for mark,items in [(row['gear']['points'][0],'abc'),(p,'de')]:
                row['gear']['holders'].append(dict(mark,items=[dict(id=x,similarity=.9) for x in items]))
        def owner():
            return lr.enrich(m,b,r)['groups']['3']['gear']['holders'][1].get('unitId')
        self.assertIsNone(owner())
        b['groups']['3']['gear']['holders'][2]['unitId']='C'
        self.assertEqual(owner(),'A')
        b['groups']['2']['gear']['holders'][1]['items'][0]['id']='x'
        self.assertIsNone(owner())

    def test_immutable_archive_replay_and_camera_guard(self):
        m,b,r=fixture()
        b['dictionary']=dict(roster=dict(units=list(r.values()),patchAtSync='19.2',dataVersion='1.2.3'))
        before=deepcopy(b)
        after=lr.archived(m,b)
        self.assertEqual(after['groups']['2']['bodyMatches'][0]['id'],'A')
        self.assertEqual(b,before)
        self.assertIs(lr.archived(m,after),after)
        self.assertIs(lr.archived(dict(m,patch='19.3'),b),b)
        m['groups'][1]['review']['perspectives'][0]['view']='정찰'
        self.assertFalse(lr.enrich(m,b,r)['groups']['2']['bodyMatches'])
        self.assertIs(lr.enrich(m,b,r,lambda: True),b)

    def test_rejects_duplicate_stage_and_malformed_inputs(self):
        m,b,r=fixture()
        m['groups'][1]['stage']=b['groups']['2']['stage']='3-1'
        self.assertIs(lr.enrich(m,b,r),b)
        m,b,r=fixture()
        del b['groups']['2']['gear']['points']
        self.assertIs(lr.enrich(m,b,r),b)

    def test_conflicting_rows_are_neither_appearance_anchors_nor_targets(self):
        m,b,r=fixture()
        m['groups'].append(dict(index=4,stage='3-3',reviewFailed=True))
        before=deepcopy(b)
        textures={k:[object()] for k in b['groups']}
        with patch('appearance_bank.complete') as complete:
            result=lr.enrich(m,b,r,defer=True,observations=(textures,{}, {}, {}))
        complete.assert_called_once()
        records,filtered=complete.call_args.args[:2]
        self.assertEqual(set(filtered),{'1','2'})
        self.assertEqual(set(records['groups']),{'1','2'})
        self.assertIs(filtered['1'],textures['1'])
        self.assertIsNot(records['groups']['1'],b['groups']['1'])
        self.assertEqual(result['groups']['3'],before['groups']['3'])
        self.assertEqual(b,before)

    def test_empty_hud_flicker_cannot_hide_a_later_verified_ally_neighbor(self):
        for case in ('empty','failed','scouted','stored','gear'):
            with self.subTest(case=case):
                m,b,r=fixture()
                base=m['groups']
                for i,g in enumerate(base,4):
                    g['index']=i
                b['groups']={str(i):dict(row,index=i) for i,row in enumerate(b['groups'].values(),4)}
                early=dict(index=2,stage='3-3',frames=['first','last'],reviewFrames=['first','last'],
                           review=dict(analysisProvider='local',state=dict(stage='3-3'),verdict='판단 보류',factors=[],
                                       perspectives=[dict(number=n,view='판별 불가') for n in (1,2)]))
                m['groups']=[dict(index=1,stage='2-6'),early,dict(index=3,stage=None),*base]
                if case=='failed':
                    early['reviewFailed']=True
                if case=='scouted':
                    early['review']['perspectives'][0]['view']='정찰'
                if case=='stored':
                    b['groups']['2']=dict(b['groups']['6'],index=2)
                if case=='gear':
                    early['review']['gear']=dict(holders=[{}])
                with patch('appearance_bank.complete') as complete:
                    lr.enrich(m,b,r,defer=True,observations=({k:[object()] for k in b['groups']},{},{},{}))
                keys=set(complete.call_args.args[1]) if complete.called else set()
                self.assertNotIn('2',keys)
                self.assertEqual('6' in keys,case=='empty')

    def test_short_failed_combat_cannot_supply_final_inventory(self):
        m,b,r=fixture()
        b['final']=dict(own=[dict(id='A',items=[])])
        tail=dict(index=4,frames=['first','last'],frameTimes={'first':0,'last':5})
        for flags,expected in [({},True),({'stage':'3-5'},False),
                               ({'reviewFailed':True},False),({'captureUnavailable':True},False)]:
            with self.subTest(flags=flags),patch.object(lr,'corroborate',return_value=True) as check:
                lr.enrich(dict(m,groups=m['groups']+[dict(tail,**flags)]),b,r,defer=True)
                self.assertEqual(check.call_args.args[2], b['final'] if expected else {})

    def test_conflict_does_not_create_new_ally_neighbors_or_discard_the_original_board(self):
        m,b,r=fixture()
        m['groups'].insert(2,dict(index=3,stage='3-2',reviewFailed=True))
        m['groups'][-1]['index']=4
        b['groups']['4']=dict(b['groups'].pop('3'),index=4)
        result=lr.enrich(m,b,r)
        self.assertEqual(result['groups']['2'],b['groups']['2'])
        self.assertFalse(result['groups']['2']['bodyMatches'])
        self.assertEqual(set(result['groups']),{'1','2','4'})

    def test_confirmed_final_only_and_duplicate_equipment(self):
        m,b,r=fixture()
        for row in b['groups'].values():
            row['confirmed']=[1]
            row['gear']['holders'][0].update(unitId='B')
        b['final']=dict(opponent=[dict(id='B',items=['a','b','a'])])
        def items(k):
            return lr.enrich(m,b,r)['groups'][k]['gear']['holders'][0]['items']
        self.assertTrue(items('3')[-1]['fromResult'])
        self.assertEqual([v['id'] for v in items('3')],['a','b','a'])
        self.assertEqual(len(items('2')),2)
        b['groups']['3']['gear']['holders'][0]['opening']=False
        self.assertEqual(len(items('3')),2)
        b['groups']['3']['gear']['holders'][0].pop('opening')
        b['final']['opponent'][0]['items'][-1]=next(iter(lr.GLOVES))
        self.assertEqual(len(items('3')),2)

    def test_later_pose_requires_stable_team_and_items(self):
        m,b,r=fixture()
        row=b['groups']['2']
        row['bodyMatches']=[dict(team=1,x=.4,y=.11,id='B',frame='opening',similarity=.8)]
        ally=dict(team=1,x=.6,y=.2,unitId='C',items=[dict(id=k,similarity=.9) for k in ('d','e')],
                  unitSource='결과 장비 대조')
        row['gear']['holders'].append(ally)
        row['gear']['points'].append(dict(team=1,x=.6,y=.2))
        row['bars'][1]=2
        boards=[[dict(id='B',items=['a','b','c']),dict(id='C',items=['d','e'])]]
        def result():
            return lr.enrich(m,b,r,boards=boards)['groups']['2']['gear']['holders'][0].get('unitId')
        self.assertEqual(result(),'B')
        # A reconstructed third icon cannot prove a full rack, but a later
        # pose and two direct items with an independent ally can still agree.
        target=row['gear']['holders'][0]
        target['items'].append(dict(id='c',similarity=.91,recovered=True))
        self.assertEqual(result(),'B')
        target['items'].pop()
        ally['capture']=2
        self.assertIsNone(result())
        ally.pop('capture')
        ally['unitSource']='기물 외형 추정'
        self.assertIsNone(result())
        ally['unitSource']='결과 장비 대조'
        m['groups'][1]['viewBreaks']=[2]
        self.assertIsNone(result())

    def test_research_rejects_guesses_and_non_live_matches(self):
        m,b,r=fixture()
        row=b['groups']['2']
        row['_opponents']=[SimpleNamespace(side=1,x=.4,y=.11,features=np.full((35,1287),14,np.int8))]
        h=row['gear']['holders'][0]
        h.update(unitId='B',unitSource='기물 외형 추정')
        def research():
            return appearance_study.select(m,b['groups'],dict(units=list(r.values())),lambda:False)
        self.assertFalse(research())
        h['unitSource']='결과 장비 대조'
        self.assertEqual(research()[0][:3],[1,'B',1])
        m['inMemory']=False
        self.assertFalse(research())
