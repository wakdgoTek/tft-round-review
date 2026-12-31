import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np
from PIL import Image

import local_parts as lp
from train_local_parts import fit


class PartRecognition(unittest.TestCase):
    def test_hidden_wearer_does_not_teach_another_round_even_on_legacy_boards(self):
        for case in ('clear', 'point', 'rack', 'legacy'):
            with self.subTest(case=case):
                p=dict(team=1,x=.5,y=.1)
                rack=dict(p,items=[dict(id='item')],unitId='a')
                ref=dict(gear=dict(aspect=2,holders=[rack],points=[p]),_scene=True)
                if case=='point': p['bannerOverlap']=True
                if case=='rack': rack['bannerOverlap']=True
                if case=='legacy': ref['gear'].pop('points')
                lp.collect(ref,Image.new('RGB',(1600,800)),[[],[(800,80)]],case=='legacy')
                query=dict(team=1,x=.4,y=.1,items=[dict(id='item')])
                row=dict(gear=dict(aspect=2,holders=[query]),teams=[[],[]],_parts=[(.4,.1,None)])
                bank=lp.Bank(['a','b'],None,None,None,None)
                with patch.object(lp,'load',return_value=bank), \
                     patch.object(lp,'encode',return_value=(np.ones(1),np.ones(1),np.ones(81))), \
                     patch.object(lp,'compare',side_effect=[[1.3,.1],[1.4]]):
                    lp.complete({'1':ref,'2':row},{},dict(a={},b={}),lambda:False)
                self.assertEqual(query.get('unitId'), 'a' if case=='clear' else None)
                self.assertEqual(rack['unitId'],'a')

    def test_cleared_exposure_needs_unique_stationary_strip_and_visible_pose(self):
        from opening_tracks import Scene, band
        rng=np.random.default_rng(12)
        pixels=rng.integers(0,256,(800,1600,3),np.uint8)
        image=Image.fromarray(pixels)
        point=(800,80)
        for case in ('ok','moved','no_icon','different_icon','no_pose','two_poses','flat','conflict'):
            with self.subTest(case=case):
                shift=4 if case=='moved' else 1
                later=Image.fromarray(np.roll(pixels,shift,axis=1))
                strip=band(image,*point)
                scene=Scene(image.size,[[],[point]],None,{point:strip},['opening'])
                if case=='no_icon': scene.icons.clear()
                if case=='different_icon': scene.icons[point]=255-strip
                gear=dict(holders=[dict(team=1,x=.5,y=.1,items=[dict(id='item')])])
                row=dict(_scene=scene,gear=gear)
                lp.collect(row,Image.new('RGB',image.size),scene.bars,True)
                pose=SimpleNamespace(x=(800+shift)/1600,y=.1,side=1,detail=85 if case=='flat' else 160)
                poses=[] if case=='no_pose' else [pose]* (2 if case=='two_poses' else 1)
                bars=[[],[(800+shift,80)]]
                if case=='conflict': bars[1].append((802,80))
                lp.refresh_covered(row,later,bars,poses)
                (x,y,rgb),=row['_parts']
                self.assertEqual((x,y),(.5,.1))
                self.assertEqual(bool(rgb.any()),case=='ok')
                self.assertNotIn('unitId',gear['holders'][0])
                self.assertIn((x,y),row['_coveredParts'])

    def test_release_weights_require_exact_patch(self):
        catalog = json.loads(lp.MODEL.with_name('catalog.json').read_bytes())
        bank = lp.load(catalog['set'], catalog['dataVersion'])
        self.assertIsNotNone(bank)
        self.assertLessEqual(len(bank.ids), lp.LIMIT)
        self.assertLessEqual(set(bank.ids), {u['id'] for u in catalog['units']})
        self.assertIsNone(lp.load(catalog['set'], 'unseen'))
        self.assertIsNone(lp.load(-1, catalog['dataVersion']))

    def test_training_and_spatial_match(self):
        rng = np.random.default_rng(347)
        pixels = rng.integers(0, 256, (4,80,76,3), dtype=np.uint8)
        examples = [lp.parts(p) for p in pixels]
        labels = ['a','b','b','a']
        data = dict(units=[dict(id='a'),dict(id='b')], set=7, dataVersion='x')
        doc = fit(examples,labels,data)
        bank = lp.decode(doc,7,'x')
        for i,p in enumerate(pixels):
            scores = lp.compare(lp.encode(p,bank),bank.vectors,bank.colours)
            self.assertEqual(i,int(np.argmax(scores)))
        with self.assertRaises(ValueError):
            fit(examples[:3]+examples[:1],labels,data)
        with self.assertRaises(ValueError):
            lp.decode(dict(doc,vectors=''),7,'x')

    def test_insufficient_and_conflicting_evidence(self):
        stats = {name:dict(maxMana=100,startMana=25,range=4) for name in 'ab'}
        def choose(a,b,rack=True,fill=None):
            return lp.choose({'a':a,'b':b},{},set(),set(),stats,fill,.1,rack,set())
        self.assertIsNone(choose(1.,1.,False))
        self.assertIsNone(choose(1.,.1))
        self.assertIsNone(choose(3.,.1,True,0.))
        self.assertIsNone(choose(.01,.01,True,.25))
        self.assertEqual(choose(1.,.1,True,.25)[0],'a')

    def test_visual_votes_cannot_double_count_a_near_tie(self):
        stats = {k:dict(maxMana=100,startMana=25,range=4) for k in 'abc'}
        def pick(gallery,repeat,*,rack=False,known=(),hints=()):
            return lp.choose(gallery,repeat,set(known),set(),stats,None,.1,rack,set(hints))

        # A close rival in either source matters, even if a third unit
        # finishes second on the combined score.
        gallery = dict(a=2.,b=1.7,c=1.3)
        repeat = dict(a=2.,c=1.1)
        self.assertIsNone(pick(gallery,repeat))
        self.assertIsNone(pick(repeat,gallery,rack=True))
        self.assertIsNone(pick(dict(a=.8,b=.7),dict(a=.8)))
        self.assertIsNone(pick(dict(a=2.,b=1.6),dict(a=2.)))
        self.assertIsNone(pick(gallery,repeat,hints=['c']))

    def test_clear_visual_winner_and_independent_support_still_work(self):
        stats = {k:dict(maxMana=100,startMana=25,range=4) for k in 'ab'}
        def pick(b,*,known=(),hints=()):
            return lp.choose(dict(a=2.,b=b),dict(a=2.),set(known),set(),stats,None,.1,True,set(hints))
        self.assertEqual(pick(1.),('a',lp.REPEAT))
        self.assertEqual(pick(1.7,known=['a']),('a',lp.REPEAT))
        self.assertEqual(pick(1.7,hints=['a']),('a',lp.REPEAT))
        # A candidate outside the current season is not a rival.
        self.assertEqual(lp.choose(dict(a=2.,b=.1,old=3.),dict(a=2.),set(),set(),
                                   stats,None,.1,False,set()),('a',lp.REPEAT))

    def place_second_copy(self, witnesses, *, peak=1.8, gallery=1.2, known=False, equipped=True):
        # Include a named slot in the query fight. Its own high score
        # must never count towards support from other fights.
        def fight():
            return dict(gear=dict(aspect=2,holders=[]),teams=[[],[]],bodyMatches=[],_parts=[])
        row = fight()
        groups = {0:row}
        for index in [0,*witnesses]:
            ref = groups.setdefault(index,fight())
            x = .3 + .05*len(ref['_parts'])
            ref['_parts'].append((x,.12,None))
            ref['bodyMatches'].append(dict(team=1,id='a',x=x,y=.12))
        if known:
            row['teams'][1].append(dict(id='a'))
        row['_parts'].append((.6,.12,None))
        if equipped:
            row['gear']['holders'].append(dict(team=1,x=.6,y=.12,items=['item']))
        bank = lp.Bank(['a','b'],None,None,None,None)
        evidence = [9.,peak] + [.8]*(len(witnesses)-1)
        with patch.object(lp,'load',return_value=bank), \
             patch.object(lp,'encode',return_value=(np.ones(1),np.ones(1),np.ones(81))), \
             patch.object(lp,'compare',side_effect=[[gallery,.1],evidence]):
            lp.complete(groups,{},dict(a={},b={}),lambda:False)
        return row

    def test_one_fight_cannot_supply_two_weak_witnesses_for_a_duplicate(self):
        for witnesses,equipped in [([1],False),([1],True),([1,1],True)]:
            with self.subTest(witnesses=witnesses,equipped=equipped):
                row = self.place_second_copy(witnesses,equipped=equipped)
                self.assertEqual(len(row['bodyMatches']),1)
                if equipped:
                    self.assertNotIn('unitId',row['gear']['holders'][0])

    def test_supported_duplicates_preserve_the_original_unit_and_second_inventory(self):
        for witnesses,options in [([1,2],{}),([1],dict(peak=2.5)),
                                  ([1],dict(gallery=3.)),([1],dict(known=True))]:
            with self.subTest(witnesses=witnesses,options=options):
                row = self.place_second_copy(witnesses,**options)
                self.assertEqual([m['x'] for m in row['bodyMatches']],[.3,.6])
                self.assertEqual(row['gear']['holders'][0]['unitId'],'a')

    def test_no_work_when_paused_or_no_opening(self):
        with patch.object(lp,'load') as model:
            lp.complete({}, {}, {}, lambda: True)
            model.assert_not_called()
        row = {}
        lp.collect(row,None,None)
        self.assertNotIn('_parts',row)

    def test_ambiguous_holders_do_not_supply_anchors(self):
        rack = dict(team=1,x=.5,y=.12,items=['a'])
        row = dict(gear=dict(aspect=2,holders=[rack,rack]))
        self.assertTrue(lp.landmarks(row,.5,.12)[-1])
        row['gear']['holders'] = [dict(rack,frame='mid')]
        self.assertTrue(lp.landmarks(row,.5,.12)[-1])
        row['gear']['holders'] = [dict(rack,unitId='known')]
        self.assertEqual(lp.landmarks(row,.5,.12)[0],{'known'})
