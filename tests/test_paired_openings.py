"""Synthetic, offline pairs for cross-round appearance and equipment checks."""
from collections import Counter
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

import body_vision
import enemy_vision
import pose_classifier
import unit_evidence as ue


def sample(index, name=None, fill=.4, items=('a','b'), cast='A'):
    h = dict(team=1, x=.5, y=.24, items=[dict(id=k, similarity=.95) for k in items])
    if name:
        h.update(unitId=name, unitSource='교전 스킬·마나·위치 추정')
    rng = np.random.default_rng(42)
    base = rng.normal(size=(1, enemy_vision.DIM))
    noise = np.random.default_rng(index).normal(size=base.shape)
    pose = body_vision.Body(1, .5, .24, (base + .22 * noise).astype(np.float32))
    return dict(index=index, stage=f'3-{index}', bars=[4,4], _opponents=[pose],
                _readings=[(.5,.24,fill)], gear=dict(capture=1, aspect=2, holders=[h]),
                teams=[[],[dict(id=name, source='교전 스킬 추정')] if name else []],
                _casts=Counter([cast] if cast else []))


def rack(row):
    return row['gear']['holders'][0]


def run(*rows, pause=False, mana=40, links=None):
    roster = {k: dict(stats=dict(range=1, startMana=mana, maxMana=100)) for k in ('A', 'B')}
    with patch.object(pose_classifier, 'paired_prediction', return_value='A'):
        ue.paired_openings(dict(enumerate(rows)), links or {}, roster,
                           {i:r['_casts'] for i,r in enumerate(rows)}, True, lambda: pause)


