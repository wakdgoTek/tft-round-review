import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import appearance_bank as bank
import appearance_study
import train_appearance
from tests.test_lineup_review import fixture


class AppearanceTests(unittest.TestCase):
    def test_only_an_independent_own_trait_and_another_round_can_displace_a_used_hint(self):
        unique = 'season_UniqueTrait'
        roster = {'A': dict(traits=[unique,'normal']), 'B': dict(traits=['normal'])}
        row = dict(traits={unique:1,'normal':3})
        point = dict(team=0,suggestions=[dict(id='B',basis='명단·외형')])
        def allowed(p=point,r=row,roster=roster,used={'B'},peer=('A',False),context=None,
                    prediction=('A',.54,.21,.45,True)):
            return bank.trait_witness(r,p,prediction,peer,used,context,roster)
        self.assertTrue(allowed())
        self.assertTrue(allowed(context={'B'}))
        self.assertFalse(allowed(context={'C'}))
        self.assertFalse(allowed(used=set()))
        self.assertFalse(allowed(used={'A','B'}))
        self.assertFalse(allowed(peer=None))
        self.assertFalse(allowed(peer=('B',True)))
        self.assertFalse(allowed(prediction=('A',.54,.21,.45,False)))
        self.assertFalse(allowed(prediction=('A',.54,.10,.45,True)))
        self.assertFalse(allowed(r=dict(row,confirmed=[0])))
        self.assertFalse(allowed(r=dict(traits={unique:1})))
        self.assertFalse(allowed(r=dict(traits={unique:2,'normal':3})))
        self.assertFalse(allowed(roster=dict(roster,C=dict(traits=[unique]))))
        for fields in (dict(team=1),dict(frame='other'),dict(bannerOverlap=True),
                       dict(suggestions=[]),dict(suggestions=[dict(id='B',basis='명단·마나')])):
            self.assertFalse(allowed(p=dict(point,**fields)))


    def test_alignment_uses_only_body_even_at_shifted_edges(self):
        rng = np.random.default_rng(30)
        crop = rng.integers(0,256,(80,76,3),dtype=np.uint8)
        original = crop.copy()
        shape = train_appearance.aligned_shape(crop)
        np.testing.assert_array_equal(crop,original)
        self.assertEqual(shape.shape,(bank.WIDTHS[0],))
        masked = np.zeros_like(crop)
        masked[23:75,8:68] = crop[23:75,8:68]
        np.testing.assert_array_equal(shape,train_appearance.aligned_shape(masked))
        with self.assertRaises(ValueError):
            train_appearance.aligned_shape(crop[:50])

    def test_alignment_freezes_colour_allies_and_excludes_all_test_views(self):
        rng = np.random.default_rng(31)
        ds = dict(shape=rng.normal(size=(12,2304)),colour=rng.normal(size=(12,300)),
                  side=np.array([0,0,1,1]*3),game=np.repeat([1,2,3],4),
                  uid=np.array(list('ABCD'*3)),season=np.array(19),version=np.array('1'),
                  reviewed=np.arange(12)>=10,aligned=np.array([False,False,True,True]*3),
                  shift=rng.normal(size=(12,2304)))
        data = dict(units=[dict(id=u) for u in 'ABCD'],set=19,dataVersion='1')
        base = train_appearance.fit(ds,data,exclude=3)
        refine = train_appearance.refine_alignment
        updated = refine(base,ds,data,exclude=3)
        self.assertEqual(updated['own'],base['own'])
        self.assertEqual(updated['enemy']['ids'],base['enemy']['ids'])
        self.assertEqual(updated['enemy']['heads'][1],base['enemy']['heads'][1])
        self.assertNotEqual(updated['enemy']['heads'][0],base['enemy']['heads'][0])
        for key in ('shape','colour','shift'):
            ds[key][8:] *= -5
        self.assertEqual(refine(base,ds,data,exclude=3),updated)
        self.assertEqual(refine(base,dict(ds,aligned=ds['reviewed']),data,exclude=3),base)
        self.assertNotEqual(refine(base,ds,data),updated)
        for bad in (dict(shift=ds['shift'][:-1]),dict(aligned=ds['aligned'].astype(int)),
                    dict(aligned=ds['side']==0),dict(reviewed=ds['aligned'])):
            with self.assertRaises(ValueError):
                refine(base,dict(ds,**bad),data)

    def test_middle_band_requires_both_heads_and_no_other_evidence(self):
        _,_,roster=fixture()
        def vote(y=.18,agree=True,context=None,peer=None):
            return bank.decide(('A',.60,.18,.54,agree),peer,dict(team=1,x=.4,y=y),set(),roster,context)
        self.assertEqual(vote()[0],'A')
        self.assertIsNone(vote(y=.01))
        self.assertIsNone(vote(y=.23))
        self.assertIsNone(vote(agree=False))
        self.assertIsNone(vote(context={'B'}))
        self.assertIsNone(vote(peer=('B',True)))

    def test_duplicate_requires_distinct_positions_and_independent_support(self):
        _,_,roster=fixture()
        target=dict(team=1,x=.45,y=.11)
        other=dict(team=1,x=.40,y=.11)
        vote=('A',.33,.21,.27,True)
        def valid(anchor=vote,point=other,pred=vote,context=None):
            return bank.second_copy(pred,None,target,(point,anchor),roster,context,2)
        self.assertTrue(valid())
        self.assertFalse(valid(point=target))
        self.assertFalse(valid(anchor=('B',*vote[1:])))
        self.assertFalse(valid(context={'B'}))
        low=('A',.25,.17,.13,True)
        self.assertFalse(valid(pred=low))
        self.assertTrue(valid(pred=low,context={'A'}))
        target['suggestions']=[dict(id='B')]
        self.assertFalse(valid())

    def test_banner_excludes_obscured_gallery_features(self):
        import local_parts
        row=dict(_scene=True)
        im=SimpleNamespace(width=1600,height=800)
        with patch.object(local_parts,'crop',return_value=None):
            local_parts.collect(row,im,[[],[(800,90),(570,80),(800,175)]],True)
        self.assertEqual([(x,y) for x,y,_ in row['_parts']],[(570/1600,.1),(.5,175/800)])
        row['gear']=dict(holders=[dict(x=.5,y=90/800,team=1,items=[dict(id='item')])])
        with patch.object(local_parts,'crop',return_value=None):
            local_parts.collect(row,im,[[],[(800,90)]],True)
        self.assertEqual(len(row['_parts']),1)

    def test_soft_hint_only_yields_to_strong_consensus(self):
        _,_,roster=fixture()
        target=dict(team=1,x=.45,y=.11,suggestions=[dict(id='B',basis='마나·외형')])
        def decide(known=frozenset(),ctx=None):
            return bank.decide(('A',.5,.16,.42,True),None,target,known,roster,ctx,equipped=True)
        self.assertEqual(decide()[0],'A')
        self.assertIsNone(decide({'B'}))
        self.assertIsNone(decide(ctx={'B'}))
        target['suggestions'][0]['basis']='명단·마나'
        self.assertIsNone(decide())

    def test_incremental_labels_preserve_other_side_and_held_out_match(self):
        rng = np.random.default_rng(18)
        ds = dict(shape=rng.normal(size=(12,2304)),colour=rng.normal(size=(12,300)),
                  side=np.array([0,0,1,1]*3),game=np.repeat([1,2,3],4),
                  uid=np.array(list('ABCDABCDABEE')),season=np.array(19),version=np.array('1'),
                  reviewed=np.arange(12)>=10)
        data = dict(units=[dict(id=u) for u in 'ABCDE'],set=19,dataVersion='1')
        base = train_appearance.fit(ds,data,exclude=3)
        self.assertEqual(train_appearance.refine(base,ds,data,exclude=3),base)
        updated = train_appearance.refine(base,ds,data)
        locked = train_appearance.refine(base,ds,data,enemy_only=True)
        self.assertEqual(locked['own'],base['own'])
        self.assertIn('E',locked['enemy']['ids'])
        old, new = (bank.decode(doc,19,'1')[1][1] for doc in (base,locked))
        for (_,a),(_,b) in zip(old,new):
            np.testing.assert_array_equal(a,b[:len(a)])
        self.assertEqual(base['own'],updated['own'])
        self.assertNotIn('E',base['enemy']['ids'])
        model = bank.decode(updated,19,'1')[1]
        self.assertEqual(next(bank.classify(model,[(ds['shape'][-1].astype('f'),
                                                    ds['colour'][-1].astype('f'))]))[0],'E')
        for flags in (np.ones(12,dtype=bool),np.zeros(12),np.ones(10,dtype=bool)):
            with self.assertRaises(ValueError):
                train_appearance.refine(base,dict(ds,reviewed=flags),data)
        with self.assertRaises(ValueError):
            train_appearance.refine(dict(base,version='2'),ds,data)

    def test_tinted_wearer_requires_clear_shape_and_agreement(self):
        _,_,roster = fixture()
        p = dict(team=1,x=.4,y=.1)
        def identify(vote=('A',.48,.10,.40,True),**kw):
            return bank.decide(vote,None,p,set(),roster,**kw)
        self.assertEqual(identify(equipped=True)[0],'A')
        self.assertIsNone(identify())
        self.assertIsNone(identify(equipped=True,context={'B'}))
        for v in [(.39,.10,.40,True),(.48,.07,.4,True),(.48,.10,.34,True),(.48,.10,.40,False)]:
            self.assertIsNone(identify(('A',*v),equipped=True))
        p['suggestions']=[dict(id='B')]
        self.assertIsNone(identify(equipped=True))

    def test_season_model_and_strip_mask(self):
        catalog = json.loads(bank.MODEL.with_name('catalog.json').read_bytes())
        self.assertLess(bank.MODEL.stat().st_size,800000)
        models = bank.load(catalog['set'],catalog['dataVersion'])
        for head in models:
            self.assertLessEqual(set(head[0]),{u['id'] for u in catalog['units']})
        self.assertIsNone(bank.load(catalog['set'],'unsupported'))
        rgb = np.random.default_rng(1).integers(0,256,(80,76,3),dtype=np.uint8)
        before = bank.features(rgb)
        rgb[:23] = 0
        for left,right in zip(before,bank.features(rgb)):
            np.testing.assert_array_equal(left,right)
        self.assertEqual(len(list(bank.classify(models[1],[before]))),1)

    def test_training_rejects_duplicates_and_holds_out_whole_matches(self):
        rng = np.random.default_rng(2)
        ds = dict(shape=rng.normal(size=(8,2304)),colour=rng.normal(size=(8,300)),
                  side=np.array([0,0,1,1]*2),game=np.repeat([1,2],4),
                  uid=np.array(list('ABCDABCD')),season=np.array(19),version=np.array('1'))
        data = dict(units=[dict(id=u) for u in 'ABCD'],set=19,dataVersion='1')
        doc = train_appearance.fit(ds,data,exclude=2)
        ds['shape'][4:]+=3
        self.assertEqual(doc,train_appearance.fit(ds,data,exclude=2))
        self.assertEqual(bank.decode(doc,19,'1')[1][0],['C','D'])
        self.assertIsNone(bank.decode(doc,20,'1'))
        ds['shape'][1]=ds['shape'][0]
        with self.assertRaises(ValueError):
            train_appearance.fit(ds,data)

    def test_ambiguous_colour_and_roster_conflict(self):
        _,_,roster = fixture()
        p = dict(team=1,x=.5,y=.1)
        opinion = ('A',.27,.15,.16,True)
        self.assertIsNone(bank.decide(opinion,None,p,set(),roster))
        self.assertEqual(bank.decide(opinion,None,p,set(),roster,{'A'})[0],'A')
        self.assertIsNone(bank.decide(('A',.4,.2,.4,False),None,p,set(),roster))
        self.assertIsNone(bank.decide(('A',.4,.2,.4,True),('B',True),p,set(),roster))
        self.assertIsNone(bank.decide(opinion,None,dict(p,suggestions=[dict(id='B')]),{'A'},roster))

    def test_faint_third_slot_does_not_vote_for_or_erase_a_clear_visual_wearer(self):
        for case in ('first','middle','last','weak','roll','component','result','peer','disagree','ambiguous'):
            with self.subTest(case=case):
                _,b,r=fixture()
                rack=b['groups']['2']['gear']['holders'][0]
                seen=rack['items']
                if case=='weak': seen[0]['similarity']=.70
                if case=='component': seen[0]['id']='DA_Component_Bow'
                if case=='result': seen[0]['fromResult']=True
                hidden=dict(id='DA_ThiefsGloves' if case=='roll' else 'a',similarity=.71,recovered=True)
                seen.insert({'first':0,'middle':1}.get(case,2),hidden)
                before=[dict(m) for m in seen]
                pred=('B',.51,.31,.15 if case=='ambiguous' else .5,case!='disagree')
                peer=('B',True) if case=='peer' else None
                views={'2':[(1,.4,.11,np.zeros((80,76,3),np.uint8))]}
                with patch.object(bank,'load',return_value=[(['A','B'],[])]*2), \
                     patch.object(bank,'classify',return_value=[pred]), \
                     patch.object(bank,'compare',return_value=[peer]):
                    bank.complete(b,views,{},r,lambda:False)
                self.assertEqual(rack['items'],before)
                self.assertEqual(rack.get('unitId'),'B' if case in ('first','middle','last') else None)

    def test_add_only_one_missing_wearer_and_never_overwrite(self):
        _,b,r = fixture()
        row=b['groups']['2']
        rack=row['gear']['holders'][0]
        views={'2':[(1,.4,.11,np.zeros((80,76,3),np.uint8))]}
        with patch.object(bank,'load',return_value=[(['A','B'],[])]*2), patch.object(
                bank,'classify',return_value=[('B',.5,.3,.5,True)]):
            def run():
                bank.complete(b,views,{},r,lambda:False)
            bank.complete(b,views,{},r,lambda:True)
            self.assertNotIn('unitId',rack)
            rack.update(unitId='A')
            run()
            self.assertEqual(rack.pop('unitId'),'A')
            rack['items'][0]['recovered']=True
            run()
            self.assertNotIn('unitId',rack)
            rack['items'][0].pop('recovered')
            run()
            run()
            self.assertEqual(rack['unitId'],'B')
            self.assertEqual(len(row['bodyMatches']),1)
            self.assertTrue(row['bodyMatches'][0]['equipped'])

    def test_research_prefers_midgame_before_dedup(self):
        m,b,r = fixture()
        for key,stage in [('1','2-1'),('2','3-2')]:
            row=b['groups'][key]
            m['groups'][int(key)-1]['stage']=row['stage']=stage
            row['_opponents']=[SimpleNamespace(side=1,x=.4,y=.11,features=np.full((35,1287),14,np.int8))]
            h=row['gear']['holders'][0]
            h.update(unitId='B',unitSource='결과 장비 대조')
            h['items'].append(dict(id='DA_Component_Belt',similarity=.95))
        def samples():
            return appearance_study.select(m,b['groups'],dict(units=list(r.values())),lambda:False)
        self.assertEqual([s[:3] for s in samples()],[[1,'B',1]])
        for change in (dict(capture=2),dict(later=True),dict(opening=False)):
            original=h.copy()
            h.update(change)
            self.assertEqual([s[:3] for s in samples()],[[1,'B',0]])
            h.clear()
            h.update(original)
        row['_opponents'][0].features.fill(0)
        self.assertEqual([s[:3] for s in samples()],[[1,'B',0]])
        m['groups'][0]['review']['viewBlocked']=True
        self.assertEqual(samples(),[])
