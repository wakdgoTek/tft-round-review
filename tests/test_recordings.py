import errno
import tempfile
import time
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from PIL import Image

from recordings import CaptureUnavailable, MatchCapture, Recorder, load_capture, read_json, saved_compact_views, write_json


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

    @staticmethod
    def jpeg(scout=False):
        image = RecordingTests.image()
        if scout:
            image.paste('#30bfda', (270, 310, 370, 345))
            image.paste('#254261', (282, 315, 358, 342))
        stream = BytesIO()
        image.save(stream, 'JPEG', quality=88)
        return stream.getvalue()

    def test_frame_stream_reopens_once_before_a_single_review(self):
        class BusyStream(BytesIO):
            def read(self, *args):
                raise BlockingIOError()
        path = self.root / '1-first.jpg'
        busy = BusyStream()
        group = dict(index=1, stage='3-1', frames=['first'], compactShopFrames=[], frameTimes={'first': 0})
        with patch.object(type(path), 'open', side_effect=[busy, BytesIO(self.jpeg())]) as opened:
            _, names = self.recorder._prepare_group('a'*32, {'patch':'19.2'}, group, '', provider='builtin')
        self.assertEqual(names, ['first'])
        self.assertTrue(busy.closed)
        self.assertEqual((opened.call_count, len(self.requests)), (2, 1))
        self.assertNotIn('unreadableFrames', group)

    def test_bounded_frame_reopens_only_for_temporary_io(self):
        lock = PermissionError('locked')
        lock.winerror = 32
        for error in (TimeoutError(), InterruptedError(), OSError(errno.EBUSY, 'busy'), lock):
            path = Mock()
            path.open.side_effect = [error, BytesIO(self.jpeg())]
            self.assertTrue(load_capture(path, 'opening', encoded=True)['data'].startswith('data:image/jpeg;base64,'))
            self.assertEqual(path.open.call_count, 2)
        for failure, count in [(TimeoutError(), 2), (FileNotFoundError(), 1), (PermissionError(), 1),
                               (BytesIO(b'bad jpeg'), 1), (BytesIO(b'bad\xff\xd9'), 1), (BytesIO(self.jpeg(True)), 1)]:
            path = Mock()
            path.open.side_effect = [failure, TimeoutError(), BytesIO(self.jpeg())]
            self.assertIsNone(load_capture(path, 'opening', encoded=True))
            self.assertEqual(path.open.call_count, count)

    def test_legacy_compact_verification_cannot_pass_unchecked_or_replaced_pixels(self):
        group = dict(index=1, stage='3-1', frames=['opening', 'last'], frameTimes={'opening': 1, 'last': 2})
        clear = self.jpeg()
        for second in (TimeoutError(), BytesIO(self.jpeg(True))):
            with patch.object(type(self.root), 'open', side_effect=[TimeoutError(), second, BytesIO(clear)]) as opened:
                self.assertEqual(saved_compact_views(self.root, group), ['opening'])
                self.assertEqual(opened.call_count, 3)
        # It was clear at the legacy check, but the selected JPEG changed before upload.
        with patch.object(type(self.root), 'open', side_effect=[
                BytesIO(clear), BytesIO(clear), BytesIO(self.jpeg(True)), BytesIO(clear)]):
            _, names = self.recorder._prepare_group('a'*32, {'patch':'19.2'}, group, '', provider='openai')
        self.assertEqual(names, ['last'])
        self.assertEqual([c['slot'] for c in self.requests[0][0]['captures']], ['last'])

    def test_decoded_scout_excludes_only_its_timestamp_and_keeps_later_gear_view(self):
        from enemy_vision import following
        from recordings import combat_slot
        from session_store import SessionRoot
        self.recorder.root = SessionRoot(self.root, legacy=False)
        folder = self.recorder.root.begin('a'*32)
        for scout_slots, opening_time in [(('both-bars',), 28), (('opening',), 28),
                                          (('both-bars', 'opening'), 28), (('both-bars',), 28.1)]:
            with self.subTest(scout_slots=scout_slots, opening_time=opening_time):
                times = {'both-bars': 28, 'opening': opening_time, 'opening-alt': 30.5, 'opening-late': 33}
                group = dict(index=1, stage='3-2', frames=list(times), frameTimes=times, compactShopFrames=[])
                for slot in times:
                    (folder / f'1-{slot}.jpg').store(self.jpeg(slot in scout_slots))
                before = len(self.requests)
                _, names = self.recorder._prepare_group('a'*32, {'patch':'19.2'}, group, '', provider='builtin')
                expected = [slot for slot, stamp in times.items() if stamp != 28]
                self.assertEqual(len(self.requests), before + 1)
                self.assertEqual([c['slot'] for c in self.requests[-1][0]['captures']], expected)
                self.assertEqual(names, expected)
                self.assertEqual(set(group['compactShopFrames']), {k for k, t in times.items() if t == 28})
                self.assertFalse(group.get('unreadableFrames'))
                group.update(reviewFrames=names, review=dict(factors=[dict(captureNumber=1)],
                             perspectives=[dict(number=i+1, view='내 실제 교전') for i in range(len(names))]))
                self.assertEqual(combat_slot(group), expected[0])
                self.assertEqual(following(group, expected[0]), expected[1])

    def test_alias_verification_uses_one_decoder_and_never_encodes_a_scout_timestamp(self):
        from session_store import SessionRoot
        self.recorder.root = SessionRoot(self.root, legacy=False)
        folder = self.recorder.root.begin('a'*32)
        duplicate = self.jpeg()
        times = {'both-bars': 28, 'opening': 28}
        group = dict(index=1, stage='3-2', frames=list(times), frameTimes=times, compactShopFrames=[])
        for slot in times:
            (folder / f'1-{slot}.jpg').store(duplicate)
        with patch.object(Image, 'open', wraps=Image.open) as opened:
            _, names = self.recorder._prepare_group('a'*32, {'patch':'19.2'}, group, '', provider='builtin')
        self.assertEqual(names, ['both-bars'])
        self.assertEqual(opened.call_count, 1)
        (folder / '1-opening.jpg').store(self.jpeg(True))
        with patch('recordings.base64.b64encode', side_effect=AssertionError('blocked image encoded')):
            _, names = self.recorder._prepare_group('a'*32, {'patch':'19.2'}, group, 'unused', provider='openai')
        self.assertEqual(names, [])
        hold, key = self.requests[-1]
        self.assertTrue(hold['viewBlocked'] and hold['builtin'])
        self.assertEqual((hold['captures'], key), ([], ''))
        self.assertFalse(group.get('unreadableFrames') or group.get('captureUnavailable'))

    def test_legacy_unreadable_view_can_be_checked_again_without_marking_it_as_scout(self):
        group = dict(index=1, stage='3-1', frames=['first'], frameTimes={'first': 0})
        with patch.object(type(self.root), 'open', side_effect=TimeoutError()) as opened:
            with self.assertRaises(CaptureUnavailable):
                self.recorder._prepare_group('a'*32, {'patch':'19.2'}, group, '', provider='builtin')
        self.assertEqual(opened.call_count, 2)
        self.assertTrue(group.get('captureUnavailable'))
        self.assertNotIn('compactShopFrames', group)
        self.assertFalse(self.requests)
        (self.recorder.root / ('a'*32)).mkdir(parents=True, exist_ok=True)
        (self.recorder.root / ('a'*32) / '1-first.jpg').write_bytes(self.jpeg())
        _, names = self.recorder._prepare_group('a'*32, {'patch':'19.2'}, group, '', provider='builtin')
        self.assertEqual(names, ['first'])
        self.assertEqual(len(self.requests), 1)

    def test_legacy_unverified_view_excludes_a_same_time_alias(self):
        group = dict(index=1, stage='3-1', frames=['opening', 'both-bars', 'last'],
                     frameTimes={'opening': 1, 'both-bars': 1, 'last': 3})
        clear = self.jpeg()
        with patch.object(type(self.root), 'open', side_effect=[
                TimeoutError(), TimeoutError(), BytesIO(clear), BytesIO(clear), BytesIO(clear)]):
            _, names = self.recorder._prepare_group('a'*32, {'patch':'19.2'}, group, '', provider='cloud')
        self.assertEqual(names, ['last'])
        self.assertEqual(group['compactShopFrames'], ['opening', 'both-bars'])
        self.assertEqual(group['unreadableFrames'], ['opening'])
        self.assertEqual(len(self.requests), 1)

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

    def test_readers_never_lose_a_match_or_live_frame_during_replacement(self):
        # Windows refuses replacement of a file opened without delete sharing.
        # Exercise the real recording/list/detail/thumbnail paths concurrently.
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from io import BytesIO
        capture = MatchCapture(self.recorder.root, '19.2')
        group = capture._group('3-2', 100)
        group['review'] = {'summary': 'x' * 16384}
        image = self.image()
        capture._save(group, 'last', 100, image)
        capture.write()
        start = Barrier(4, timeout=10)

        def writer():
            start.wait()
            for n in range(1, 41):
                image.paste((n * 4, 10, 55), (0, 0, *image.size))
                capture._save(group, 'last', 100 + n, image)
                capture.write()

        def history():
            start.wait()
            for _ in range(100):
                snapshot = self.recorder.history()
                self.assertEqual(snapshot['unreadable'], 0)
                self.assertEqual([row['id'] for row in snapshot['matches']], [capture.id])

        def detail():
            start.wait()
            for _ in range(100):
                self.assertIsNotNone(self.recorder.match(capture.id))

        def gallery():
            start.wait()
            for n in range(80):
                data = self.recorder.image(capture.id, 1, 'last', preview=bool(n % 2))
                self.assertIsNotNone(data)
                with Image.open(BytesIO(data)) as frame:
                    frame.load()

        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(fn) for fn in (writer, history, detail, gallery)]
            for job in jobs:
                job.result(timeout=15)
        final = self.recorder.match(capture.id)
        self.assertEqual(final['groups'][0]['frameTimes']['last'], 40)
        for preview in (True, False):
            data = self.recorder.image(capture.id, 1, 'last', preview=preview)
            with Image.open(BytesIO(data)) as frame:
                self.assertAlmostEqual(frame.getpixel((0, 0))[0], 160, delta=5)

    def test_history_reuses_only_unchanged_summaries_and_derives_live_state(self):
        from concurrent.futures import ThreadPoolExecutor
        match = MatchCapture(self.recorder.root, '19.2')
        match.frame('2-1', 100, self.image())
        match.frame('2-1', 103, self.image())
        with patch('recordings.read_json', wraps=read_json) as read:
            with ThreadPoolExecutor(max_workers=4) as pool:
                snapshots = list(pool.map(lambda _: self.recorder.history(), range(12)))
            self.assertEqual(read.call_count, 1)
            snapshots[0]['matches'][0]['rounds'] = 99
            self.recorder.current_match_id = match.id
            row, = self.recorder.matches()
            self.assertEqual((row['status'], row['rounds']), ('recording', 1))
            self.assertEqual(read.call_count, 1)
            match.finish(True, auto_analyze=True)
            self.assertEqual(self.recorder.matches()[0]['status'], 'complete')
            self.assertEqual(read.call_count, 2)
            match.groups[0]['review'] = {'verdict': '승리'}
            write_json(match.directory / 'match.json', match.manifest)
            self.assertEqual(self.recorder.matches()[0]['analyzed'], 1)
            self.assertEqual(read.call_count, 3)
            (match.directory / 'match.json').unlink()
            self.assertEqual(self.recorder.matches(), [])
            self.assertFalse(self.recorder._summaries)

    def test_damaged_recording_does_not_stop_auto_review_and_recovers(self):
        good = MatchCapture(self.recorder.root, '19.2')
        good.frame('3-2', 100, self.image())
        good.frame('3-2', 103, self.image())
        good.finish(True, auto_analyze=True)
        damaged = MatchCapture(self.recorder.root, '19.2')
        path = damaged.directory / 'match.json'
        path.write_text('{"groups":', encoding='utf-8')
        self.assertEqual(self.recorder.history()['unreadable'], 1)
        for data in ([], good.manifest, dict(good.manifest, id=damaged.id, groups=[{}]),
                     dict(good.manifest, id=damaged.id, groups=[None])):
            write_json(path, data)
            self.assertEqual(self.recorder.history()['unreadable'], 1)
            self.assertEqual(self.recorder.matches()[0]['id'], good.id)
        self.recorder.analysis_worker.start()
        self.addCleanup(self.stop_review_worker)
        self.wait_for(lambda: self.recorder.matches()[0]['analyzed'] == 1)
        self.assertTrue(self.recorder.analysis_worker.is_alive())
        self.assertEqual(read_json(path, None), data)
        damaged.frame('3-3', 100, self.image())
        damaged.finish(True)
        self.assertEqual(self.recorder.history()['unreadable'], 0)
        self.assertEqual(len(self.recorder.matches()), 2)

    def test_archive_does_not_expand_background_auto_review(self):
        for n in range(23):
            capture = MatchCapture(self.recorder.root, '19.2')
            capture.manifest['started'] = f'2026-10-{n+1:02d}T12:00:00'
            capture.frame('2-1', 100, self.image())
            capture.finish(True)
        self.assertEqual(self.recorder.history()['total'], 23)
        self.assertEqual(len(self.recorder.matches()), 20)
        rows = self.recorder.history(None)['matches']
        self.assertEqual(len(rows), 23)
        self.assertEqual(rows[-1]['started'], '2026-10-01T12:00:00')
        self.assertEqual(rows[0]['id'], capture.id)
        with patch.object(Path, 'iterdir', side_effect=PermissionError):
            self.assertTrue(self.recorder.history()['historyUnavailable'])
        self.assertEqual(self.recorder.history()['total'], 23)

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
        with patch.object(self.recorder, '_reopen', return_value=None), patch('recordings.time.monotonic', return_value=102), \
                patch.object(self.recorder, 'unit_review') as local:
            self.recorder._capture(Backend, 10)
            local.assert_not_called()
            summary, = self.recorder.matches()
            self.assertTrue(self.recorder._run_unit_task())
            local.assert_called_once_with(summary['id'], snapshot_only=True)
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

    def test_missing_round_does_not_starve_next_round_and_can_be_repaired(self):
        match = MatchCapture(self.recorder.root, '19.2')
        for n, stage in enumerate(('3-1', '3-2', '3-3')):
            for t in (0, 3):
                match.frame(stage, 100 + 40*n + t, self.image())
        match.finish(True, auto_analyze=True)
        for name in match.groups[1]['frames']:
            path = match.directory / f'2-{name}.jpg'
            path.write_bytes(path.read_bytes()[:120])
        self.recorder.analysis_worker.start()
        self.addCleanup(self.stop_review_worker)
        self.wait_for(lambda: not self.recorder.matches()[0]['autoPending'])
        result = self.recorder.match(match.id)
        self.assertEqual([bool(g['review']) for g in result['groups']], [True, False, True])
        self.assertEqual([p['details']['stage'] for p, _ in self.requests], ['3-1', '3-3'])
        self.assertIn('1개 구간', result['analysisError'])
        self.assertTrue(result['groups'][1]['captureUnavailable'])
        self.assertEqual(self.recorder.matches()[0]['analyzed'], 2)
        self.image().save(match.directory/'2-first.jpg')
        self.recorder.queue_review(match.id, 2, '')
        self.wait_for(lambda: self.recorder.matches()[0]['analyzed'] == 3)
        fixed = self.recorder.match(match.id)
        self.assertFalse(fixed['analysisError'])
        self.assertFalse(fixed['groups'][1]['error'])
        self.assertNotIn('captureUnavailable', fixed['groups'][1])
        self.assertEqual(fixed['groups'][1]['reviewFrames'], ['first'])
        self.assertEqual(len(self.requests), 3)

    def test_missing_file_does_not_delete_the_rest_of_a_manual_batch(self):
        match = MatchCapture(self.recorder.root, '19.2')
        for n, stage in enumerate(('2-1', '2-2')):
            for t in (0, 3):
                match.frame(stage, 100 + n*40 + t, self.image())
        match.finish(True)
        for name in match.groups[0]['frames']:
            (match.directory / f'1-{name}.jpg').unlink()
        self.recorder.configure(True, False, '', provider='builtin')
        self.recorder.queue_review(match.id, None, '')
        self.recorder.analysis_worker.start()
        self.addCleanup(self.stop_review_worker)
        self.wait_for(lambda: self.recorder.matches()[0]['analyzed'] == 1)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0][0]['details']['stage'], '2-2')

    def test_reselects_intact_slots_in_order_without_using_any_scout_timestamp(self):
        match = MatchCapture(self.recorder.root, '19.2')
        slots = ['first', 'middle', 'planning', 'opening', 'both-bars', 'opening-alt',
                 'opening-late', 'combat-sample', 'last']
        group = dict(index=1, stage='3-1', frames=slots, compactShopFrames=['middle'],
                     frameTimes=dict(zip(slots, (0, 9, 9, 15, 15, 18, 22, 30, 45))))
        for slot in slots:
            self.image().save(match.directory / f'1-{slot}.jpg')
        (match.directory/'1-both-bars.jpg').write_bytes(b'\xff\xd8\xffbad\xff\xd9')
        (match.directory/'1-opening-alt.jpg').unlink()
        for provider in ('builtin', 'local', 'cloud', 'openai'):
            self.recorder.provider = provider
            _, names = self.recorder._prepare_group(match.id, match.manifest, group, '')
            self.assertEqual(names, ['first', 'opening', 'opening-late', 'combat-sample', 'last'])
            self.assertEqual(set(group['unreadableFrames']), {'both-bars', 'opening-alt'})
            captures = self.requests[-1][0]['captures']
            self.assertEqual([c['slot'] for c in captures], names)
            for capture in captures:
                if provider == 'openai':
                    self.assertTrue(capture['data'].startswith('data:image/jpeg;base64,'))
                    self.assertNotIn('_frame', capture)
                else:
                    self.assertNotIn('data', capture)
                    self.assertEqual(capture['_frame'].mode, 'RGB')
                    self.assertEqual(capture['_frame'].size, (640, 360))

    def test_invalid_view_flags_and_times_fail_closed_per_round(self):
        match = MatchCapture(self.recorder.root, '19.2')
        for n, stage in enumerate(('3-1', '3-2', '3-3')):
            for t in (0, 3):
                match.frame(stage, 100 + 40*n + t, self.image())
        match.groups[0]['compactShopFrames'] = [[]]
        match.groups[1]['frameTimes'] = {'first': 'unknown'}
        match.finish(True, auto_analyze=True)
        self.recorder.provider = 'openai'
        for index in (1, 2, 3):
            self.recorder._review_saved(match.id, index, 'test-key')
        result = self.recorder.match(match.id)
        self.assertFalse(result['autoPending'])
        self.assertIn('2개 구간', result['analysisError'])
        self.assertEqual([p['details']['stage'] for p, _ in self.requests], ['3-3'])

    def test_previews_reuse_only_listed_unchanged_frames_and_never_replace_originals(self):
        from concurrent.futures import ThreadPoolExecutor
        from io import BytesIO
        match = MatchCapture(self.recorder.root, '19.2')
        for t in (100, 103):
            match.frame('2-1', t, self.image())
        match.finish(True)
        files = set(match.directory.iterdir())
        path = match.directory / '1-first.jpg'
        raw = path.read_bytes()
        preview = lambda: self.recorder.image(match.id, 1, 'first', preview=True)
        with ThreadPoolExecutor(max_workers=6) as pool:
            tiles = list(pool.map(lambda _: preview(), range(12)))
        self.assertEqual(len(set(tiles)), 1)
        self.assertEqual(self.recorder._listed.cache_info().misses, 1)
        self.assertEqual(self.recorder._preview.cache_info().misses, 1)
        with Image.open(BytesIO(tiles[0])) as tile:
            self.assertEqual(tile.size, (320, 180))
        self.assertEqual(self.recorder.image(match.id, 1, 'first'), raw)
        self.assertEqual(raw, path.read_bytes())
        self.assertEqual(files, set(match.directory.iterdir()))
        new = path.with_suffix('.tmp')
        Image.new('RGB', (1200, 480), 'yellow').save(new, 'JPEG')
        new.replace(path)
        with Image.open(BytesIO(preview())) as tile:
            self.assertEqual(tile.size, (320, 128))
        match.groups[0]['frames'].remove('first')
        write_json(match.directory / 'match.json', match.manifest)
        self.assertIsNone(preview())
        self.assertIsNone(self.recorder.image(match.id, 1, 'first'))

    def test_preview_rejects_invalid_slots_missing_and_damaged_images(self):
        match = MatchCapture(self.recorder.root, '19.2')
        for t in (100, 103):
            match.frame('2-1', t, self.image())
        match.finish(True)
        for identifier,index,slot in [(match.id, True, 'first'), (match.id, 1, '../first'), ('..', 1, 'first')]:
            self.assertIsNone(self.recorder.image(identifier, index, slot, preview=True))
        path = match.directory / '1-first.jpg'
        preview = lambda: self.recorder.image(match.id, 1, 'first', preview=True)
        self.assertTrue(preview())
        path.unlink()
        self.assertIsNone(preview())
        path.write_bytes(b'bad jpeg')
        self.assertIsNone(preview())
        Image.new('RGB', (1921, 720)).save(path, 'JPEG')
        self.assertIsNone(preview())
        self.image().save(path, 'PNG')
        self.assertIsNone(preview())

    def test_invalid_output_cannot_corrupt_a_match_or_expose_private_context(self):
        match = MatchCapture(self.recorder.root, '19.2')
        for n in range(3):
            for t in (0,3):
                match.frame(f'3-{n+1}', 100 + 40*n + t, self.image())
        match.finish(True, auto_analyze=True)
        for index, invalid in enumerate([float('nan'),object()],1):
            with patch.object(self.recorder, 'analyze', return_value={'invalid':invalid}):
                self.recorder._review_saved(match.id, index, '')
        self.recorder._review_saved(match.id, 3, '')
        result = self.recorder.match(match.id)
        self.assertEqual([bool(g['review']) for g in result['groups']], [False,False,True])
        self.assertIn('2개 구간', result['analysisError'])
        with patch('unit_evidence.cached', side_effect=Exception('private context')):
            self.assertEqual(self.recorder.unit_review(match.id), {})
        self.assertNotIn('private context', self.recorder.message)
        self.assertEqual(self.recorder.match(match.id), result)

    def test_local_failure_is_held_until_explicit_retry_without_stopping_the_worker(self):
        match = MatchCapture(self.recorder.root, '19.2')
        for n in range(4):
            for t in (0, 3):
                match.frame(f'3-{n+1}', 100 + 40*n + t, self.image())
        match.finish(True, auto_analyze=True)

        def analyze(payload, key):
            stage = payload['details']['stage']
            if stage == '3-1':
                raise IndexError('private context')
            if stage == '3-2':
                raise ValueError('private context')
            if stage == '3-3':
                return {}
            return self.analyze(payload, key)

        self.recorder.analyze = analyze
        self.recorder.analysis_worker.start()
        self.addCleanup(self.stop_review_worker)
        self.wait_for(lambda: not self.recorder.matches()[0]['autoPending'])
        saved = self.recorder.match(match.id)
        self.assertIn('3개 구간', saved['analysisError'])
        self.assertNotIn('private context', str(saved))
        self.assertEqual([bool(g.get('reviewFailed')) for g in saved['groups']], [True, True, True, False])
        self.assertTrue(saved['groups'][-1]['review'])
        self.assertTrue(self.recorder.analysis_worker.is_alive())
        self.recorder.analyze = self.analyze
        self.recorder.queue_review(match.id, None, '')
        self.wait_for(lambda: self.recorder.matches()[0]['analyzed'] == 4)
        fixed = self.recorder.match(match.id)
        self.assertFalse(fixed['analysisError'])
        self.assertFalse(any(g.get('reviewFailed') for g in fixed['groups']))
        self.assertEqual(len(self.requests), 4)

    def test_one_match_local_recovery_keeps_provider_and_skips_completed_rounds(self):
        match = MatchCapture(self.recorder.root, '19.2')
        for n in range(3):
            for t in (0, 3):
                match.frame(f'3-{n+1}', 100 + 40*n + t, self.image())
        match.groups[0]['review'] = {'verdict':'승리'}
        self.recorder.configure(True, True, 'unused', provider='openai')
        with self.assertRaises(ValueError):
            self.recorder.queue_builtin(match.id)
        match.finish(True, auto_analyze=True)
        self.recorder.active = True
        self.recorder.queue_builtin(match.id)
        self.assertFalse(self.recorder.match(match.id)['autoPending'])
        with self.assertRaises(ValueError):
            self.recorder.queue_review(match.id, 3, 'test')
        with self.assertRaises(ValueError):
            self.recorder.queue_builtin(match.id)
        self.recorder.analysis_wake.clear()
        self.recorder.analysis_worker.start()
        self.addCleanup(self.stop_review_worker)
        time.sleep(.1)
        self.assertFalse(self.requests)
        self.recorder.active = False
        self.recorder.analysis_wake.set()
        self.wait_for(lambda: not self.recorder.builtin_runs)
        self.assertEqual(self.recorder.provider, 'openai')
        self.assertEqual(self.recorder.match(match.id)['groups'][0]['review'], {'verdict':'승리'})
        self.assertEqual(len(self.requests), 2)
        for payload,key in self.requests:
            self.assertFalse(key or payload['cloud'])
            self.assertTrue(payload['local'] and payload['builtin'])
            self.assertTrue(all('_frame' in c and 'data' not in c for c in payload['captures']))
        with self.assertRaises(ValueError):
            self.recorder.queue_builtin(match.id)

    def test_local_recovery_preempts_an_automatic_job_during_selection(self):
        match = MatchCapture(self.recorder.root, '19.2')
        for t in (100,103):
            match.frame('2-1', t, self.image())
        match.finish(True, auto_analyze=True)
        self.recorder.configure(True, True, '', provider='cloud')
        previous = self.recorder.match
        def concurrent_read(identifier):
            value = previous(identifier)
            if value.get('autoPending'):
                self.recorder.queue_builtin(identifier)
            return value
        with patch.object(self.recorder, 'match', side_effect=concurrent_read), \
                patch.object(self.recorder, '_cloud_batch', side_effect=AssertionError) as remote, \
                patch.object(self.recorder, 'unit_review', side_effect=lambda _:self.recorder.shutdown.set()):
            self.recorder._review_queue()
        remote.assert_not_called()
        self.assertEqual(len(self.requests), 1)
        self.assertTrue(self.requests[0][0]['builtin'])