class PairedOpenings(unittest.TestCase):
    def test_joint_winner_requires_two_supporting_visual_rankings(self):
        def predict(a,b):
            with patch.object(pose_classifier, 'scores_for', side_effect=[
                    (list('ABC'), np.array(v)) for v in (a,b)]):
                return pose_classifier.paired_prediction(None,None,None)
        self.assertEqual(predict([.32,.21,.2], [.23,.14,.26]), 'A')
        for a,b in [([.2,.1,.05],[.2,.31,.01]), ([.35,.25,.12],[.15,.1,.06]),
                    ([.35,.24,.21],[.21,.24,.23]), ([.25,.26,.1],[.25,.1,.26])]:
            self.assertIsNone(predict(a,b))

    def test_positive_pair_keeps_each_rack_and_only_exports_a_local_pointer(self):
        a, b = sample(1), sample(2, fill=.42, items=('a',), cast=None)
        original = deepcopy(rack(b)['items'])
        run(a, b)
        self.assertEqual(rack(b)['items'], original)
        for row, peer in [(a,b), (b,a)]:
            h = rack(row)
            self.assertEqual(h['unitId'], 'A')
            self.assertEqual(h['unitSource'], ue.PAIR_SOURCE)
            other = h['witness']
            self.assertEqual(other['openingMana'], rack(peer)['openingMana'])
            self.assertEqual(other['index'], peer['index'])
            self.assertEqual(other['sharedItems'], 1)
            self.assertEqual(set(other), {'openingMana','sharedItems','stage','capture','index','x','y','aspect'})

    def test_unrelated_or_incomplete_evidence_stays_unassigned(self):
        for change in ('same', 'duplicate', 'ambiguous', 'empty', 'hidden', 'clash', 'noActor',
                       'multiple', 'capacity', 'confirmed', 'emblem', 'gloves', 'paused','occupied','corrupt','repeated'):
            with self.subTest(change=change):
                a,b = sample(1), sample(2)
                if change=='same': b['stage']=a['stage']
                if change=='duplicate': b['_opponents']=a['_opponents']
                if change=='ambiguous': b['_opponents']*=2
                if change=='empty': b['_readings']=[(.5,.24,0)]
                if change=='hidden': b['_readings']=[]
                if change=='clash': rack(b)['items'][0]['id']='x'
                if change=='noActor':
                    a['_casts'].clear()
                    b['_casts'].clear()
                if change=='multiple': a['_casts']['A']=2
                if change=='corrupt': b['_opponents'][0].features[0,0]=np.nan
                if change=='repeated': b['teams'][1]=[dict(id='A'), dict(id='A')]
                if change=='capacity': b['bars'][1]=0
                if change=='confirmed': b['confirmed']=[1]
                if change=='occupied': b['bodyMatches']=[dict(team=1,x=.6,y=.24,id='A')]
                if change in ('emblem','gloves'):
                    for row in (a,b):
                        rack(row)['items'].append(dict(id='a_Emblem' if change=='emblem' else 'DA_ThiefsGloves',similarity=.94))
                run(a,b,pause=change=='paused')
                self.assertNotIn('unitId', rack(a))
                self.assertNotIn('unitId', rack(b))

    def test_one_named_peer_requires_actor_link_and_direct_source(self):
        a, b = sample(1), sample(2, 'A')
        links = {0:[(1, {'B'}, False, 2)]}
        run(a, b)
        self.assertNotIn('unitId', rack(a))
        rack(b)['unitSource']=ue.TRACK_SOURCE
        run(a, b, links=links)
        self.assertNotIn('unitId', rack(a))
        rack(b)['unitSource']=body_vision.SOURCE
        run(a, b, links=links)
        self.assertEqual(rack(a)['unitId'], 'A')

    def test_zero_requires_two_distinct_named_stages_and_a_full_permanent_rack(self):
        for items in [('a','b'),('a','b','c')]:
            a,b,c = [sample(n, 'A' if n>1 else None, 0, items) for n in (1,2,3)]
            run(a, b, mana=0)
            self.assertNotIn('unitId', rack(a))
            c['stage']=b['stage']
            run(a,b,c,mana=0)
            self.assertNotIn('unitId', rack(a))
            c['stage']='4-1'
            run(a,b,c,mana=0)
            self.assertEqual('unitId' in rack(a), len(items)==3)
            self.assertEqual('secondWitness' in rack(a), len(items)==3)

    def test_unidentified_racks_can_offer_local_crops_without_assigning_names(self):
        a,b = sample(1, fill=0), sample(2, fill=0)
        run(a,b,mana=0)
        for row,peer in ((a,b),(b,a)):
            self.assertEqual(row['teams'],[[],[]])
            h=rack(row)
            self.assertNotIn('unitId',h)
            self.assertNotIn('witness',h)
            self.assertEqual(h['comparison'],dict(ue.witness_point(peer,rack(peer)),sharedItems=2,
                                                  openingMana=0,currentMana=0))

    def test_recognized_peer_can_show_a_crop_but_cannot_export_an_identity(self):
        a,b = sample(1,fill=0), sample(2,'A',fill=0)
        run(a,b,mana=0)
        self.assertEqual(rack(a)['comparison'],dict(ue.witness_point(b,rack(b)),sharedItems=2,
                                                   openingMana=0,currentMana=0))
        self.assertNotIn('unitId',rack(a))
        self.assertNotIn('comparison',rack(b))
        self.assertEqual(a['teams'],[[],[]])

    def test_single_item_preview_requires_shared_actor_and_position(self):
        links = {0:[(1, {'A'}, False, 1)]}
        for mode in ('match','shift','noLink','noActor','copy','clash','ambiguous','sameStage','pause'):
            with self.subTest(mode=mode):
                a,b = (sample(n,fill=0,items=('a',)) for n in (1,2))
                if mode=='shift':
                    rack(b)['x']=.6
                    b['_readings']=[(.6,.24,0)]
                    b['_opponents']=[body_vision.Body(1,.6,.24,b['_opponents'][0].features)]
                if mode=='copy': b['_opponents']=a['_opponents']
                if mode=='clash': b['_readings']=[(.5,.24,.3)]
                if mode=='ambiguous': b['gear']['holders'].append(deepcopy(rack(b)))
                if mode=='sameStage': b['stage']=a['stage']
                run(a,b,mana=0,pause=mode=='pause',links={} if mode=='noLink' else
                    {0:[(1,set(),True,2)]} if mode=='noActor' else links)
                self.assertEqual('comparison' in rack(a),mode=='match')
                self.assertNotIn('unitId',rack(a))

