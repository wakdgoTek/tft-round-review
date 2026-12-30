import json
import unittest

import numpy as np
from PIL import Image

import formation_evidence as evidence
import formation_model as model
import train_formation
from unit_evidence import display_opening_mana, verified_opening


class TestFormation(unittest.TestCase):
    def test_display_only_verified_unresolved_rack(self):
        def run(fill=.25, gauge=.25, slot='opening', view='내 실제 교전',
                duplicate='', point=None, group=None, match=None, **flags):
            slots = [slot,'both-bars']
            g = dict(index=1,stage='3-2',reviewFrames=slots,frames=slots,
                     frameTimes=dict(zip(slots,[1,3])),review=dict(perspectives=[
                         dict(number=1,view=view),dict(number=2,view='내 실제 교전')]))
            g.update(group or {})
            p = dict(team=1,x=.4,y=.1)
            h = dict(p,items=[dict(id='gear')],**flags)
            gear = dict(aspect=1.78,holders=[h],points=[dict(p,**(point or {}))],capture=1)
            samples = [(.4,.1,fill)]
            gauges = [(1,.4,.1,gauge)]
            if duplicate:
                seq = dict(gear,samples=samples,gauges=gauges)[duplicate]
                seq.append(seq[0])
            row = dict(index=1,stage='3-2',gear=gear)
            display_opening_mana(dict(groups=[g],ended=5,status='complete') | (match or {}),
                                 dict(groups={'1':row}),{'1':gauges},{'1':(1,samples)})
            self.assertNotIn('_readings',row)
            self.assertEqual(h.get('unitId'),flags.get('unitId'))
            return h.get('openingMana')
        for f in (0,.25,1):
            self.assertEqual(run(f,f),round(f*100))
        self.assertEqual(run(openingMana=13),13)
        for key in ('holders','points','samples','gauges'):
            self.assertIsNone(run(duplicate=key))
        for args in (dict(fill=None),dict(fill=.26),dict(fill=False,gauge=0),dict(gauge=None),
                     dict(view='정찰'),dict(slot='opening-late'),dict(frame='opening-alt'),
                     dict(manualGear=True),dict(unitId='known'),dict(point=dict(bannerOverlap=True)),
                     dict(group=dict(captureGaps=[2])),dict(group=dict(viewBreaks=[2])),
                     dict(match=dict(recoveredEnd=True)),dict(comparison=dict(currentMana=0)),
                     dict(match=dict(status='active')),dict(point=dict(x=.401)),
                     dict(comparison='invalid'),dict(capture=2)):
            with self.subTest(args=args):
                self.assertIsNone(run(**args))

    def test_season_and_camera_direction(self):
        data = json.loads(model.MODEL.with_name('catalog.json').read_bytes())
        bank = model.load(data['set'],data['dataVersion'])
        self.assertIsNotNone(bank)
        self.assertLess(model.MODEL.stat().st_size, 600000)
        self.assertEqual({side for side,_ in bank[2]},{0,1})
        self.assertLessEqual({uid for _,uid in bank[2]}, {u['id'] for u in data['units']})
        self.assertIsNone(model.load(data['set'],'future'))
        self.assertIsNone(model.load(-1,data['dataVersion']))

    def test_train_on_distinct_examples_only_and_no_cross_side_votes(self):
        features = np.random.default_rng(77).random((4,2,6,5,128),dtype=np.float32)
        labels = [(0,'one')]*2+[(1,'two')]*2
        data = dict(units=[dict(id='one'),dict(id='two')],set=19,dataVersion='patch')
        doc = train_formation.fit(features,labels,data)
        bank = model.decode(doc,19,'patch')
        for side,name in enumerate(['one','two']):
            votes = model.scores(features,bank,side)
            self.assertEqual(len(votes),4)
            self.assertTrue(all(list(row)==[name] for row in votes))
        features[1] = features[0]
        with self.assertRaises(ValueError):
            train_formation.fit(features,labels,data)
        with self.assertRaises(ValueError):
            model.decode(dict(doc,centers='?'),19,'patch')

    def test_combat_at_planning_timestamp_requires_second_view(self):
        views = [dict(number=n,view='내 실제 교전') for n in (1,2)]
        frames = ['planning','both-bars']
        g = dict(reviewFrames=frames,frames=frames,frameTimes=dict(zip(frames,[2,5])),
                 review=dict(perspectives=views))
        self.assertTrue(verified_opening(g,'planning'))
        self.assertFalse(verified_opening(dict(g,viewBreaks=[3]),'planning'))
        views[0]['view'] = '내 준비 화면'
        self.assertFalse(verified_opening(g,'planning'))

    def test_intact_mana_only(self):
        im = Image.new('RGB',(1200,804))
        im.paste('red',(76,100,124,104))
        im.paste((30,140,220),(76,104,100,107))
        self.assertEqual(evidence.gauge(im,100,100,1),.5)
        self.assertIsNone(evidence.gauge(im,100,100,0))
        im.paste('red',(76,96,124,109))
        self.assertIsNone(evidence.gauge(im,100,100,1))

    def test_unknown_or_ambiguous_bars(self):
        roster = {u:dict(stats=dict(startMana=40,maxMana=100,range=1)) for u in ('a','b')}
        a = evidence.Slot(dict(x=.4,y=.31),None,None,.4,frozenset())
        b = evidence.Slot(dict(x=.6,y=.31),None,None,.4,frozenset())
        self.assertEqual(evidence.mana_vote(a,[a],{'a'},roster,0),'a')
        self.assertIsNone(evidence.mana_vote(a,[a,b],{'a'},roster,0))
        self.assertIsNone(evidence.mana_vote(a,[a],{'a','b'},roster,0))
        a.scores={'a':.85,'b':.84}
        self.assertIsNone(evidence.appearance(a,{'a'},roster,0,set()))

    def test_require_rematch_evidence_and_exclude_gloves(self):
        def sample(name,ids):
            rack = dict(items=[dict(id=k,similarity=.91) for k in ids])
            return evidence.Slot(dict(x=.4,y=.1),rack,name,0,frozenset(ids))
        ids = ['A','B','C']
        target = sample(None,ids)
        a,b = sample('a',ids[::-1]),sample('a',ids)
        groups = [[target],[a],[b]]
        self.assertIsNone(evidence.returning_owner(target,0,groups,[],set()))
        self.assertEqual(evidence.returning_owner(target,0,groups,[1,2],set()),'a')
        b.uid='b'
        self.assertIsNone(evidence.returning_owner(target,0,groups,[1,2],set()))
        self.assertFalse(evidence.complete_set(sample(None,['DA_ThiefsGloves','B','C'])))
        target.rack['items'][0]['recovered']=True
        self.assertFalse(evidence.complete_set(target))
        b.uid='a'
        self.assertIsNone(evidence.returning_owner(target,0,groups,[1],{'a'}))
        self.assertEqual(evidence.returning_owner(target,0,groups,[1,2],set()),'a')

    def test_enemy_pose_requires_distinct_full_opening_evidence(self):
        roster = {k:dict(stats=dict(startMana=mana,maxMana=100,range=1))
                  for k,mana in [('tank',50),('other',20)]}
        slot = evidence.Slot(dict(x=.4,y=.24),None,None,.5,frozenset(),
                             scores={'tank':.58,'other':.55})
        def choose(side=1):
            return evidence.choose(slot,0,[{'gear':{'aspect':2}}],[[slot]],[],side,
                                   set(),roster,set())
        self.assertEqual(choose()[0],'tank')
        self.assertIsNone(choose(0))
        self.assertIsNone(evidence.distinctive_mana(slot,[slot,evidence.Slot(dict(y=.22),None,None,.5,frozenset())],roster))
        roster['other']['stats']['startMana']=50
        self.assertIsNone(choose())
        roster['other']['stats']['startMana']=20
        slot.rack=dict(items=[dict(id='DA_ThiefsGloves')])
        self.assertIsNone(choose())
        slot.rack=None
        slot.point['suggestions']=[dict(id='other')]
        self.assertIsNone(choose())
        slot.point.pop('suggestions')
        slot.fill=0
        self.assertIsNone(choose())

    def test_cancel_before_accessing_features(self):
        groups={'1':{'_formation':None}}
        evidence.complete(groups,{}, {},lambda:True)
        self.assertEqual(groups,{'1':{'_formation':None}})
