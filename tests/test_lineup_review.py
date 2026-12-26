from copy import deepcopy
import unittest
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
