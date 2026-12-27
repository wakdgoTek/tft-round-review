import ctypes
import threading
import unittest
from unittest.mock import Mock, patch

import game_window
from overlay import DeckOverlay


class OverlayLifecycleTests(unittest.TestCase):
    def setUp(self):
        overlay = self.overlay = DeckOverlay.__new__(DeckOverlay)
        overlay.root = Mock()
        overlay.root.state.return_value = 'iconic'
        overlay.closed = threading.Event()
        overlay._exit_pending = threading.Event()
        overlay._seen_game = overlay.playing = False
        overlay._missing = 0
        overlay.recorder = None
        overlay.enabled = Mock()
        overlay.enabled.get.return_value = True
        overlay.dock = Mock()
        overlay.dock.state.return_value = 'withdrawn'
        overlay.dock.withdraw.side_effect = lambda: setattr(overlay.dock.state, 'return_value', 'withdrawn')
        overlay.dock.deiconify.side_effect = lambda: setattr(overlay.dock.state, 'return_value', 'normal')
        overlay.guide_window = None
        overlay.guides = []
        overlay.on_game_exit = Mock()

    def observe(self, *states):
        for state in states:
            self.overlay._observe(state)
            self.overlay._sync()

    def test_minimizing_hexnote_alone_never_displays_an_overlay(self):
        self.observe(False, False, False)
        self.overlay.dock.deiconify.assert_not_called()
        self.overlay.on_game_exit.assert_not_called()
        self.overlay.open_guide()
        self.assertIsNone(self.overlay.guide_window)

    def test_close_guide_immediately_then_minimize_once_without_stopping_review(self):
        overlay = self.overlay
        self.observe(True)
        overlay.dock.deiconify.assert_called_once()
        overlay.guide_window = guide = Mock()
        overlay.drag = (1, 2, 3, 4)
        overlay.recorder = Mock()
        self.observe(False)
        guide.destroy.assert_called_once()
        overlay.dock.withdraw.assert_called_once()
        self.assertIsNone(overlay.drag)
        overlay.on_game_exit.assert_not_called()
        self.observe(False, False, False)
        overlay.on_game_exit.assert_called_once()
        overlay.recorder.stop.assert_not_called()
        overlay.recorder.configure.assert_not_called()
        self.observe(True, True)
        self.assertEqual(overlay.dock.deiconify.call_count, 2)
        self.observe(False, False)
        self.assertEqual(overlay.on_game_exit.call_count, 2)

    def test_hidden_game_or_handle_change_is_not_an_exit(self):
        self.observe(True, None, None, True, False, True, False, None, False, True)
        self.overlay.on_game_exit.assert_not_called()
        self.assertEqual(self.overlay.dock.state(), 'normal')

    def test_new_game_cancels_a_pending_minimize(self):
        for state in (True, False, False, True):
            self.overlay._observe(state)
        self.overlay._sync()
        self.overlay.on_game_exit.assert_not_called()
        self.assertEqual(self.overlay.dock.state(), 'normal')

    def test_disabled_overlay_and_hidden_dock_cannot_leave_an_orphan_guide(self):
        self.overlay.enabled.get.return_value = False
        self.overlay.guide_window = guide = Mock()
        self.observe(True, False, False)
        self.overlay.dock.deiconify.assert_not_called()
        guide.destroy.assert_called_once()
        self.overlay.on_game_exit.assert_called_once()

    def test_probe_distinguishes_minimized_hidden_and_destroyed_windows(self):
        user = Mock()
        user.IsWindow.side_effect = [True, False]
        user.IsIconic.side_effect = [False, True, False]
        with patch.object(ctypes, 'WinDLL', return_value=user, create=True), \
                patch.object(game_window, 'find_tft_window', side_effect=[None, 17, 17, None, None, None, 21]):
            probe = game_window.overlay_probe()
            self.assertEqual([probe() for _ in range(7)], [False, True, None, None, False, False, True])
        user.IsWindow.assert_called_with(17)
