"""Synthetic HUD only. Never package a private game screenshot as a test fixture."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

import capture_windows
import round_hud
from recordings import MatchCapture


def glyph(image, n, x, y):
    if n == 1:
        draw = ImageDraw.Draw(image)
        draw.rectangle((x+4, y, x+5, y+10), fill='white')
        draw.rectangle((x+1, y+1, x+4, y+2), fill='white')
        return
    pixels = bytes(220 * int(c) for c in round_hud.SHAPES[n].replace(' ', ''))
    stamp = Image.frombytes('L', (5, 7), pixels).resize((8, 11), Image.Resampling.NEAREST)
    image.paste(stamp, (x, y))


def sample(left=3, right=2, image=None, dash=True, timer=None):
    image = image or Image.new('RGB', (1920, 804), '#101820')
    x = image.width//2 - (109 if left == 1 else 150)
    glyph(image, left, x+8, 8)
    glyph(image, right, x+22, 8)
    draw = ImageDraw.Draw(image)
    if dash:
        draw.rectangle((x+17, 14, x+20, 15), fill='white')
    if timer is not None:
        c = image.width//2 + (100 if left == 1 else 139)
        draw.ellipse((c-22, 6, c-14, 15), outline='white')
        draw.line([(c+13, 13), (c+17, 8), (c+21, 13)], fill='white')
        if timer < 10:
            glyph(image, timer, c-4, 6)
        else:
            glyph(image, timer//10, c-9, 6)
            glyph(image, timer%10, c+1, 6)
    return image


class HudTests(unittest.TestCase):
    def test_stage_locations(self):
        for left, right in [(1, 2), (2, 1), (3, 2), (4, 7), (5, 6), (6, 5)]:
            with self.subTest(stage=(left, right)):
                self.assertEqual(round_hud.stage_number(sample(left, right)), f'{left}-{right}')

    def test_centered_hud_rescales_on_wide_and_standard_screens(self):
        for w, h in [(1280, 720), (1366, 768), (1920, 1080), (3440, 1440)]:
            with self.subTest(width=w, height=h):
                canvas = Image.new('RGB', (w, h))
                for left, right in [(1, 2), (3, 4), (4, 1), (5, 7)]:
                    strip = sample(left, right).crop((759, 0, 1161, 32))
                    strip = strip.resize((round(h/2), round(32*h/804)), Image.Resampling.BICUBIC)
                    canvas.paste(strip, ((w-strip.width)//2, 0))
                    self.assertEqual(round_hud.stage_number(canvas), f'{left}-{right}')

    def test_reject_ambiguous_or_missing_stage(self):
        for image in [sample(dash=False), sample(1, 5), sample(2, 8), sample(2, 0),
                      sample(1, 2, image=sample()), Image.new('RGB', (640, 360)),
                      Image.new('RGB', (1280, 720), 'white'), Image.new('RGB', (720, 1280))]:
            self.assertIsNone(round_hud.stage_number(image))

    def test_clock_requires_context_and_valid_range(self):
        for t in [0, 1, 7, 12, 30]:
            self.assertEqual(round_hud.countdown(sample(timer=t), '3-2'), t)
        self.assertEqual(round_hud.countdown(sample(1, 2, timer=15), '1-2'), 15)
        self.assertIsNone(round_hud.countdown(sample(timer=72), '3-2'))
        bare = sample()
        glyph(bare, 2, bare.width//2+135, 6)
        self.assertIsNone(round_hud.countdown(bare, '3-2'))
        self.assertIsNone(round_hud.countdown(Image.new('RGB', (1, 1)), '3-2'))

    def test_missing_ocr_still_queues_a_confirmed_round(self):
        with patch.object(capture_windows, 'OcrEngine', None), tempfile.TemporaryDirectory() as tmp:
            reader = capture_windows.StageReader()
            self.addCleanup(reader.close)
            self.assertIsNone(reader.loop)
            match = MatchCapture(Path(tmp), '19.2')
            for time in (100, 103):
                image = sample(timer=25)
                stage, remaining = reader.read(image)
                self.assertEqual((stage, remaining), ('3-2', 25))
                match.frame(stage, time, image, remaining)
                if time == 100:
                    self.assertFalse(match.groups)
            match.finish(True, auto_analyze=True)
            self.assertEqual([g['stage'] for g in match.groups], ['3-2'])
            self.assertTrue(match.manifest['autoPending'])

    def test_repeat_reads_require_agreement_and_a_fresh_countdown(self):
        with patch.object(capture_windows, 'OcrEngine'):
            reader = capture_windows.StageReader()
        self.addCleanup(reader.close)
        with patch.object(capture_windows.time, 'monotonic') as now, patch.object(reader, '_ocr') as ocr:
            for stamp, counter, calls in [(1, 30, 1), (2, 29, 2), (4, 27, 2), (5, 26, 2),
                                          (6, 20, 3), (7, 25, 4), (8, 24, 4), (15, 23, 5)]:
                now.return_value = stamp
                ocr.return_value = '3-2', counter
                self.assertEqual(reader.read(sample(timer=counter)), ('3-2', counter))
                self.assertEqual(ocr.call_count, calls)

    def test_transition_missing_digits_or_changed_resolution_force_recheck(self):
        for image in (sample(timer=29, right=3), sample(timer=29, dash=False), sample(),
                      sample(timer=29, image=Image.new('RGB', (1600, 804)))):
            with patch.object(capture_windows, 'OcrEngine'):
                reader = capture_windows.StageReader()
            self.addCleanup(reader.close)
            with patch.object(reader, '_ocr', side_effect=[
                    ('3-2', 30), ('3-2', 30), ('3-4', 19), OSError()]) as ocr:
                reader.read(sample(timer=30))
                reader.read(sample(timer=30))
                self.assertEqual(reader.read(image), ('3-4', 19))
                self.assertEqual(reader.read(sample(dash=False)), (None, None))
                self.assertEqual(ocr.call_count, 4)

    def test_ocr_ignores_invalid_round_numbers_and_conflicts(self):
        for value in ('1-5', '3-8', '7-9', '1-4 3-8', '2-2 2-3'):
            self.assertIsNone(capture_windows.stage_text(value))
        self.assertEqual(capture_windows.stage_text('2-7 2-7'), '2-7')
        self.assertEqual(capture_windows.stage_text('1-4'), '1-4')

    def test_ocr_preferred_fallback_for_partial_or_failed_read(self):
        with patch.object(capture_windows, 'OcrEngine') as engine:
            engine.try_create_from_user_profile_languages.return_value = object()
            reader = capture_windows.StageReader()
            self.addCleanup(reader.close)
            image = sample(timer=25)
            with patch.object(reader, '_ocr', side_effect=[
                ('3-1', 0), ('3-2', None), (None, 21), OSError('no OCR')
            ]):
                self.assertEqual(reader.read(image), ('3-1', 0))
                self.assertEqual(reader.read(image), ('3-2', 25))
                self.assertEqual(reader.read(image), ('3-2', 21))
                self.assertEqual(reader.read(image), ('3-2', 25))
