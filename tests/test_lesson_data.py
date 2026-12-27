import io
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import app
import hud_values
import lesson_data


class PublicLessons(unittest.TestCase):
    def test_gold_layout_rejects_truncated_digit_pairs_and_clipped_edges(self):
        mask = np.zeros((24,60),dtype=bool)
        mask[7:18,23:31] = hud_values._GLYPHS[3]
        self.assertIsNone(hud_values._cash_digits(mask))
        mask[7:18,33:41] = hud_values._GLYPHS[6]
        self.assertEqual(hud_values._cash_digits(mask),[3,6])
        for x,y in [(21,8),(41,9)]:
            clipped=mask.copy()
            clipped[y,x:x+2]=True
            self.assertIsNone(hud_values._cash_digits(clipped))
        mask[:,23:31]=False
        self.assertIsNone(hud_values._cash_digits(mask))

    def test_contrast_retries_never_count_as_independent_frames(self):
        light = np.zeros((24,60),dtype=np.uint8)
        for primary, retries, expected in [
                ([None,1],[[3,1],[3,1]],31),
                ([None,1],[[3,1]],None),
                ([None,1],[[3,1],[3,1],[8,1]],None),
                ([0],[[0],[8]],None),
                ([8],[[0],[8]],None),
                ([None,3],[[3],[3]],None),
                ([0],[[0]],0)]:
            with patch.object(hud_values,'_cash_digits',side_effect=retries+[None]*(6-len(retries))):
                self.assertEqual(hud_values._gold(light,primary),expected)
        with patch.object(hud_values,'_cash_digits') as retry:
            self.assertEqual(hud_values._gold(light,[5,2]),52)
            retry.assert_not_called()

    def test_gold_conflicts_and_partial_numbers_do_not_leak_into_advice(self):
        views=[dict(view='내 실제 교전')]*3
        for middle,expected in [({},[]),({'gold':31},['gold']),({'gold':55,'level':9},['level'])]:
            votes=[dict(gold=55,level=8),{'level':8,**middle},dict(gold=55,level=8)]
            with patch.object(hud_values,'read',side_effect=votes):
                conflicts=[]
                values=hud_values.confirmed(range(3),views,conflicts=conflicts)
                self.assertEqual(conflicts,expected)
                self.assertEqual(values,{'gold':'55'} if expected==['level'] else {'level':'8'})

    def test_report_explains_conflicting_balances_but_keeps_an_independent_level(self):
        views=[dict(number=i,view='내 실제 교전',basis='교전') for i in (1,2,3)]
        points=[(500,250),(620,300)]
        payload=dict(captures=[{}]*3,details={'stage':'3-2'})
        content=[dict(type='recorded_frame',frame=Image.new('RGB',(1280,720)))]*3
        with patch('board_cues.inspect',return_value=(views,(1,points,points),None,None)), \
                patch.object(hud_values,'read',side_effect=[dict(gold=v,level=8) for v in (57,57,33)]), \
                patch.object(app,'catalog_for',return_value=None),patch.object(app.gear_evidence,'inspect',return_value=None):
            report=app.board_review(payload,content,True,builtin=True)
        self.assertEqual(report['state']['gold'],'확인 필요')
        self.assertEqual(report['state']['level'],'8')
        self.assertTrue(any('골드 수치' in s for s in report['unknowns']))
        self.assertNotIn('골드 57',str(report['evidence']))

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
