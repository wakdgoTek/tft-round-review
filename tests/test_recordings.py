import tempfile
import unittest
from pathlib import Path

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
        match.finish(True)
        self.recorder.configure(True, True, 'test-key')
        self.recorder._analyze(match, 'test-key')
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0][0]['details']['stage'], '2-1')
        self.assertIn('승리', str(self.recorder.match(match.id)))
        self.assertNotIn('test-key', self.recorder.settings.read_text(encoding='utf-8'))
