"""Synthetic numeric plates only, including fractional positions at scaled heights."""
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

import hud_values as hud


def tiles(tens=3, ones=6, level=5):
    cash = np.zeros((24, 60, 3), dtype=np.int16)
    cash[7:18, 8:18] = (220, 172, 32)
    cash[7:18, 23:31] = hud._GLYPHS[tens, :, :, None] * 255
    cash[7:18, 33:41] = hud._GLYPHS[ones, :, :, None] * 255
    badge = np.zeros((28, 28, 3), dtype=np.int16)
    badge[7:18, 6:14] = hud._GLYPHS[level, :, :, None] * 255
    return cash, badge


def frame(height, plates):
    image = Image.new('RGB', (1920, height))
    for tile, (x, y) in zip(plates, [(-33, 652), (-516, 649)]):
        border = Image.fromarray(np.pad(tile.astype('uint8'), ((4, 4), (4, 4), (0, 0))))
        size = tuple(round(n * height / 804) for n in border.size)
        pos = (round(960 + x * height / 804), round(y * height / 804))
        image.paste(border.resize(size, Image.Resampling.BICUBIC), pos)
    return image


class NumericScaling(unittest.TestCase):
    def test_shape_check_is_a_veto_and_never_changes_one_amount_to_another(self):
        for amount in (20, 23, 25, 28, 33, 35, 53, 55, 80, 88):
            with self.subTest(gold=amount):
                cash, badge = tiles(*divmod(amount, 10))
                image = frame(804, (cash, badge))
                self.assertEqual(hud.read(image), {'gold': amount, 'level': 5})
                opposite = {3: 5, 5: 3, 0: 8, 8: 0}[amount % 10]
                with patch.object(hud, '_gold', return_value=amount // 10 * 10 + opposite):
                    self.assertEqual(hud.read(image), {'level': 5})
                    self.assertIsNone(hud._retry_gold(cash))

    def test_matching_binary_masks_do_not_cancel_out_weak_contrast(self):
        for ones in (3, 5):
            with self.subTest(ones=ones):
                cash, badge = tiles(2, ones)
                upper = cash[9:11, 33:41]
                upper[:] = np.where(upper, 160, 140)
                light, primary, _ = hud._balance(cash)
                self.assertEqual(hud._gold(light, primary), 20 + ones)
                self.assertIsNone(hud._verified_gold(light, primary))
                image = frame(804, (cash, badge))
                votes = hud.confirmed([image] * 3, [{'view': '내 실제 교전'}] * 3)
                self.assertEqual(votes, {'level': '5'})

    def test_faded_bridge_cannot_pass_as_zero_even_when_thresholds_agree(self):
        cash, badge = tiles(2, 0)
        cash[11:14, 36:38] = 100
        light, primary, _ = hud._balance(cash)
        self.assertEqual(hud._gold(light, primary), 20)
        self.assertEqual(hud.read(frame(804, (cash, badge))), {'level': 5})

    def test_recovers_scaled_fields_but_each_capture_still_casts_one_vote(self):
        for h, gold, level in [(768, 62, 6), (900, 53, 5)]:
            with self.subTest(height=h):
                image = frame(h, tiles(*divmod(gold, 10), level))
                self.assertEqual(hud.read(image), {'gold': gold, 'level': level})
                combat = {'view': '내 실제 교전'}
                scout = {'view': '정찰'}
                self.assertEqual(hud.confirmed([image, image], [combat, scout]), {})
                self.assertEqual(hud.confirmed([image, image], [combat, combat]),
                                 {'gold': str(gold), 'level': str(level)})

    def test_no_retry_for_known_numbers_native_height_or_absent_anchor(self):
        cash, badge = tiles()
        with patch.object(hud, '_scaled_retry') as retry:
            self.assertEqual(hud.read(frame(804, (cash, badge))), {'gold': 36, 'level': 5})
            self.assertEqual(hud.read(frame(1080, (cash, badge))), {'gold': 36, 'level': 5})
            cash[:, :22] = 0
            self.assertEqual(hud.read(frame(900, (cash, badge))), {})
            retry.assert_not_called()

    def test_fractional_tile_requires_two_agreeing_reads_including_zero(self):
        image = Image.new('RGB', (1280, 720))
        for answers, expected in [([0, 0], 0), ([8, 0], None), ([5, None], None), ([None], None)]:
            reader = Mock(side_effect=answers)
            self.assertEqual(hud._scaled_retry(image, hud._CASH_BOX, reader), expected)
            self.assertEqual(reader.call_count, len(answers))
            for call in reader.call_args_list:
                self.assertEqual(call.args[0].shape, (24, 60, 3))

    def test_never_overwrites_any_known_digit_or_contrast_conflict(self):
        light = np.zeros((24, 60), dtype=np.int16)
        for evidence, value, expected in [
                ([], 31, 31), ([], 32, None), ([], 1, None),
                ([[5, None]], 31, None), ([[5, 1]], 31, None)]:
            with patch.object(hud, '_cash_digits', side_effect=evidence + [None] * (6-len(evidence))):
                self.assertEqual(hud._gold(light, [None, 1], lambda: value), expected)
        with patch.object(hud, '_cash_digits', side_effect=[[0, 1], [8, 1]] + [None] * 4):
            retry = Mock(return_value=81)
            self.assertIsNone(hud._gold(light, [None, 1], retry))
            retry.assert_not_called()

    def test_reject_clipped_digit_displaced_coin_and_trailing_zero(self):
        cash, badge = tiles()
        self.assertEqual(hud._retry_gold(cash), 36)
        self.assertEqual(hud._retry_level(badge), 5)
        shifted = cash.copy()
        shifted[:, :22] = 0
        shifted[7:18, 4:10] = (220, 172, 32)
        self.assertIsNone(hud._retry_gold(shifted))
        cash[:, 22:42] = np.roll(cash[:, 22:42], -1, axis=1)
        self.assertIsNone(hud._retry_gold(cash))
        self.assertIsNone(hud._retry_level(np.roll(badge, -2, axis=1)))
        badge[7:18, 16:24] = hud._GLYPHS[0, :, :, None] * 255
        self.assertIsNone(hud._retry_level(badge))