class RearCaster(unittest.TestCase):
    def setUp(self):
        self.roster={'A':dict(stats=dict(range=4,startMana=0,maxMana=40)),
                     'B':dict(stats=dict(range=1,startMana=20,maxMana=60))}
        self.row=sample(1,fill=0)
        self.row['teams'][1]=[dict(id=k,source='교전 스킬 추정') for k in 'AB']
        self.row['_casts']=Counter('AB')
        self.row['_readings']=[(.5,.1,0),(.38,.22,.33),(.55,.23,0),(.62,.26,None)]
        rack(self.row)['y']=.1
        self.row['_opponents']=[body_vision.Body(1,.5,.1,self.row['_opponents'][0].features)]
        later=body_vision.Body(1,.5,.11,sample(2)['_opponents'][0].features)
        self.row['_uncovered']=('opening-alt',[later])

    def identify(self, row, prediction=('B',.23,.02)):
        before=deepcopy(row['teams'])
        with patch.object(pose_classifier, 'predict', return_value=prediction):
            ue.paired_openings({1:row},{},self.roster,{1:row['_casts']},True,lambda:False)
        self.assertEqual(row['teams'],before)
        return rack(row)

    def test_matching_post_banner_view_confirms_position_not_gear_or_name_transfer(self):
        self.roster['A']['stats']['maxMana']=3
        row=self.row
        old=deepcopy(rack(row))
        result=self.identify(row)
        self.assertEqual(result,dict(old,unitId='A',unitSource=ue.REAR_SOURCE,openingMana=0,
                         rearCheck=dict(bars=1,followup=dict(frame='opening-alt',x=.5,y=.11,aspect=2))))

    def test_without_later_view_require_a_distinct_positive_gauge_and_two_completed_items(self):
        del self.row['_uncovered']
        self.assertNotIn('unitId',self.identify(deepcopy(self.row)))
        self.row['_readings'][1]=(.38,.12,.33)
        bad=deepcopy(self.row)
        rack(bad)['items'][0]['id']='DA_Component_ChainVest'
        self.assertNotIn('unitId',self.identify(bad))
        self.assertNotIn('unitId',self.identify(deepcopy(self.row),('B',.4,.15)))
        result=self.identify(self.row)
        self.assertEqual(result['unitId'],'A')
        self.assertEqual(result['rearCheck'],dict(bars=2))

    def test_ambiguous_rosters_frames_and_bar_readings_never_bind_a_name(self):
        for case in ('copy','moved','unrelated','corrupt','extra','slot','hidden','zero','partial',
                     'duplicate','unknown','missing','own','weak','notCast','otherName','item','alreadyUsed'):
            with self.subTest(case=case):
                r=deepcopy(self.row)
                later=r['_uncovered'][1]
                if case=='copy': later[0]=r['_opponents'][0]
                if case=='moved': later[0]=body_vision.Body(1,.7,.1,later[0].features)
                if case=='unrelated': later[0].features[:]*=-1
                if case=='corrupt': later[0].features[0,0]=np.nan
                if case=='extra': later.append(later[0])
                if case=='slot': r['_uncovered']=('last',later)
                if case in ('hidden','zero'): r['_readings'][1]=(.35,.12,None if case=='hidden' else 0)
                if case=='partial': r['_readings'].pop()
                if case=='duplicate': r['_casts']['A']=2
                if case=='unknown': r['_casts']['Z']=1
                if case=='missing': r['_casts'].pop('B')
                if case=='own': r['teams'][0].append(dict(id='A'))
                if case=='weak': rack(r)['items'][0]['similarity']=.78
                if case=='notCast': r['teams'][1][0]['source']='기물 외형 추정'
                if case=='otherName': r['teams'][1].append(dict(id='A'))
                if case=='item': rack(r)['items'].pop()
                if case=='alreadyUsed': r['bodyMatches']=[dict(team=1,id='A',x=.35,y=.2)]
                self.assertNotIn('unitId',self.identify(r))
        for key, value in [('startMana',10),('range',3),('maxMana',0)]:
            with patch.dict(self.roster['A']['stats'],{key:value}):
                self.assertNotIn('unitId',self.identify(deepcopy(self.row)))
        with patch.dict(self.roster['B']['stats'],{'range':4}):
            self.assertNotIn('unitId',self.identify(deepcopy(self.row)))

