import errno
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from capture_windows import frame_rgb
from recordings import LOW_SPACE_BYTES, MatchCapture, Recorder, capture_failure, has_frame_content, review_frames, earlier_frames


class CaptureSignalTests(unittest.TestCase):
    def test_source_restart_splits_only_an_observed_gap_in_the_same_round(self):
        for delay, expected in ((7, False), (8, True), (22, True)):
            with self.subTest(delay=delay), tempfile.TemporaryDirectory() as folder:
                rec = Recorder(Path(folder), lambda: '19.2', Mock())
                game = MatchCapture(rec.root, '19.2', 'client/start')
                def put(capture, t):
                    capture.frame('3-2', t, Image.new('RGB', (640, 360), 'white'))
                for t in (100, 102, 120, 121):
                    put(game, t)
                game.finish(False)
                # The last received frame was not a saved JPEG. Do not
                # inflate the gap using the time of the planning slot.
                resumed = Recorder(Path(folder), lambda: '19.2', Mock())
                prior = resumed._unfinished_session('client/start')
                self.assertEqual(prior['resumeAfter'], 21)
                self.assertNotIn(21, prior['groups'][0]['frameTimes'].values())
                self.assertIsNone(resumed._unfinished_session('client/other'))
                again = MatchCapture(resumed.root, '19.2', 'client/start', prior)
                for t in (121+delay, 124+delay):
                    put(again, t)
                again.finish(True)
                saved = resumed.match(game.id)
                self.assertNotIn('resumeAfter', saved)
                group, = saved['groups']
                self.assertEqual('captureGaps' in group, expected)
                if expected:
                    self.assertEqual(group['captureGaps'], [dict(after=21, seconds=delay)])
                    chosen = review_frames(group)
                    self.assertTrue(chosen)
                    self.assertTrue(all(group['frameTimes'][s] > 21 for s in chosen))

    def test_legacy_interruption_does_not_guess_gap_from_saved_images(self):
        with tempfile.TemporaryDirectory() as folder:
            rec = Recorder(Path(folder), lambda: '19.2', Mock())
            game = MatchCapture(rec.root, '19.2', 'client/start')
            for t in (100, 102):
                game.frame('3-2', t, Image.new('RGB', (640, 360), 'white'))
            game.finish(False)
            for marker in (None, 'broken', -1, True, float('nan')):
                prior = rec._unfinished_session('client/start')
                prior['resumeAfter'] = marker
                again = MatchCapture(rec.root, '19.2', 'client/start', prior)
                again.frame('3-2', 135, Image.new('RGB', (640, 360), 'white'))
                self.assertNotIn('captureGaps', again.groups[-1])

    def test_packed_and_padded_frame_outlive_native_buffer(self):
        for stride in (5, 8):
            raw = np.arange(3 * stride * 4, dtype=np.uint8).reshape(3, stride, 4)
            buf = raw[:, :5, :]
            expected = Image.frombytes('RGB', (5, 3), buf.tobytes(), 'raw', 'BGRX')
            result = frame_rgb(SimpleNamespace(width=5, height=3, frame_buffer=buf))
            raw.fill(0)
            self.assertEqual(result.tobytes(), expected.tobytes())

    def test_black_and_dark_frames_keep_the_original_bounds(self):
        for point, ok in [(None, False), ((2, 2), True), ((0, 0), False),
                          ((6, 6), False), ((5, 6), True), ((4, 4), True)]:
            frame = Image.new('RGB', (9, 10))
            if point:
                frame.putpixel(point, (0, 0, 1))
            self.assertEqual(has_frame_content(frame), ok)
        with patch.object(frame, 'crop', side_effect=AssertionError('unexpected allocation')):
            frame.putpixel((4, 5), (0, 1, 0))
            self.assertTrue(has_frame_content(frame))

    def test_gap_selects_one_continuous_fight_without_destroying_the_raw_frames(self):
        times = {'first':0, 'planning':18, 'both-bars':28, 'opening-alt':30, 'last':44}
        group = dict(frames=list(times), frameTimes=times,
                     captureGaps=[dict(after=18, seconds=10), dict(after=31, seconds=12)])
        self.assertEqual(review_frames(group), ['both-bars', 'opening-alt'])
        self.assertEqual(review_frames(group, ['both-bars']), ['opening-alt'])
        self.assertEqual(review_frames(group, ['both-bars','opening-alt']), ['first','planning'])
        self.assertFalse(list(earlier_frames(None, group, ['both-bars'])))
        self.assertEqual(group['frames'], list(times))
        group['captureGaps'].append(None)
        self.assertEqual(review_frames(group), [])

    def test_space_warning_is_throttled_advisory_and_recovers(self):
        with tempfile.TemporaryDirectory() as folder, patch('recordings.time.monotonic') as now, \
                patch('recordings.shutil.disk_usage') as usage:
            recorder = Recorder(Path(folder), lambda: '19.2', Mock())
            usage.side_effect = [SimpleNamespace(free=LOW_SPACE_BYTES-1), OSError(),
                                 SimpleNamespace(free=LOW_SPACE_BYTES)]
            for stamp, low in [(0, True), (59, True), (60, True), (119, True), (120, False)]:
                now.return_value = stamp
                recorder._check_space()
                self.assertEqual(recorder.status()['lowSpace'], low)
                self.assertTrue(recorder.enabled)
            self.assertEqual(usage.call_count, 3)
            self.assertFalse(recorder.root.exists())

    def test_disk_failure_is_distinct_from_window_failure_and_contains_no_paths(self):
        self.assertIn('쓰기 권한', capture_failure(PermissionError(13, 'denied', 'private.jpg')))
        self.assertIn('캡처 권한', capture_failure(PermissionError(13, 'denied')))
        with tempfile.TemporaryDirectory() as folder, patch('capture_windows.find_tft_window',return_value=1):
            recorder = Recorder(Path(folder), lambda: '19.2', Mock())
            failure = OSError(errno.ENOSPC, 'private message', 'private.jpg')
            with patch.object(recorder, '_capture', side_effect=failure), \
                    patch.object(recorder, '_wait', side_effect=lambda _: recorder.shutdown.set()):
                recorder._run()
            status = recorder.status()
            self.assertFalse(status['active'])
            self.assertIn('저장 공간', status['captureError'])
            self.assertNotIn('private', str(status))
            self.assertFalse(recorder.configure(False, False, '')['captureError'])

    def test_signals_track_real_frames_through_blackout_and_reconnection(self):
        with tempfile.TemporaryDirectory() as folder, patch('recordings.time.monotonic') as now:
            recorder = Recorder(Path(folder), lambda: '19.2', Mock())
            recorder.unit_review = Mock()
            recorder.capture_error = 'previous failure'
            first, second, reader = Mock(), Mock(), Mock()
            backend = SimpleNamespace(window_session=lambda _: '1:2', WindowFrames=lambda _: first,
                                      StageReader=lambda: reader, find_tft_window=lambda: None)
            reader.read.return_value = ('3-2', 27)
            first.closed.return_value = second.closed.return_value = False
            now.return_value = 100
            observed = []
            def observe():
                info = recorder.status()['captureSignal']
                observed.append((info['state'], info['seconds'], info['received']))

            def frames(script):
                for stamp, color in script:
                    now.return_value = stamp
                    observe()
                    yield stamp, Image.new('RGB', (640, 360), color)
                recorder.enabled = False
                yield None

            first.read.side_effect = frames([(101, 'black'), (103, 'white'), (105, 'white'),
                                             (114, 'black'), (123, 'black')])
            second.read.side_effect = frames([(124, 'black'), (126, 'white'), (127, 'white')])
            with patch.object(recorder, '_reopen', return_value=second) as reconnect:
                recorder._capture(backend, 1)
            reconnect.assert_called_once()
            self.assertEqual(observed, [('waiting', 1, False), ('waiting', 3, False),
                                        ('receiving', 2, True), ('stalled', 9, True),
                                        ('stalled', 18, True), ('reconnecting', 19, True),
                                        ('reconnecting', 21, True), ('receiving', 1, True)])
            self.assertEqual(reader.read.call_count, 4)
            self.assertIsNone(recorder.status()['captureSignal'])
            self.assertFalse(recorder.status()['captureError'])
            row, = recorder.matches()
            self.assertEqual(row['rounds'], 1)
            match = recorder.match(row['id'])
            self.assertNotIn('captureSignal', match)
            self.assertEqual(match['groups'][0]['captureGaps'], [dict(after=2, seconds=21)])
