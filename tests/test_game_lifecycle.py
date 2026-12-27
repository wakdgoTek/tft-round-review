import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from datetime import datetime

from PIL import Image

from game_lifecycle import MatchLifecycle
from recordings import MatchCapture, Recorder


def transition(context, second, phase):
    return (f'[2026.12.23-15.00.{second:02}:000][ 12]TFT: [{context}] '
            f'TFTLobbySubsystem_56: Entering LobbyState[ETFTLobbyState::{phase}]\n').encode()


def screen(name, season=19):
    return (f'[2026.12.26-12.44.56:967][804]TFT: [Standalone] BP_Mode_Frontend{season}_C_2147475094: '
            f'Exiting state [ETFTFrontendState::None], Entering state [ETFTFrontendState::{name}]\r\n').encode()


class LifecycleTests(unittest.TestCase):
    def test_party_and_unknown_postgame_transitions_preserve_pending_review(self):
        from session_store import SessionRoot
        with tempfile.TemporaryDirectory() as folder:
            rec = Recorder(Path(folder), lambda: '19.2', None)
            rec.enabled = True
            rec.root = SessionRoot(Path(folder))
            prior = rec.root.begin('previous') / 'example.jpg'
            prior.store(b'previous frame')
            rec.processing = ('previous', 1)
            rec.lifecycle = MatchLifecycle(Path(folder) / 'TFT.log')
            backend = SimpleNamespace(window_session=lambda hwnd: '12:900', WindowFrames=Mock(), StageReader=Mock())
            path = rec.lifecycle.path
            path.write_bytes(transition('Client', 1, 'InGame') + screen('Lobby')
                             + transition('Client', 10, 'EndOfGameInterstitial')
                             + transition('Client', 11, 'EndOfGameSummary'))
            _, first = rec.lifecycle.poll('12:900', force=True)
            result = rec.lifecycle.result
            self.assertTrue(first and result)
            for i, (name, state) in enumerate((('SocialMode', 'lobby'), ('FutureMode', None),
                                                ('Matchmaking', 'lobby'), ('SocialMode', 'lobby'))):
                with path.open('ab') as stream:
                    stream.write(transition('Standalone', 16+i, name))
                self.assertEqual(rec.lifecycle.poll('12:900', force=True), (state, first))
                for elapsed in (2, 90):
                    with patch('game_lifecycle.time.monotonic', return_value=time.monotonic()+elapsed):
                        rec._capture(backend, 1)
                self.assertEqual(rec.lifecycle.result, result)
                self.assertEqual(prior.read_bytes(), b'previous frame')
                self.assertEqual(rec._capture_generation, 0)
            backend.WindowFrames.assert_not_called()
            backend.StageReader.assert_not_called()
            with path.open('ab') as stream:
                stream.write(transition('Client', 31, 'InGame'))
            phase, second = rec.lifecycle.poll('12:900', force=True)
            self.assertEqual(phase, 'game')
            self.assertNotEqual(first, second)
            self.assertIsNone(rec.lifecycle.result)

    def test_late_log_with_stale_start_does_not_promote_window_probe(self):
        with tempfile.TemporaryDirectory() as folder:
            rec = Recorder(Path(folder), lambda: '19.2', None)
            rec.enabled = True
            rec.lifecycle = Mock()
            rec.lifecycle.poll.side_effect = [(None, None), (None, 'prior')]
            source, stage = Mock(), Mock()
            backend = SimpleNamespace(window_session=lambda hwnd: '12:900', WindowFrames=lambda hwnd: source,
                                      StageReader=lambda: stage)
            rec._capture(backend, 1)
            source.read.assert_not_called()
            source.close.assert_called_once()
            self.assertEqual(rec._capture_generation, 0)

    def test_home_without_lobby_subsystem_never_opens_capture_or_replaces_review(self):
        with tempfile.TemporaryDirectory() as folder:
            rec = Recorder(Path(folder), lambda: '19.2', None)
            rec.enabled = True
            rec.lifecycle = MatchLifecycle(Path(folder) / 'TFT.log')
            backend = SimpleNamespace(window_session=lambda hwnd: '12:900', WindowFrames=Mock(), StageReader=Mock())
            rec.beta = Mock(since=1)
            for i, name in enumerate(('Home', 'Journal', 'Home', 'Lobby')):
                with rec.lifecycle.path.open('ab') as stream:
                    stream.write(screen(name, 19+i))
                with patch('game_lifecycle.time.monotonic', return_value=100+i*120):
                    rec._capture(backend, 1)
                self.assertEqual(rec.lifecycle.lobby_phase, name.encode())
            backend.WindowFrames.assert_not_called()
            backend.StageReader.assert_not_called()
            rec.beta.schedule.assert_not_called()
            self.assertFalse(rec.matches())

    def test_frontend_signals_cannot_end_match_or_forge_result(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'TFT.log'
            tracker = MatchLifecycle(path)
            path.write_bytes(screen('Home') + transition('Client', 2, 'InGame') + screen('Lobby') + screen('Home'))
            self.assertEqual(tracker.poll('12:900', 2), ('game', '2026.12.23-15.00.02:000'))
            self.assertIsNone(tracker.result)
            with path.open('ab') as stream:
                stream.write(transition('Client', 20, 'EndOfGameSummary') + screen('Home'))
            self.assertEqual(tracker.poll('12:900', 4)[0], 'lobby')
            self.assertEqual(tracker.result, '2026.12.23-15.00.20:000')

    def test_partial_or_untrusted_frontend_text_and_old_sessions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'TFT.log'
            tracker = MatchLifecycle(path)
            line = screen('Home')
            path.write_bytes(b'other: ' + line + screen('Unknown') + line[:-4])
            self.assertEqual(tracker.poll('12:900', 2), (None, None))
            with path.open('ab') as stream:
                stream.write(line[-4:])
            self.assertEqual(tracker.poll('12:900', 4), ('lobby', None))
            future = int((time.time() + 11644473600 + 60) * 10_000_000)
            self.assertEqual(tracker.poll(f'13:{future}', 6), (None, None))
            self.assertEqual(tracker.poll(f'13:{future}', 7), (None, None))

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

    def test_startup_before_lobby_does_not_replace_previous_game_or_report_failure(self):
        from session_store import SessionRoot
        with tempfile.TemporaryDirectory() as folder:
            recorder = Recorder(Path(folder), lambda: '19.2', lambda *_: {})
            recorder.root = SessionRoot(Path(folder))
            prior = recorder.root.begin('previous') / 'example.jpg'
            prior.store(b'previous frame')
            recorder.enabled = True
            recorder.beta = Mock(since=1)
            recorder.lifecycle = Mock()
            recorder.lifecycle.poll.side_effect = [(None, None)] * 3 + [('lobby', None)]
            source, stage = Mock(), Mock()
            now = time.monotonic()
            frame = Image.new('RGB', (640, 360), 'white')
            source.read.side_effect = [(now, frame), (now + 19, frame)]
            source.closed.return_value = False
            stage.read.return_value = (None, None)
            backend = SimpleNamespace(window_session=lambda hwnd: '12:900', WindowFrames=lambda hwnd: source,
                                      StageReader=lambda: stage)
            recorder._capture(backend, 10)
            self.assertEqual(prior.read_bytes(), b'previous frame')
            self.assertEqual(recorder._capture_generation, 0)
            self.assertFalse(recorder.active)
            recorder.beta.schedule.assert_not_called()

    def test_startup_can_enter_game_by_stage_log_or_missing_log_fallback(self):
        for name, event, reading, delay in [
                ('stage', (None, None), '2-1', 3),
                ('log', ('game', 'start'), None, 3),
                ('timer', (None, None), None, 46)]:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                recorder = Recorder(Path(folder), lambda: '19.2', lambda *_: {})
                recorder.enabled = True
                recorder.lifecycle = Mock()
                recorder.lifecycle.poll.side_effect = [(None, None)] * 2 + [event] * 2 + [('lobby', None)]
                source, stage = Mock(), Mock()
                now = time.monotonic()
                frame = Image.new('RGB', (640, 360), 'white')
                source.read.side_effect = [(now + t, frame) for t in (0, delay, delay + 2)]
                source.closed.return_value = False
                stage.read.side_effect = [(None, None), (reading, 3), (reading, 1)]
                backend = SimpleNamespace(window_session=lambda hwnd: '12:900', WindowFrames=lambda hwnd: source,
                                          StageReader=lambda: stage)
                recorder._capture(backend, 10)
                self.assertEqual(recorder._capture_generation, 1)
                self.assertEqual(len(recorder.matches()), 1)
                match = recorder.match(recorder.matches()[0]['id'])
                self.assertTrue(match['ended'] and match['groups'])
                if reading:
                    self.assertEqual(match['groups'][0]['stage'], reading)
                if event[1]:
                    self.assertEqual(match['captureSession'], '12:900/start')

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


class RecoveryTests(unittest.TestCase):
    START = '2026.12.23-15.00.02:000'
    END = '2026.12.23-15.00.44:000'
    RECORD = '2026-12-23T15:00:04+00:00'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.log = self.folder/'TFT.log'
        self.log.write_bytes(transition('Client', 2, 'InGame'))
        self.backend = SimpleNamespace(window_session=lambda hwnd: '12:900', WindowFrames=Mock(), StageReader=Mock())
        self.now = datetime.fromisoformat('2026-12-23T15:01:00+00:00').timestamp()
        clock = patch('recordings.time.time', return_value=self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.recorder = self.restart()

    def restart(self):
        recorder = Recorder(self.folder, lambda: '19.2', Mock(return_value={'verdict':'미확인'}))
        recorder.lifecycle = MatchLifecycle(self.log)
        recorder.unit_review = Mock()
        return recorder

    def interrupted(self, mode='builtin'):
        capture = MatchCapture(self.recorder.root, '19.2', '12:900/' + self.START)
        capture.manifest['started'] = self.RECORD
        if mode:
            capture.manifest['resumeReview'] = mode
        for stamp in (100,102):
            capture.frame('3-2', stamp, Image.new('RGB', (640,360), 'white'))
        capture.finish(False)
        return capture

    def test_restart_after_capture_error_recovers_only_existing_frames_and_runs_builtin(self):
        source = self.backend.WindowFrames.return_value
        source.closed.return_value = False
        now = time.monotonic()
        source.read.side_effect = [(now+s, Image.new('RGB', (640,360), 'white')) for s in (0,2)] + [OSError()]
        self.backend.StageReader.return_value.read.return_value = ('3-2', 20)
        # The game log becomes available only after the first real sample.
        self.recorder.lifecycle = Mock()
        self.recorder.lifecycle.poll.side_effect = [(None,None)]*2 + [('game', self.START)]*2
        with patch('recordings.now_label', return_value=self.RECORD), self.assertRaises(OSError):
            self.recorder._capture(self.backend, 1)
        row, = self.recorder.matches()
        self.assertEqual(row['status'], 'interrupted')
        original = self.recorder.match(row['id'])
        self.assertEqual(original['captureSession'], '12:900/' + self.START)
        with self.log.open('ab') as file:
            file.write(transition('Client', 44, 'EndOfGameSummary') + transition('Client', 49, 'Frontend'))
        resumed = self.restart()
        resumed._capture(self.backend, 1)
        resumed._capture(self.backend, 1)
        self.backend.WindowFrames.assert_called_once()
        resumed.unit_review.assert_not_called()
        result = resumed.match(row['id'])
        self.assertEqual(result['groups'], original['groups'])
        self.assertTrue(result['autoPending'] and result['recoveredEnd'])
        self.assertEqual(datetime.fromisoformat(result['ended']).timestamp(), self.now-16)
        self.assertNotIn('resumeReview', result)
        resumed.analysis_worker.start()
        try:
            deadline = time.monotonic()+3
            while resumed.match(row['id'])['autoPending']:
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.02)
            resumed.analyze.assert_called_once()
            payload, key = resumed.analyze.call_args.args
            self.assertTrue(payload['builtin'] and payload['local'])
            self.assertFalse(payload['cloud'] or key)
        finally:
            resumed.stop()
            resumed.analysis_worker.join(timeout=2)

    def test_no_recovery_from_unrelated_old_or_ambiguous_results(self):
        capture = self.interrupted()
        path = capture.directory/'match.json'
        initial = path.read_bytes()
        for args in [('other',self.START,self.END), ('12:900','other',self.END),
                     ('12:900',self.START,None), ('12:900',self.START,'bad'),
                     ('12:900',self.START,self.START), ('12:900',self.START,'2026.12.23-15.02.00:000')]:
            self.recorder._recover_result(*args)
        with patch('recordings.time.time',return_value=self.now+86400):
            self.recorder._recover_result('12:900',self.START,self.END)
        with self.log.open('ab') as stream:
            stream.write(transition('Client',44,'Frontend'))
        self.recorder._capture(self.backend, 1)
        self.assertEqual(initial, path.read_bytes())
        self.backend.WindowFrames.assert_not_called()
        self.recorder.unit_review.assert_not_called()

    def test_preexisting_manifests_and_manual_or_external_review_are_not_auto_queued(self):
        for mode, provider, auto in [(None,'builtin',True), ('manual','builtin',True), ('builtin','cloud',True),
                                     ('builtin','openai',True), ('builtin','builtin',False)]:
            with self.subTest(mode=mode, provider=provider, auto=auto), tempfile.TemporaryDirectory() as tmp:
                self.folder = Path(tmp)
                self.recorder = self.restart()
                cap = self.interrupted(mode)
                self.recorder.provider, self.recorder.auto_analyze = provider, auto
                self.recorder._recover_result('12:900', self.START, self.END)
                m = self.recorder.match(cap.id)
                self.assertEqual(m['status'], 'complete' if mode else 'interrupted')
                self.assertFalse(m['autoPending'])
                self.recorder.analyze.assert_not_called()

    def test_in_flight_review_is_not_overwritten(self):
        cap = self.interrupted()
        rec = self.recorder
        rec.processing = cap.id, 1
        rec._recover_result('12:900', self.START, self.END)
        self.assertEqual(rec.match(cap.id)['status'], 'interrupted')
        rec.processing = None
        rec.pending[cap.id] = {1:''}
        rec._recover_result('12:900', self.START, self.END)
        self.assertEqual(rec.match(cap.id)['status'], 'interrupted')
        rec.pending.clear()
        rec._recover_result('12:900', self.START, self.END)
        self.assertEqual(rec.match(cap.id)['status'], 'complete')

    def test_duplicate_session_ids_cannot_resume_or_claim_the_result(self):
        a,b = self.interrupted(), self.interrupted()
        rec = self.recorder
        self.assertIsNone(rec._unfinished_session('12:900/' + self.START))
        rec._recover_result('12:900', self.START, self.END)
        for row in rec.matches():
            self.assertIn(row['id'], (a.id,b.id))
            self.assertNotIn('captureSession', row)
            self.assertEqual(row['status'], 'interrupted')

    def test_recovery_queued_before_provider_switch_never_uses_remote_review(self):
        rec = self.recorder
        cap = self.interrupted()
        rec._recover_result('12:900', self.START, self.END)
        self.assertTrue(rec.match(cap.id)['autoPending'])
        rec.configure(True, True, '', provider='cloud')
        rec.analysis_wake.clear()
        def stop(*_):
            rec.shutdown.set()
        with patch.object(rec, '_cloud_batch', side_effect=stop) as remote, \
                patch.object(rec.analysis_wake, 'wait', side_effect=stop):
            rec._review_queue()
        remote.assert_not_called()
        rec.analyze.assert_not_called()
