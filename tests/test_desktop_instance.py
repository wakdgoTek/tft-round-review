import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import desktop
import updater
import windows_instance as instance
from recordings import Recorder


@unittest.skipUnless(os.name == 'nt', 'Windows desktop')
class InstanceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.name = instance.signal_name(self.root, 'desktop')

    def test_duplicate_activates_owner_without_starting_another_server(self):
        args = SimpleNamespace(cleanup_update=None, port=0, update_error='', browser=False, no_browser=False)
        target = self.root / 'app.exe'
        with patch.object(desktop.app.catalog, 'DATA_DIR', self.root), \
                patch.object(desktop, 'set_app_identity'), patch.object(desktop, 'run_desktop', return_value=0) as run:
            with instance.Signal(self.name) as first:
                self.assertFalse(first.existing)
                self.assertEqual(desktop.launch_once(target, args), 0)
                self.assertTrue(first.poll())
                self.assertFalse(first.poll())
                run.assert_not_called()
            self.assertEqual(desktop.launch_once(target, args), 0)
            run.assert_called_once()

    def test_separate_process_activates_then_releases_lease(self):
        script = ("from windows_instance import Signal; import sys; "
                  "s=Signal(sys.argv[1]); assert s.existing; s.send()")
        with instance.Signal(self.name) as owner:
            subprocess.run([sys.executable, '-B', '-c', script, self.name], check=True, timeout=10)
            self.assertTrue(owner.poll())
        with instance.Signal(self.name) as new:
            self.assertFalse(new.existing)

    def test_helper_must_receive_commit_and_aborts_when_a_game_starts(self):
        script = ("import sys; from windows_instance import helper_authorized; "
                  "sys.exit(0 if helper_authorized(sys.argv[1]) else 2)")
        def spawn():
            self.child = subprocess.Popen([sys.executable, '-B', '-c', script, str(self.root)])
            return self.child
        self.assertFalse(instance.helper_authorized(self.root))
        instance.launch_helper(self.root, spawn, lambda: None)
        self.assertEqual(self.child.wait(timeout=10), 0)
        with self.assertRaisesRegex(updater.UpdateError, 'game'):
            instance.launch_helper(self.root, spawn, Mock(side_effect=updater.UpdateError('game')))
        self.assertEqual(self.child.wait(timeout=10), 2)
        self.assertFalse(instance.helper_authorized(self.root))

    def test_failed_helper_does_not_commit(self):
        with self.assertRaises(OSError):
            instance.launch_helper(self.root, lambda: SimpleNamespace(poll=lambda: 1), lambda: None)
        self.assertFalse(instance.helper_authorized(self.root))

    def test_desktop_port_cannot_be_shared(self):
        with desktop.DesktopServer(('127.0.0.1', 0), desktop.app.ReviewHandler) as server:
            with self.assertRaises(OSError):
                with desktop.DesktopServer(server.server_address, desktop.app.ReviewHandler):
                    pass


class CaptionTests(unittest.TestCase):
    def test_native_dark_caption_keeps_system_controls_and_handles_unsupported_windows(self):
        import ctypes
        import native_window
        dwm = Mock()
        dwm.DwmSetWindowAttribute.side_effect = [-1, 0, 0, 0]
        with patch.object(ctypes, 'WinDLL', return_value=dwm, create=True):
            native_window.style_title_bar(42)
        calls = dwm.DwmSetWindowAttribute.call_args_list
        self.assertEqual([call.args[1] for call in calls], [20, 19, 35, 36])
        with patch.object(ctypes, 'WinDLL', side_effect=OSError, create=True):
            native_window.style_title_bar(42)


class UpdateSafetyTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.recorder = Recorder(self.root / 'TftRoundReview', lambda: '19.2', None)

    def test_recording_and_ai_work_prevent_restart_without_window_probe(self):
        with patch.object(desktop.game_window, 'find_tft_window', return_value=None) as find:
            self.recorder.active = True
            self.assertIn('기록', desktop.update_hold(self.recorder))
            self.recorder.active = False
            self.recorder.processing = ('match', 1)
            self.assertIn('분석', desktop.update_hold(self.recorder))
            find.assert_not_called()
            self.recorder.processing = None
            self.assertFalse(desktop.update_hold(self.recorder))

    def test_game_already_running_at_launch_and_unknown_log(self):
        log = self.root / 'TFT' / 'Saved' / 'Logs' / 'TFT.log'
        log.parent.mkdir(parents=True)
        prefix = b'[2026.12.23-15.00.00:000][ 12]TFT: [Client] TFTLobbySubsystem_56: Entering LobbyState[ETFTLobbyState::'
        with patch.object(desktop.game_window, 'find_tft_window', return_value=1), \
                patch.object(desktop.game_window, 'window_session', return_value='12:900'):
            self.assertIn('확인할 수 없어', desktop.update_hold(self.recorder))
            log.write_bytes(prefix + b'InGame]\n')
            self.assertIn('경기 중', desktop.update_hold(self.recorder))
            log.write_bytes(prefix + b'EndOfGameSummary]\n')
            self.assertFalse(desktop.update_hold(self.recorder))

    def test_home_update_then_queue_match_result_and_work_draining(self):
        from tests.test_game_lifecycle import screen, transition
        log = self.root / 'TFT' / 'Saved' / 'Logs' / 'TFT.log'
        log.parent.mkdir(parents=True)
        log.write_bytes(screen('Home'))
        rec = self.recorder
        def append(phase):
            with log.open('ab') as stream:
                stream.write(transition('Client', 3, phase))
            return desktop.update_hold(rec)
        with patch.object(desktop.game_window, 'find_tft_window', return_value=1), \
                patch.object(desktop.game_window, 'window_session', return_value='12:900'):
            self.assertFalse(desktop.update_hold(rec))
            self.assertIn('확인할 수 없어', append('Unknown'))
            self.assertFalse(append('SocialMode'))
            self.assertIn('매칭', append('Matchmaking'))
            self.assertFalse(append('SocialMode'))
            self.assertFalse(append('SoloMode'))
            self.assertIn('매칭', append('Matchmaking'))
            self.assertFalse(append('SoloMode'))
            self.assertIn('경기 중', append('InGame'))
            self.assertFalse(append('EndOfGameSummary'))
            for attr, value in [('pending', {'match': {}}), ('_snapshots', {'match': None}),
                                ('_unit_resume', ['match', 'key']), ('vault', SimpleNamespace(busy=True))]:
                with self.subTest(attr=attr), patch.object(rec, attr, value):
                    self.assertTrue(desktop.update_hold(rec))
            self.assertFalse(desktop.update_hold(rec))

    def test_guard_blocks_startup_and_manual_install_then_allows_retry(self):
        app = updater.Updater(self.root / 'app.exe', '0.1.0', 8746)
        app.install_hold = lambda: 'recording'
        immediate = lambda target, daemon, args=(): SimpleNamespace(start=lambda: target(*args))
        with patch.object(updater, 'latest_release', return_value=SimpleNamespace(version='0.2.0')), \
                patch.object(updater, 'stage_update') as stage, patch.object(updater.threading, 'Thread', immediate):
            app.check(install_automatically=True)
            self.assertFalse(app.snapshot()['automatic'])
            self.assertEqual(app.snapshot()['message'], 'recording')
            app.install()
            self.assertEqual(app.snapshot()['phase'], 'available')
            stage.assert_not_called()
            app.install_hold = lambda: ''
            app.install()
            stage.assert_called_once()
            self.assertEqual(app.snapshot()['phase'], 'restarting')

    def test_interrupted_download_does_not_start_helper_or_leave_stage(self):
        target = self.root / 'app.exe'
        target.write_bytes(b'original')
        def download(release, output, progress):
            output.write_bytes(b'payload')
        with patch.object(updater, 'download_release', download), patch.object(updater, 'launch_helper') as spawn:
            with self.assertRaisesRegex(updater.UpdateError, 'game'):
                updater.stage_update(target, None, 8746, True, None,
                                     check_idle=Mock(side_effect=updater.UpdateError('game')))
            spawn.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [target])
        self.assertEqual(target.read_bytes(), b'original')

    def test_install_failure_restores_original_and_reports_error_without_retry_loop(self):
        target = self.root / 'app.exe'
        target.write_bytes(b'old')
        stage = self.root / '.tft-review-update-abcdefgh'
        stage.mkdir()
        helper, payload = stage / 'apply.exe', stage / 'download.exe'
        helper.write_bytes(target.read_bytes())
        payload.write_bytes(b'new')
        manifest = {'target': target.name, 'port': 8746, 'browser': True, 'reopen': False,
                    'version': '0.2.0', 'current': updater.checksum(helper), 'download': updater.checksum(payload)}
        (stage / 'update.json').write_text(json.dumps(manifest), encoding='utf-8')
        attempts = []

        def launch(command, **kwargs):
            attempts.append((target.read_bytes(), command))
            if len(attempts) == 1:
                raise OSError('startup failed')

        with patch.object(updater.subprocess, 'Popen', launch), patch.object(updater, 'child_options', return_value={}):
            updater.apply_update(helper, '0.1.0')
        self.assertEqual([item[0] for item in attempts], [b'new', b'old'])
        self.assertIn('--update-error', attempts[1][1])
        self.assertIn('--browser', attempts[1][1])
        self.assertIn('--no-browser', attempts[1][1])
        self.assertEqual(target.read_bytes(), b'old')

    def test_busy_target_is_revalidated_on_retry_and_never_overwritten_if_changed(self):
        target = self.root / 'app.exe'
        target.write_bytes(b'original')
        payload = self.root / 'update.exe'
        payload.write_bytes(b'new')
        def change_on_retry(delay):
            self.assertGreater(delay, 0)
            target.write_bytes(b'another release')
        with patch.object(updater.os, 'replace', side_effect=PermissionError) as replace, \
                patch.object(updater.time, 'sleep', change_on_retry):
            with self.assertRaisesRegex(updater.UpdateError, '이미 변경'):
                updater.replace_when_closed(payload, target, updater.checksum(target))
        replace.assert_called_once()
        self.assertEqual(target.read_bytes(), b'another release')
