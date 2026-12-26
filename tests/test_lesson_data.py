import io
import unittest
from unittest.mock import patch

from PIL import Image
import hud_values
import lesson_data


class PublicLessons(unittest.TestCase):
    def test_plate_retries_require_agreement(self):
        for retries,expected in [([51,51,51,31],None),([51,None,None,None],None),([51,51,None,None],51)]:
            with patch.object(hud_values,'_plate',side_effect=[None,*retries]):
                self.assertEqual(hud_values.health(None),expected)
        with patch.object(hud_values,'_plate',return_value=81) as read:
            self.assertEqual(hud_values.health(None),81)
            read.assert_called_once()

    def test_local_only_inputs_and_cache(self):
        with patch.multiple(lesson_data,_checked=0,_last=None), patch.object(
                lesson_data,'urlopen',return_value=io.BytesIO(b'{"schema":1,"decks":[],"videos":[]}')) as read:
            self.assertEqual(lesson_data.current()['schema'],1)
            self.assertEqual(lesson_data.current()['schema'],1)
            read.assert_called_once()
            request=read.call_args.args[0]
            self.assertEqual(request.full_url,lesson_data.URL)
            self.assertIsNone(request.data)

    def test_reject_invalid(self):
        for raw in (b'{}',b'bad',b'x'*130000):
            with patch.multiple(lesson_data,_checked=0,_last=None), patch.object(
                    lesson_data,'urlopen',return_value=io.BytesIO(raw)):
                self.assertIsNone(lesson_data.current())

    def test_reject_scout_and_conflicts(self):
        self.assertEqual(hud_values.read(Image.new('RGB',(1920,804))),{})
        self.assertEqual(hud_values.read(Image.new('RGB',(360,240))),{})
        combat={'view':'내 실제 교전'}
        with patch.object(hud_values,'read',side_effect=[dict(health=56,gold=28),dict(health=56,gold=21)]) as read:
            result=hud_values.confirmed([1,2,3],[combat,{'view':'판별 불가'},combat])
            self.assertEqual(result,dict(health='56'))
            self.assertEqual(read.call_count,2)
        with patch.object(hud_values,'read',return_value=dict(gold=10)):
            self.assertEqual(hud_values.confirmed([1],[combat]),{})
