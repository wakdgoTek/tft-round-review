import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from PIL import Image

import app
import cloud_coach
from recordings import MatchCapture, Recorder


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
        self.assertTrue(match['groups'][1]['review']['coachFocus'])
        self.assertNotIn('_coach', json.dumps(match))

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
