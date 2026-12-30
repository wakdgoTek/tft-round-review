import http.client
from pathlib import Path
import tempfile
import threading
import unittest

from unittest.mock import patch
from PIL import Image

import app
import local_parts
import recordings
import unit_evidence


class ReviewSafety(unittest.TestCase):
    def test_repeated_identity_requires_separated_evidence(self):
        decide = local_parts.repeated_name
        anchor = {'a': (4., 2., False)}
        self.assertEqual(decide(anchor, set(), set(), False, 0, False), 'a')
        self.assertIsNone(decide(anchor, set(), set(), False, 0, True))
        self.assertIsNone(decide(anchor, {'a'}, {'a'}, False, 1, True))
        self.assertIsNone(decide(anchor, set(), set(), True, 1, False))
        self.assertIsNone(decide(dict(anchor,b=(3.,2.,True)), {'a','b'}, set(), False, 0, False))
        self.assertEqual(decide({'a':(4.,2.,True)}, set(), set(), False, 0, True),'a')

    def test_visual_hints_hold_on_ties_conflicts_and_missing_equipment_evidence(self):
        suggest = local_parts.visual_hint
        scores={'a':(.8,0,True)}
        self.assertEqual(suggest(scores,set(),set(),False,1,True)['id'],'a')
        self.assertIsNone(suggest(scores,set(),set(),True,1,True))
        self.assertIsNone(suggest(scores,{'a'},{'a'},False,0,True))
        self.assertIsNone(suggest(dict(scores,b=(.79,.1,False)),{'a'},set(),False,0,True))
        self.assertIsNone(suggest({'a':(.8,0,False)},{'a'},set(),False,0,True))
        self.assertIsNone(local_parts.repeated_name(scores,set(),set(),False,1,True))

    def test_game_clock_survives_delayed_jpeg(self):
        with tempfile.TemporaryDirectory() as folder:
            rec=recordings.Recorder(Path(folder),lambda:'test',None,volatile=True)
            cap=recordings.MatchCapture(rec.root,'test')
            cap.clock_origin=1000
            group=cap._group('3-1',100)
            cap._save(group,'first',105,Image.new('RGB',(320,180)))
            path=cap.directory/'1-first.jpg'
            self.assertEqual(unit_evidence.exposure_time(group,'first',path),1105)
            self.assertEqual(unit_evidence.exposure_time({},'first',path),path.stat().st_mtime)

    def test_overlay_never_reports_recording_on_watch_or_stall(self):
        with tempfile.TemporaryDirectory() as folder:
            rec=recordings.Recorder(Path(folder),lambda:'test',None,volatile=True)
            self.assertEqual(rec.overlay_signal(),'idle')
            rec.active=True
            self.assertEqual(rec.overlay_signal(),'waiting')
            rec.current_match_id='sample'
            rec.signal_received=True
            rec.signal_since=10
            with patch('recordings.time.monotonic',return_value=12):
                self.assertEqual(rec.overlay_signal(),'live')
            with patch('recordings.time.monotonic',return_value=21):
                self.assertEqual(rec.overlay_signal(),'stalled')
            rec.reconnecting=True
            self.assertEqual(rec.overlay_signal(),'reconnecting')
            rec.capture_error='limit'
            self.assertEqual(rec.overlay_signal(),'error')
            rec.archive.problem='disk'
            self.assertEqual(rec.overlay_signal(),'archive')
            with rec.lock:
                self.assertIsNone(rec.overlay_signal())

    def test_growth_skips_duplicates_scouts_and_gaps(self):
        def row(stage,**more):
            return dict(stage=stage,review=dict(verdict='승리',**more))
        sample=[row('3-1'),row('3-1'),row('3-2',viewBlocked=True),row('3-3'),row('3-4'),
                dict(row('4-2'),captureGaps=[{}]),dict(stage='4-6',review=dict(verdict='패배'))]
        self.assertEqual(recordings.midgame_results(sample),'--W------L')

    def test_midgame_summary_holds_conflicting_combat_sources(self):
        group = dict(stage='3-1', frames=['opening','both-bars'], reviewFrames=['opening','both-bars'],
                     frameTimes={'opening':10,'both-bars':10},
                     review=dict(analysisProvider='local',factors=[dict(captureNumber=1)],verdict='패배',
                                 perspectives=[dict(number=1,view='내 실제 교전'),dict(number=2,view='정찰')]))
        self.assertEqual(recordings.midgame_results([group]),'----------')
        group['frameTimes']['both-bars']=10.1
        self.assertEqual(recordings.midgame_results([group]),'L---------')
        self.assertEqual(recordings.midgame_results([dict(group,streakEstimate={'verdict':'패배'})]),'----------')
        self.assertEqual(recordings.midgame_results([dict(group,captureUnavailable=True)]),'----------')

    def test_failed_growth_round_cannot_reappear_in_history_as_a_repeat_loss(self):
        for provider in ('local', 'cloud'):
            report = dict(analysisProvider=provider, verdict='패배', factors=[dict(captureNumber=1)],
                          perspectives=[dict(number=1,view='내 실제 교전')])
            loss = dict(index=10,stage='3-1',frames=['opening'],reviewFrames=['opening'],review=report)
            win = dict(loss,index=11,stage='3-2',review=dict(report,verdict='승리'))
            self.assertEqual(recordings.midgame_results([loss,win]),'LW--------')
            for bad in [
                    [dict(loss,reviewFailed=True)], [dict(loss,error='분석 실패')],
                    [dict(loss,stage='2-6'),loss], [dict(loss,review=dict(report,factors=[]))],
                    [dict(loss,review=dict(report,factors=[{}]))],
                    [dict(loss,review=dict(report,factors=[],perspectives=[dict(number=1,view='정찰')]))]]:
                with self.subTest(provider=provider, bad=bad):
                    self.assertEqual(recordings.midgame_results([*bad,win]),'-W--------')

    def test_restrict_api_to_local_app(self):
        with app.ThreadingHTTPServer(('127.0.0.1',0),app.ReviewHandler) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                def get(**headers):
                    conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=4)
                    conn.request('GET','/api/recordings',headers=headers)
                    r=conn.getresponse()
                    r.read()
                    conn.close()
                    return r
                self.assertEqual(get(Origin='https://example.org').status,403)
                self.assertEqual(get(**{'Sec-Fetch-Site':'same-site'}).status,403)
                r=get(**{'Sec-Fetch-Site':'same-origin'})
                self.assertEqual(r.status,200)
                self.assertEqual(r.getheader('Cross-Origin-Resource-Policy'),'same-origin')
                self.assertEqual(r.getheader('Cache-Control'),'no-store')
            finally:
                server.shutdown()
                worker.join(2)
