import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

import app
from recordings import MatchCapture, opposing_bar_candidate, review_frames


class CaptureEvidenceTests(unittest.TestCase):
    def test_keeps_preceding_and_first_bar_frames_once(self):
        empty = Image.new('RGB', (800, 450), '#242632')
        visible = empty.copy()
        draw = ImageDraw.Draw(visible)
        for y, color in [(125, '#ed2636'), (235, '#2ce95b')]:
            draw.rectangle((368, y-2, 398, y+5), fill='#131313')
            draw.rectangle((371, y, 394, y+2), fill=color)
        self.assertFalse(opposing_bar_candidate(empty))
        self.assertTrue(opposing_bar_candidate(visible))
        with tempfile.TemporaryDirectory() as tmp:
            match = MatchCapture(Path(tmp), '19.2')
            for stamp, image in [(100, empty), (102, empty), (124, empty), (126, visible),
                                 (128, visible), (138, empty), (142, visible)]:
                match.frame('2-1', stamp, image.copy())
            group = match.groups[0]
            self.assertEqual(group['frameTimes']['before-bars'], 24)
            self.assertEqual(group['frameTimes']['both-bars'], 26)
            self.assertIn('combat-sample', group['frames'])
            self.assertLessEqual(len(review_frames(group)), 5)
            self.assertIn('both-bars', review_frames(group))

    def test_old_frames_keep_chronological_ai_numbers(self):
        group = {'frames': ['first', 'last', 'middle']}
        self.assertEqual(review_frames(group), ['first', 'middle', 'last'])

    def test_scouting_and_moving_units_are_not_starting_positions(self):
        report = json.loads((app.ROOT / 'demo.json').read_bytes())
        report['perspectives'] = [
            {'number': 1, 'view': '정찰', 'basis': '다른 플레이어를 보고 있음', 'beforeMovement': True},
            {'number': 2, 'view': '내 실제 교전', 'basis': '내 플레이어와 대전 표시', 'beforeMovement': False},
        ]
        report['boards']['own']['captureNumber'] = 1
        report['boards']['opponent']['captureNumber'] = 2
        report['factors'] = [{'captureNumber': 1}, {'captureNumber': 2}]
        app.apply_viewpoint_checks(report, 2, {})
        self.assertEqual(report['factors'], [{'captureNumber': 2}])
        self.assertTrue(all(board['coverage'] == '미확인' for board in report['boards'].values()))
        report['perspectives'].pop()
        app.apply_viewpoint_checks(report, 2, {})
        self.assertEqual(report['verdict'], '판단 보류')
        self.assertFalse(report['adjustments'])
        self.assertFalse(report['decks'])
        self.assertEqual(report['economy']['best'], '판단 보류')
