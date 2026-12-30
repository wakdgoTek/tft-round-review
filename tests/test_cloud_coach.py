import io
import json
import tempfile
import time
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from PIL import Image

import app
import cloud_coach
from recordings import MatchCapture, Recorder, _check_coach_focus, read_json, write_json


class CloudCoachTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

        def analyze(payload, key):
            self.assertFalse(key)
            self.assertTrue(payload['cloud'])
            return app.analyze_review(payload, key, recorded=True, cloud=True)

        self.recorder = Recorder(self.root, lambda: '19.2', analyze)
        self.assertTrue(self.recorder.enabled)
        self.recorder.configure(True, True, '', provider='cloud')
        m = MatchCapture(self.recorder.root, '19.2')
        for i, stage in enumerate(('3-1', '3-2')):
            for t in (0, 3):
                m.frame(stage, 100 + i*40 + t, Image.new('RGB', (640, 360)))
        m.finish(True, auto_analyze=True)
        self.identifier = m.id
        self.bars = ([(350, 110), (410, 180)], [(260, 50), (300, 55)])

    def test_batched_numbers_only(self):
        with patch('board_cues.markers', return_value=self.bars), patch('cloud_coach.build_opener') as opener, \
                patch('app.request_review') as paid, patch('local_ai.generate') as gpu:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value = b'{"focus":1,"picks":["A","B"]}'
            self.recorder._cloud_batch(self.identifier, [1, 2])
            paid.assert_not_called()
            gpu.assert_not_called()
            opener.return_value.open.assert_called_once()
            rows = json.loads(opener.return_value.open.call_args.args[0].data)
            self.assertEqual([r[0] for r in rows], [31, 32])
            self.assertTrue(all(len(r) == 9 and all(type(n) is int for n in r) for r in rows))
        match = self.recorder.match(self.identifier)
        self.assertFalse(match['autoPending'])
        self.assertEqual(match['groups'][1]['review']['verdict'], '판단 보류')
        self.assertTrue(match['groups'][1]['review']['coachFocus'])
        self.assertNotIn('_coach', json.dumps(match))

    def test_cloud_focus_checks_the_whole_recording_before_saving(self):
        path = self.recorder.root / self.identifier / 'match.json'
        original = read_json(path, {})
        for case in ('duplicate_stage', 'duplicate_index', 'gap'):
            with self.subTest(case=case), patch('board_cues.markers', return_value=self.bars), \
                    patch('cloud_coach.predict', return_value=(['A','B'], 1)) as predict:
                match = deepcopy(original)
                if case == 'gap':
                    # The selected frame itself is intact despite a later outage.
                    match['groups'][1]['captureGaps'] = [dict(after=3, seconds=9)]
                else:
                    # This older review is not part of the current cloud batch.
                    match['groups'].append(dict(index=2 if case == 'duplicate_index' else 3,
                                                stage='3-2' if case == 'duplicate_stage' else '3-3',
                                                review=dict(verdict='판단 보류'), frames=[]))
                write_json(path, match)
                self.recorder._cloud_batch(self.identifier, [1, 2])
                predict.assert_called_once()
                reports = [g['review'] for g in read_json(path, {})['groups'][:2]]
                self.assertTrue(all(r['factors'] and r['adjustments'] for r in reports))
                self.assertFalse(any(r['coachFocus'] for r in reports))

    def test_focus_needs_a_clear_player_fight_even_on_retry(self):
        fight = dict(number=1, view='내 실제 교전')
        for group_changes, report_changes in [
                (dict(stage='3-7'), {}), (dict(stage=None), {}),
                (dict(captureUnavailable=True), {}), (dict(reviewFailed=True), {}),
                (dict(error='오류'), {}), (dict(frames=[]), {}),
                (dict(unreadableFrames=['opening']), {}), (dict(compactShopFrames=['opening']), {}),
                ({}, dict(viewBlocked=True)), ({}, dict(factors=[])), ({}, dict(perspectives=[])),
                ({}, dict(perspectives=[fight, dict(number=2, view='정찰')])),
                ({}, dict(perspectives=[dict(fight, visibleStage='3-1')]))]:
            with self.subTest(group=group_changes, report=report_changes):
                report = dict(coachFocus=True, verdict='패배', factors=[dict(captureNumber=1)],
                              perspectives=[fight, dict(number=2, view='내 결과 화면')])
                group = dict(stage='3-2', index=1, frames=['opening','last'],
                             reviewFrames=['opening','last'], review=report)
                group.update(group_changes)
                report.update(report_changes)
                _check_coach_focus([group])
                self.assertFalse(report['coachFocus'])
                self.assertEqual(report['verdict'], '패배')

    def test_local_preparation_failure_does_not_send_that_round(self):
        prepare = self.recorder._prepare_group
        def fail_once(identifier, match, group, key):
            if group['index'] == 1:
                raise KeyError('private context')
            return prepare(identifier, match, group, key)
        with patch.object(self.recorder,'_prepare_group',side_effect=fail_once), \
                patch('cloud_coach.complete') as complete:
            self.recorder._cloud_batch(self.identifier, [1,2])
        self.assertEqual(len(complete.call_args.args[0]), 1)
        match = self.recorder.match(self.identifier)
        self.assertFalse(match['autoPending'])
        self.assertTrue(match['groups'][0]['reviewFailed'])
        self.assertTrue(match['groups'][1]['review'])
        self.assertNotIn('private context', str(match))

    def test_interrupted_batch_never_keeps_a_partial_online_pick(self):
        options={'전열 조정':('이동','확인'),'첫 타깃 확인':('후열','첫 공격')}
        risks={'전열 조정':'전열','첫 타깃 확인':'후열 노출'}
        sample=dict(analysisProvider='cloud',gear={'capture':1},_coach=cloud_coach.prepare(
            '3-1',0,None,[1],[2],[3],options,risks,1))
        def interrupt(reports):
            reports[0]['gear']['priority']='F'
            reports[0]['coachFocus']=True
            reports[0].pop('_coach')
            raise RuntimeError('private details')
        reports=[deepcopy(sample),deepcopy(sample)]
        with patch.object(cloud_coach,'complete',side_effect=interrupt) as server:
            saved=cloud_coach.finish_recording(reports,volatile_auto=True)
        server.assert_called_once()
        self.assertEqual(saved[0],saved[1])
        self.assertEqual(saved[0]['gear'],{'capture':1})
        self.assertEqual(saved[0]['factors'][0]['title'],'첫 타깃 확인')
        self.assertNotIn('_coach',str(saved))
        self.assertFalse(saved[0]['coachFocus'])

    def test_quota_does_not_consume_recordings_or_change_provider(self):
        with patch('board_cues.markers', return_value=self.bars), patch('cloud_coach.build_opener') as opener:
            opener.return_value.open.side_effect = HTTPError(cloud_coach.URL, 429, 'capacity', {}, io.BytesIO(b'{"error":"capacity"}'))
            self.recorder.analysis_worker.start()
            try:
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline and self.recorder.matches()[0]['autoPending']:
                    time.sleep(.025)
            finally:
                self.recorder.stop()
                self.recorder.analysis_worker.join(2)
        match = self.recorder.match(self.identifier)
        self.assertFalse(match['autoPending'])
        self.assertIn('무료 한도', match['analysisError'])
        self.assertTrue(all(g['frames'] and not g['review'] for g in match['groups']))
        self.assertEqual(self.recorder.provider, 'cloud')
        self.recorder.queue_review(self.identifier, None, '')
        self.assertEqual(len(self.recorder.pending[self.identifier]), 2)

    def test_no_cloud_call_for_missing_frames_and_other_round_still_runs(self):
        record = self.recorder.match(self.identifier)
        for slot in record['groups'][0]['frames']:
            (self.recorder.root/self.identifier/f'1-{slot}.jpg').write_bytes(b'bad')
        with patch('cloud_coach.complete') as complete:
            self.recorder._cloud_batch(self.identifier, [1])
            complete.assert_not_called()
            failed = self.recorder.match(self.identifier)
            self.assertTrue(failed['autoPending'])
            self.assertTrue(failed['groups'][0]['captureUnavailable'])
            self.recorder._cloud_batch(self.identifier, [2])
            complete.assert_called_once()
        finished = self.recorder.match(self.identifier)
        self.assertFalse(finished['autoPending'])
        self.assertTrue(finished['groups'][1]['review'])
        self.assertIn('1개 구간', finished['analysisError'])
