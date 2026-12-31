import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import recordings
import beta_stats
import recognition_stats


class BetaStats(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.rec=recordings.Recorder(self.path,lambda:'19.2',None,volatile=True)
        self.rec.root.begin('example')
        self.match=dict(status='complete',started=datetime.now(timezone.utc).isoformat(),
                        groups=[dict(index=1,stage='3-2',review={'text':'private'})])
        self.rec.match=lambda _:self.match
        self.row=dict(stage='3-2',bars=[1,1],gear={'aspect':2,'points':[{'team':0,'x':.5,'y':.3},{'team':1,'x':.5,'y':.2}],
            'holders':[{'team':0,'x':.5,'y':.3,'unitId':'private','items':[1,2]}]},
            bodyMatches=[dict(team=1,x=.5,y=.2,id='secret')])
        self.results={'1':self.row}

    def test_counts_are_anchored_and_skip_scouts(self):
        c,p=beta_stats.metrics(self.match,self.results)
        self.assertEqual(p[1],[1,1,1,1,1,1,1,0,0])
        self.row['bodyMatches'][0]['frame']='later'
        self.assertEqual(beta_stats.metrics(self.match,self.results)[1][1][6],0)
        self.match['groups'][0]['review']['viewBlocked']=True
        self.assertEqual(sum(beta_stats.metrics(self.match,self.results)[1][1]),0)

    def test_repeated_numbers_or_failed_reviews_cannot_inflate_coverage(self):
        g = self.match['groups'][0]
        clean = dict(g,index=3,stage='4-1')
        results = dict(self.results)
        results['2'] = dict(self.row,index=2)
        results['3'] = dict(self.row,index=3,stage='4-1')
        want = beta_stats.metrics(dict(groups=[clean]),results)[1]
        flicker = dict(clean,index=4,review=dict(perspectives=[dict(view='판별 불가')]))
        self.assertEqual(beta_stats.metrics(dict(groups=[flicker,clean]),results)[1],want)
        for case in ([g,dict(g,index=2)], [g,dict(g,index=2,review=None)],
                     [g,dict(g)], [g,dict(index=1,stage='1-3')],
                     [dict(g,reviewFailed=True)]):
            with self.subTest(case=case):
                counts,phases = beta_stats.metrics(dict(groups=case+[clean]),results)
                self.assertEqual(counts[0],len(case)+1)
                self.assertEqual(phases,want)

    def test_only_selected_combat_frame_counts_even_on_old_reports(self):
        g=self.match['groups'][0]
        g.update(frames=['opening','last'],reviewFrames=['opening','last'],
                 frameTimes={'opening':4,'last':9})
        g['review']['perspectives']=[dict(number=1,view='내 실제 교전'),dict(number=2,view='정찰')]
        self.row['gear']['capture']=1
        def count():
            return beta_stats.metrics(self.match,self.results)[1][1][0]
        self.assertEqual(count(),1)
        self.row['gear']['capture']=2
        self.assertEqual(count(),0)
        self.row['gear']['capture']=1
        g['frameTimes']['last']=4
        self.assertEqual(count(),0)
        g['review'].pop('perspectives')
        self.assertEqual(count(),1)
        for field,value in [('captureUnavailable',True),('unreadableFrames',['opening']),
                            ('compactShopFrames',['last']),('error','read'),('viewBreaks',[4])]:
            g[field]=value
            self.assertEqual(count(),0,field)
            del g[field]
        g['review']['state']={'stage':'3-1'}
        self.assertEqual(count(),0)

    def test_nonopening_flags_exclude_names_racks_and_points_in_both_teams(self):
        gear=self.row['gear']
        gear['capture']=1
        for team in (0,1):
            p=gear['points'][team]
            for change in (dict(capture=2),dict(capture=True),dict(later=True),dict(opening=False)):
                with self.subTest(team=team,flags=change):
                    mark=dict(p,id='caster',**change)
                    self.row.update(bodyMatches=[mark],positionMatches=[mark])
                    gear['holders']=[dict(p,items=['x'],unitId='caster',**change)]
                    self.assertEqual(beta_stats._side(self.row,team),(1,0,0,0))
                    gear['holders']=[dict(p,capture=1,items=['x'],unitId='caster')]
                    self.assertEqual(beta_stats._side(self.row,team),(1,1,1,1))
                    gear['points'][team]=mark
                    self.assertIsNone(beta_stats._side(self.row,team))
                    gear['points'][team]=p

    def test_item_time_cannot_inflate_wearer_metrics_or_erase_independent_markers(self):
        gear=self.row['gear']
        gear['capture']=1
        for team,p in enumerate(gear['points']):
            for flags in (dict(capture=2),dict(capture=True),dict(later=True),dict(opening=False),dict(frame='last')):
                with self.subTest(team=team,flags=flags):
                    self.row['bodyMatches']=[]
                    bad=dict(id='rod',**flags)
                    h=dict(p,items=[bad],unitId='tank')
                    gear['holders']=[h]
                    self.assertEqual(beta_stats._side(self.row,team),(1,0,0,0))
                    self.row['bodyMatches']=[dict(p,id='tank')]
                    self.assertEqual(beta_stats._side(self.row,team),(1,1,0,0))
                    h['items'].append(dict(id='rod',capture=1))
                    self.assertEqual(beta_stats._side(self.row,team),(1,1,1,1))
                    for glove in ('DA_ThiefsGloves','DA_ThiefsGlovesRadiant'):
                        bad['id']=glove
                        self.assertEqual(beta_stats._side(self.row,team),(1,1,0,0))
                    if team==1:
                        self.assertEqual(recognition_stats.counts(self.match,self.results)[1],[1,1,1,0,0])

    def test_conflicting_delayed_and_orphaned_holders_are_not_linked(self):
        gear=self.row['gear']
        holder=dict(gear['points'][1],items=['a'],unitId='secret')
        for changes,want in [
                ({},[1,1,1,1]),({'unitId':'wrong'},[1,0,1,0]),
                ({'x':.8},[1,1,1,0]),({'frame':'last'},[1,1,0,0]),
                ({'unitId':4},[1,1,1,0]),({'unitId':' '},[1,1,1,0]),
                ({'x':-1},[1,1,0,0]),({'items':'bad'},[1,1,0,0])]:
            gear['holders']=[dict(holder,**changes)]
            self.assertEqual(beta_stats.metrics(self.match,self.results)[1][1][5:],want,changes)
        gear['holders']=[holder,holder]
        self.assertEqual(beta_stats.metrics(self.match,self.results)[1][1][5:],[1,0,2,0])
        gear['holders']=[holder]
        self.row['bars'][1]=2
        gear['points'].append(dict(gear['points'][1],x=.504))
        gear['holders'][0]=dict(holder,x=.502)
        self.row['bodyMatches']=[]
        self.assertEqual(beta_stats.metrics(self.match,self.results)[1][1][5:],[2,0,1,0])

    def test_skip_stale_and_non_pvp_rows_but_keep_unaffected_side(self):
        g=self.match['groups'][0]
        for stage in ('3-4','3-7','3-x'):
            self.row['stage']=g['stage']=stage
            self.assertEqual(beta_stats.metrics(self.match,self.results)[1][1],[0]*9)
        self.row['stage']=g['stage']='3-2'
        self.row['index']=2
        self.assertEqual(beta_stats.metrics(self.match,self.results)[1][1],[0]*9)
        self.row['index']=1
        self.row['bars'][1]=2
        want=[1,1,1,1,1,0,0,0,0]
        self.assertEqual(beta_stats.metrics(self.match,self.results)[1][1],want)
        self.row['gear']['points'].append(dict(self.row['gear']['points'][1]))
        self.assertEqual(beta_stats.metrics(self.match,self.results)[1][1],want)
        self.row['gear']['aspect']=float('nan')
        self.assertEqual(beta_stats.metrics(self.match,self.results)[1][1],[0]*9)

    def test_bad_row_cannot_suppress_valid_counter_packet(self):
        self.match['groups'].insert(0,dict(index=2,stage='3-1',review={'text':'x'}))
        self.match['groups'].append(dict(index=3,stage='3-3',review='invalid'))
        self.results['2']=dict(stage='3-1',gear={},bars=None)
        self.results['3']=dict(self.row,stage='3-3')
        counts,phases=beta_stats.metrics(self.match,self.results)
        self.assertEqual(counts[0],3)
        self.assertEqual(phases[1],[1,1,1,1,1,1,1,0,0])

    def test_submicrosecond_clock_rounding_does_not_authorize_a_match(self):
        started = datetime.fromisoformat(self.match['started']).timestamp()
        for event in ('beta', 'recognition'):
            with self.subTest(event=event), patch('beta_stats.threading.Thread') as thread:
                def schedule(since):
                    if event=='beta':
                        self.rec.beta.since=since
                        self.rec.beta.schedule(self.rec,'example',self.results)
                    else:
                        self.rec.share_since=since
                        recognition_stats.schedule(self.rec,'example',self.results)
                for since in (started+1, started, started-2**-22):
                    schedule(since)
                thread.assert_not_called()
                schedule(started-.001)
                thread.assert_called_once()

    def test_opt_in_new_games_only_and_revocation(self):
        rec=self.rec
        self.assertFalse(rec.status()['betaConsent'])
        with patch('beta_stats.send',return_value=204) as send,patch('beta_stats.threading.Thread') as thread:
            thread.side_effect=lambda **kw:SimpleNamespace(start=kw['target'])
            rec.beta.schedule(rec,'example',self.results)
            self.assertFalse(send.called)
            with self.assertRaises(ValueError):
                rec.beta_consent(1)
            rec.beta_consent(True)
            self.assertTrue(recordings.Recorder(self.path,lambda:'',None).status()['betaConsent'])
            rec.beta.schedule(rec,'example',self.results)
            self.assertFalse(send.called)
            rec.beta.since=time.time()-60
            rec.active=True
            rec.beta.schedule(rec,'example',self.results)
            rec.active=False
            self.assertFalse(send.called)
            for _ in range(2):
                rec.beta.schedule(rec,'example',self.results)
            send.assert_called_once()
            body=send.call_args.args[0]
            self.assertLess(len(body),512)
            for raw in (b'private',b'example',b'secret',b'3-2'):
                self.assertNotIn(raw,body)
            self.assertEqual(json.loads(body)[2][1][6],1)
            for _ in range(2):
                rec.beta.schedule(rec,'example',event='edit')
                rec.beta.schedule(rec,event='storage',started=time.time())
            self.assertEqual(send.call_count,3)
            rec.beta_consent(False)
            rec.beta.schedule(rec,event='analysis',started=time.time())
            self.assertEqual(send.call_count,3)
            self.assertFalse(recordings.Recorder(self.path,lambda:'',None).status()['betaConsent'])

    def test_cancel_queued_delivery_and_no_retry_on_quota(self):
        rec=self.rec
        rec.beta.since=time.time()-60
        with patch('beta_stats.send',return_value=429) as send, patch('beta_stats.threading.Thread') as thread:
            rec.beta.schedule(rec,'example',self.results)
            delayed=thread.call_args.kwargs['target']
            rec.beta_consent(False)
            delayed()
            send.assert_not_called()
            rec.beta.since=time.time()-10
            rec.beta.schedule(rec,event='capture',started=time.time())
            thread.call_args.kwargs['target']()
            send.assert_called_once()
            self.assertIn('한도',rec.beta.notice)
