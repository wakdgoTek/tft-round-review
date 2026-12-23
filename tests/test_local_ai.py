import base64
import io
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

import app
import board_cues as cues
import local_ai


class LocalTests(unittest.TestCase):
    def test_counter_and_transition(self):
        image = Image.new('RGB', (1920, 804))
        draw = ImageDraw.Draw(image)
        draw.rectangle((1019, 655, 1029, 667), fill='orange')
        draw.rectangle((1050, 657, 1053, 668), fill='white')
        self.assertEqual(cues.counter(image), 1)
        draw.rectangle((1019, 655, 1029, 667), fill='blue')
        self.assertEqual(cues.counter(image), -1)
        self.assertEqual(cues.transition(1, 2), '승리')
        self.assertEqual(cues.transition(3, -1), '패배')
        self.assertEqual(cues.transition(-2, 1), '승리')
        self.assertEqual(cues.transition(-1, -2), '패배')
        for a, b in [(2, 2), (3, 5), (None, 1), (-1, None)]:
            self.assertIsNone(cues.transition(a, b))

    def test_no_scouting_or_pve_inference(self):
        image = Image.new('RGB', (1280, 720))
        draw = ImageDraw.Draw(image)
        for x in (520, 620):
            draw.rectangle((x, 160, x+42, 164), fill='red')
            draw.rectangle((x, 350, x+42, 354), fill='lime')
        self.assertEqual([len(items) for items in cues.markers(image)], [2, 2])
        stream = io.BytesIO()
        image.save(stream, 'PNG')
        payload = {'details': {'stage': '3-6'}, 'captures': [{'phase': '미지정', 'compactShop': True,
                   'data': 'data:image/png;base64,' + base64.b64encode(stream.getvalue()).decode()}]}
        with patch('app.request_review') as paid, patch('local_ai.generate') as model:
            result = app.analyze_review(payload, '', recorded=True, local=True)
            self.assertFalse(result['adjustments'])
            model.assert_not_called()
            payload['captures'][0]['compactShop'] = False
            payload['details']['stage'] = '3-7'
            app.analyze_review(payload, '', recorded=True, local=True)
            model.assert_not_called()
            payload['details']['stage'] = '3-6'
            model.return_value = {'drill': '전열 조정'}
            result = app.analyze_review(payload, '', recorded=True, local=True)
            self.assertTrue(result['adjustments'])
            self.assertEqual(result['verdict'], '판단 보류')
            paid.assert_not_called()

    def test_no_cloud_fallback_or_invalid_choices(self):
        schema = app.obj(drill=app.choices('A', 'B'))
        with patch('local_ai._host', return_value=local_ai.STANDARD), patch('local_ai._request') as request:
            request.return_value = {'models': []}
            with self.assertRaisesRegex(RuntimeError, 'ollama pull'):
                local_ai.generate('prompt', schema)
            request.side_effect = [{'models': [{'name': local_ai.MODEL}]},
                                   {'message': {'content': '{"drill":"C"}'}}]
            with self.assertRaisesRegex(RuntimeError, '불완전'):
                local_ai.generate('prompt', schema)
            self.assertEqual(request.call_args.args[0], local_ai.STANDARD)
            self.assertEqual(request.call_args.args[2]['keep_alive'], '15s')
