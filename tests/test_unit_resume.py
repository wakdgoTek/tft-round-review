"""Deterministic handoffs between recording, round review and local evidence."""
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from recordings import MatchCapture, Recorder, read_json, recognition_key, write_json


class EvidenceResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.analyze = Mock(return_value={'verdict': '승리', 'factors': [{'captureNumber': 1}]})
        self.rec = self.recorder()
        self.game = MatchCapture(self.rec.root, '19.2')
        for stamp in (100, 103):
            self.game.frame('3-2', stamp, Image.new('RGB', (640, 360), 'white'))
        self.game.finish(True, auto_analyze=True)
        self.identifier = self.game.id

    def recorder(self):
        return Recorder(self.root, lambda: '19.2', self.analyze)

    def ticket(self):
        self.rec._review_saved(self.identifier, 1, '', provider='builtin')
        version = recognition_key(self.rec.match(self.identifier))
        self.rec._set_unit_resume([self.identifier, version])
        return version

    def test_new_game_during_final_round_resumes_locally_without_repeating_review(self):
        rec = self.rec
        def finish(*_):
            with rec.lock:
                rec.active = True
            return self.analyze.return_value
        self.analyze.side_effect = finish
        def pause(*_):
            self.assertTrue(rec.active)
            self.assertEqual(rec.status()['unitPending'], self.identifier)
            self.assertFalse(rec.match(self.identifier)['autoPending'])
            self.assertIsNone(rec.status()['analysis'])
            rec.unit_review.assert_not_called()
            rec.active = False

        def identify(identifier):
            self.assertEqual(identifier, self.identifier)
            self.assertEqual(rec.status()['analysis']['phase'], 'units')
            rec.shutdown.set()
            return {'groups': {}}

        rec.unit_review = Mock(side_effect=identify)
        with patch.object(rec.analysis_wake, 'wait', side_effect=pause):
            rec._review_queue()
        self.analyze.assert_called_once()
        rec.unit_review.assert_called_once_with(self.identifier)
        self.assertIsNone(rec.status()['unitPending'])

    def test_back_to_back_capture_keeps_both_games_and_never_repeats_round_requests(self):
        rec = self.rec
        calls = []
        second = None
        def local(identifier, snapshot_only=False):
            nonlocal second
            calls.append((identifier, snapshot_only))
            if len(calls) == 1:
                # A second client starts and finishes before the interrupted
                # vision pass returns. The generation must still invalidate it.
                source, reader = Mock(), Mock()
                now = time.monotonic()
                source.read.side_effect = [(now+t, Image.new('RGB', (640, 360), 'white')) for t in (0, 2)]
                source.closed.side_effect = [False, True]
                reader.read.return_value = ('2-1', 26)
                backend = SimpleNamespace(window_session=lambda _: 'session2', WindowFrames=lambda _: source,
                                          StageReader=lambda: reader, find_tft_window=lambda: None)
                with patch.object(rec, '_reopen', return_value=None):
                    rec._capture(backend, 1)
                second, = [g['id'] for g in rec.matches() if g['id'] != self.identifier]
                self.assertEqual(rec.match(second)['groups'][0]['stage'], '2-1')
                return {}
            if identifier == second and not snapshot_only:
                rec.shutdown.set()
            return {'groups': {}}

        rec.unit_review = local
        with patch.object(rec.analysis_wake, 'wait', side_effect=AssertionError('lost queued work')):
            rec._review_queue()
        self.assertEqual(calls, [(self.identifier, False), (second, True), (self.identifier, False), (second, False)])
        self.assertEqual(self.analyze.call_count, 2)
        self.assertEqual([c.args[0]['details']['stage'] for c in self.analyze.call_args_list], ['3-2', '2-1'])
        self.assertTrue(all(c.args[0]['builtin'] and not c.args[1] for c in self.analyze.call_args_list))
        self.assertTrue(all(g['status'] == 'complete' and g['analyzed'] == 1 and g['captures'] >= 2
                            for g in rec.matches()))
        self.assertIsNone(rec.status()['unitPending'])

    def test_restart_after_vision_yields_only_replays_the_local_pass(self):
        version = self.ticket()
        def switch(_):
            self.rec.active = True
            return {}
        self.rec.unit_review = Mock(side_effect=switch)
        self.assertTrue(self.rec._run_unit_task())
        self.assertFalse(self.rec._run_unit_task())
        self.assertEqual(read_json(self.rec._resume_path, None), [self.identifier, version])
        self.rec.stop()

        fresh = self.recorder()
        fresh.configure(True, False, 'never-send', provider='openai')
        fresh.unit_review = Mock(return_value={'groups': {}})
        self.assertEqual(fresh.status()['unitPending'], self.identifier)
        self.assertTrue(fresh._run_unit_task())
        self.assertFalse(fresh._run_unit_task())
        fresh.unit_review.assert_called_once_with(self.identifier)
        self.analyze.assert_called_once()
        self.assertNotIn(version, json.dumps(fresh.status()))
        self.assertIsNone(self.recorder().status()['unitPending'])

    def test_rapid_capture_cycle_cannot_erase_interrupted_pass(self):
        self.ticket()
        def cycle(_):
            self.rec._capture_generation += 1
            return {}
        self.rec.unit_review = Mock(side_effect=cycle)
        self.rec._run_unit_task()
        self.assertEqual(self.rec.status()['unitPending'], self.identifier)
        # An empty result with no intervening game must not loop forever.
        self.rec.unit_review.side_effect = None
        self.rec.unit_review.return_value = {}
        self.assertTrue(self.rec._run_unit_task())
        self.assertFalse(self.rec._run_unit_task())
        self.assertIsNone(self.rec.status()['unitPending'])

    def test_invalid_or_superseded_tickets_do_not_run(self):
        version = self.ticket()
        for invalid in (True, ['bad', version], [self.identifier, 'short'], [self.identifier, version, 2]):
            write_json(self.rec._resume_path, invalid)
            self.assertFalse(self.recorder()._run_unit_task())
        write_json(self.rec._resume_path, [self.identifier, version])
        path = self.game.directory / 'match.json'
        match = read_json(path, None)
        match['groups'][0]['viewBreaks'] = [2]
        write_json(path, match)
        fresh = self.recorder()
        fresh.unit_review = Mock()
        self.assertTrue(fresh._run_unit_task())
        fresh.unit_review.assert_not_called()
        self.assertFalse(fresh._run_unit_task())
        self.assertIsNone(self.recorder().status()['unitPending'])

    def test_slow_snapshot_never_holds_capture_lock_and_retries_only_after_play(self):
        rec = self.rec
        self.ticket()
        newer = MatchCapture(rec.root, '19.2')
        rec._snapshots[newer.id] = None
        started, release = threading.Event(), threading.Event()
        def slow(*args, **kwargs):
            started.set()
            release.wait(3)
        rec.unit_review = Mock(side_effect=slow)
        thread = threading.Thread(target=rec._run_unit_task)
        thread.start()
        try:
            self.assertTrue(started.wait(2))
            self.assertTrue(rec.lock.acquire(timeout=1))
            try:
                rec.active = True
            finally:
                rec.lock.release()
            self.assertEqual(rec.status()['analysis']['phase'], 'snapshot')
            for t in (0, 3):
                newer.frame('2-1', 200+t, Image.new('RGB', (640, 360), 'white'))
            self.assertEqual(rec.match(newer.id)['groups'][0]['stage'], '2-1')
        finally:
            release.set()
            thread.join(timeout=2)
        self.assertFalse(thread.is_alive())
        self.assertFalse(rec._run_unit_task())
        rec.active = False
        rec.unit_review.side_effect = None
        self.assertTrue(rec._run_unit_task())
        rec.unit_review.assert_called_with(newer.id, snapshot_only=True)
        self.assertTrue(rec._run_unit_task())
        rec.unit_review.assert_called_with(self.identifier)
        self.assertFalse(rec._run_unit_task())

    def test_disk_error_still_resumes_in_memory_without_exposing_paths(self):
        with patch('recordings.write_json', side_effect=OSError('private folder')):
            self.rec._set_unit_resume([self.identifier, 'b'*64])
        self.assertEqual(self.rec.status()['unitPending'], self.identifier)
        self.assertNotIn('private folder', self.rec.status()['message'])
        self.assertIn('저장하지 못했습니다', self.rec.status()['message'])