class SharedCasterHints(unittest.TestCase):
    def setUp(self):
        self.roster = {k: dict(stats=dict(range=1, startMana=0, maxMana=40)) for k in 'ABC'}
        self.a, self.b = (sample(n, fill=0, items=('a',)) for n in (1, 2))
        for row in (self.a, self.b):
            row['teams'][1] = [dict(id='A', source='교전 스킬 추정')]
            row['gear']['points'] = [dict(team=1, x=.5, y=.24)]
        self.links = {0: [(1, {'A'}, False, 1)], 1: [(0, {'A'}, False, 1)]}
        run(self.a, self.b, links=self.links, mana=0)
        self.links.pop(1)
        self.assertIn('comparison', rack(self.a))

    def hints(self, paused=False):
        groups = {'a': self.a, 'b': self.b}
        ue.shared_caster_hints(groups, self.links, {k: r['_casts'] for k, r in groups.items()},
                               self.roster, lambda: paused)
        return self.a['gear']['points'][0].get('suggestions', [])

    def test_same_caster_only_adds_a_review_choice_and_never_a_wearer(self):
        before = deepcopy(self.a['gear'])
        original = deepcopy(self.a['teams'])
        expected = [dict(id='A', basis='공통 스킬·장비', peer=2)]
        self.assertEqual(self.hints(), expected)
        self.assertEqual(self.hints(), expected)
        self.a['gear']['points'][0].pop('suggestions')
        self.assertEqual(self.a['gear'], before)
        self.assertEqual(self.a['teams'], original)
        self.assertNotIn('unitId', rack(self.b))
        self.assertNotIn('suggestions', self.b['gear']['points'][0])

    def test_shared_cast_is_not_a_team_label(self):
        for change in ('own', 'repeated', 'indirect', 'occupied', 'peerNamed', 'otherSpell',
                       'differentMana', 'ambiguous', 'duplicatePoint', 'wrongSpot', 'oneWay', 'noLink', 'paused'):
            with self.subTest(change=change):
                self.setUp()
                if change == 'own': self.b['teams'][0].append(dict(id='A'))
                if change == 'repeated': self.a['_casts']['A'] += 1
                if change == 'indirect': self.b['teams'][1][0]['source'] = ue.TRACK_SOURCE
                if change == 'occupied': self.b['positionMatches'] = [dict(id='A', team=1)]
                if change == 'peerNamed': rack(self.b)['unitId'] = 'B'
                if change == 'otherSpell': self.b['_casts'].clear()
                if change == 'differentMana': self.roster['A']['stats']['startMana'] = 20
                if change == 'ambiguous':
                    self.links[0][0][1].add('B')
                    for row in (self.a, self.b):
                        row['_casts']['B'] = 1
                        row['teams'][1].append(dict(id='B', source='교전 스킬 추정'))
                if change == 'duplicatePoint': self.a['gear']['points'] *= 2
                if change == 'wrongSpot': rack(self.b)['comparison']['x'] = .65
                if change == 'oneWay': rack(self.b).pop('comparison')
                if change == 'noLink': self.links.clear()
                self.assertEqual(self.hints(paused=change == 'paused'), [])

    def test_preserves_existing_visual_candidates_and_limit(self):
        point = self.a['gear']['points'][0]
        for ids in ('BCA', 'BCD', 'A'):
            original = [dict(id=k, basis='마나·외형') for k in ids]
            point['suggestions'] = deepcopy(original)
            self.assertEqual(self.hints(), original)
        point['suggestions'] = [dict(id='C', basis='명단·마나')]
        self.assertEqual([v['id'] for v in self.hints()], ['C'])

    def test_owned_mirror_requires_independent_cast_records(self):
        self.a['teams'][0].append(dict(id='A', source='특성·보유 기록'))
        self.assertFalse(self.hints())
        self.a['teams'][0][0]['source'] = '스킬·보유 기록'
        self.assertEqual(self.hints()[0]['id'], 'A')
        self.assertNotIn('unitId', rack(self.a))

    def test_two_equally_unresolved_locations_cannot_claim_the_same_cast(self):
        for row in (self.a, self.b):
            second = deepcopy(rack(row))
            second['x'] = second['comparison']['x'] = .65
            row['gear']['holders'].append(second)
            row['gear']['points'].append(dict(team=1, x=.65, y=.24))
        self.assertFalse(self.hints())
        self.assertNotIn('suggestions', self.a['gear']['points'][1])
