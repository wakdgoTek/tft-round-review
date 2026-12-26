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
