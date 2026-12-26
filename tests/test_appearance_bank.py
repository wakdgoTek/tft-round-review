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
        row['_opponents'][0].features.fill(0)
        self.assertEqual([s[:3] for s in samples()],[[1,'B',0]])
        m['groups'][0]['review']['viewBlocked']=True
        self.assertEqual(samples(),[])
