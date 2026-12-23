import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image

from game_lifecycle import MatchLifecycle
from recordings import Recorder


def transition(context, second, phase):
    return (f'[2026.12.23-15.00.{second:02}:000][ 12]TFT: [{context}] '
            f'TFTLobbySubsystem_56: Entering LobbyState[ETFTLobbyState::{phase}]\n').encode()


class LifecycleTests(unittest.TestCase):
    def test_two_games_in_one_client_partial_lines_and_missing_log(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'TFT.log'
            tracker = MatchLifecycle(path)
            self.assertEqual(tracker.poll('12:900', 2), (None, None))
            path.write_bytes(transition('Standalone', 1, 'Frontend') + transition('Client', 2, 'InGame')[:-4])
            self.assertEqual(tracker.poll('12:900', 4), ('lobby', None))
            with path.open('ab') as stream:
                stream.write(transition('Client', 2, 'InGame')[-4:])
            phase, first = tracker.poll('12:900', 6)
            self.assertEqual(phase, 'game')
            with path.open('ab') as stream:
                stream.write(transition('Standalone', 10, 'EndOfGameSummary') + transition('Client', 21, 'InGame'))
            phase, second = tracker.poll('12:900', 8)
            self.assertEqual(phase, 'game')
            self.assertNotEqual(first, second)

    def test_result_seals_capture_without_closing_process(self):
        with tempfile.TemporaryDirectory() as folder:
            recorder = Recorder(Path(folder), lambda: '19.2', lambda *_: {})
            recorder.enabled = recorder.auto_analyze = True
            recorder.lifecycle = Mock()
            recorder.lifecycle.poll.side_effect = [('game', 'one')] * 3 + [('lobby', 'one'), ('lobby', 'one')]
            source, stage = Mock(), Mock()
            now = time.monotonic()
            source.read.side_effect = [(now, Image.new('RGB', (640, 360), 'white')),
                                       (now + 2, Image.new('RGB', (640, 360), 'white'))]
            source.closed.return_value = False
            stage.read.return_value = ('6-2', 2)
            backend = SimpleNamespace(window_session=lambda hwnd: '12:900', WindowFrames=Mock(return_value=source),
                                      StageReader=lambda: stage)
            recorder._capture(backend, 10)
            match = recorder.match(recorder.matches()[0]['id'])
            self.assertTrue(match['ended'] and match['autoPending'])
            self.assertEqual(match['captureSession'], '12:900/one')
            recorder._capture(backend, 10)
            backend.WindowFrames.assert_called_once()
            self.assertEqual(len(recorder.matches()), 1)
