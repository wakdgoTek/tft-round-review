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
