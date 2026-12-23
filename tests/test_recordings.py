import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from PIL import Image

from recordings import MatchCapture, Recorder


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.requests = []
        self.recorder = Recorder(self.root, lambda: '19.2', self.analyze)

    def analyze(self, payload, key):
        self.requests.append((payload, key))
        return {'verdict': '승리'}

    @staticmethod
    def image():
        return Image.new('RGB', (640, 360), '#634e3e')

    def test_confirmed_rounds_are_readable_during_recording_and_after_interruption(self):
        match = MatchCapture(self.recorder.root, '19.2')
        match.frame('2-1', 100, self.image())
        match.frame('2-1', 103, self.image())
        match.frame('2-2', 106, self.image())
        match.frame('2-1', 109, self.image())
        self.assertEqual([group['stage'] for group in match.groups], ['2-1'])
        self.recorder.current_match_id = match.id
        self.assertEqual(self.recorder.matches()[0]['status'], 'recording')
        self.assertTrue(self.recorder.image(match.id, 1, 'first').startswith(b'\xff\xd8'))
        restarted = Recorder(self.root, lambda: '19.2', self.analyze)
        self.assertEqual(restarted.matches()[0]['status'], 'interrupted')
        self.assertEqual(restarted.matches()[0]['captures'], 2)
        match.finish(True)
        self.assertEqual(self.recorder.matches()[0]['rounds'], 1)
        self.assertEqual(self.recorder.matches()[0]['status'], 'complete')
        self.assertTrue(self.recorder.image(match.id, 1, 'first').startswith(b'\xff\xd8'))
        self.assertIsNone(self.recorder.image(match.id, 1, '../first'))

    def test_analysis_skips_unidentified_time_buckets(self):
        match = MatchCapture(self.recorder.root, '19.2')
        match.frame(None, 100, self.image())
        match.frame('2-1', 103, self.image())
        match.frame('2-1', 106, self.image())
        match.finish(True, auto_analyze=True)
        self.recorder.configure(True, True, 'test-key')
        self.recorder.analysis_worker.start()
        self.addCleanup(self.stop_review_worker)
        self.wait_for(lambda: self.recorder.matches()[0]['analyzed'] == 1)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0][0]['details']['stage'], '2-1')
        self.assertIn('승리', str(self.recorder.match(match.id)))
        self.assertNotIn('test-key', self.recorder.settings.read_text(encoding='utf-8'))

    def test_local_worker_defers_during_capture_and_never_passes_a_key(self):
        match = MatchCapture(self.recorder.root, '19.2')
        match.frame('3-6', 102, self.image())
        match.frame('3-6', 105, self.image())
        match.finish(True)
        self.recorder.configure(True, False, '', provider='local')
        self.assertTrue(Recorder(self.root, lambda: '', self.analyze).local_ai)
        self.recorder.active = True
        self.recorder.queue_review(match.id, 1, '')
        self.recorder.analysis_worker.start()
        self.addCleanup(self.stop_review_worker)
        time.sleep(.1)
        self.assertEqual(self.requests, [])
        self.recorder.active = False
        self.recorder.analysis_wake.set()
        self.wait_for(lambda: len(self.requests) == 1)
        self.assertTrue(self.requests[0][0]['local'])
        self.assertEqual(self.requests[0][1], '')

    def wait_for(self, predicate):
        deadline = time.monotonic() + 4
        while not predicate():
            self.assertLess(time.monotonic(), deadline, 'recording analysis did not complete')
            time.sleep(.02)

    def stop_review_worker(self):
        self.recorder.stop()
        self.recorder.analysis_worker.join(timeout=2)

    def test_preserves_transition_candidates_and_can_continue_same_game(self):
        match = MatchCapture(self.recorder.root, '19.2', '100:123')
        for stamp, remaining in [(100, 35), (102, 33), (109, 26), (125, 10), (130, 5), (132, 3),
                                 (134, 1), (135, 0), (138, 0), (141, None), (150, None)]:
            match.frame('3-1', stamp, self.image(), remaining)
        row = self.recorder.match(match.id)['groups'][0]
        for frame in ('planning', 'opening', 'opening-alt', 'opening-late', 'last'):
            self.assertIn(frame, row['frames'])
            self.assertTrue(self.recorder.image(match.id, 1, frame).startswith(b'\xff\xd8'))
        self.assertEqual(row['frameTimes']['opening'], 35)
        self.assertIsNone(self.recorder._unfinished_session('100:456'))
        resumed = MatchCapture(self.recorder.root, '19.2', '100:123', self.recorder._unfinished_session('100:123'))
        resumed.frame('3-2', 154, self.image())
        resumed.frame('3-2', 156, self.image())
        self.assertEqual([row['stage'] for row in self.recorder.match(match.id)['groups']], ['3-1', '3-2'])

    def test_finished_match_remains_complete_when_capture_cleanup_fails(self):
        test = self

        class Source:
            def __init__(self, _hwnd):
                self.samples = iter([(100, test.image()), (102, test.image())])
                self.ended = False

            def read(self, timeout):
                sample = next(self.samples, None)
                self.ended = sample is None
                return sample

            def closed(self):
                return self.ended

            def close(self):
                raise RuntimeError('capture source closed')

        class Reader:
            engine = True

            def read(self, _image):
                return '2-1', 26

            def close(self):
                raise RuntimeError('OCR handle closed')

        class Backend:
            WindowFrames = Source
            StageReader = Reader
            window_session = staticmethod(lambda _: '100:123')
            find_tft_window = staticmethod(lambda: None)

        self.recorder.configure(True, True, '')
        with patch.object(self.recorder, '_reopen', return_value=None), patch('recordings.time.monotonic', return_value=102):
            self.recorder._capture(Backend, 10)
        summary, = self.recorder.matches()
        self.assertEqual(summary['status'], 'complete')
        self.assertTrue(summary['autoPending'])
        self.assertGreater(summary['captures'], 0)

    def test_failed_automatic_analysis_can_retry_old_round_and_save_result(self):
        match = MatchCapture(self.recorder.root, '19.2')
        match.frame('3-1', 100, self.image())
        match.frame('3-1', 102, self.image())
        match.finish(True, auto_analyze=True)

        def expired(_payload, _key):
            raise HTTPError('https://api.openai.com/v1/responses', 401, 'Invalid key', {}, None)

        self.recorder.analyze = expired
        self.recorder.configure(True, True, 'expired-key')
        self.recorder.analysis_worker.start()
        self.addCleanup(self.stop_review_worker)
        self.wait_for(lambda: bool(self.recorder.matches()[0]['analysisError']))
        self.assertFalse(self.recorder.matches()[0]['autoPending'])
        self.assertIn('새 키', self.recorder.matches()[0]['analysisError'])
        self.recorder.analyze = self.analyze
        self.recorder.queue_review(match.id, 1, 'new-key')
        self.wait_for(lambda: self.recorder.matches()[0]['analyzed'] == 1)
        self.assertEqual(self.requests[0][1], 'new-key')
