import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

import app
from recordings import MatchCapture, Recorder, compact_shop_button, opposing_bar_candidate, review_frames, saved_compact_views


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

    def test_two_readings_can_bridge_one_missing_hud_without_moving_a_scout(self):
        clear = Image.new('RGB', (800, 450), '#272735')
        scout = clear.copy()
        with tempfile.TemporaryDirectory() as tmp, patch('recordings.compact_shop_button', side_effect=lambda im: im is scout):
            match = MatchCapture(Path(tmp), '19.2')
            match.frame('3-1', 100, clear)
            match.frame('3-1', 102, clear)
            first = json.loads(json.dumps(match.groups[0]))
            match.frame('3-2', 150, clear)
            match.frame(None, 152, scout)
            self.assertEqual(match.groups, [first])
            match.frame('3-2', 154, clear)
            match.finish(True, auto_analyze=True)
            before, after = match.groups
            self.assertEqual(before, first)
            self.assertTrue(match.manifest['autoPending'])
            self.assertTrue(after['stageRechecked'])
            self.assertEqual((after['stage'], after['viewBreaks']), ('3-2', [2]))
            self.assertEqual(after['frameTimes'], {'first':0, 'last':4})

    def test_scout_marker_survives_rejected_provisional_stage_and_breaks_frame_pair(self):
        clear = Image.new('RGB', (800, 450), '#272735')
        scout, fight = clear.copy(), clear.copy()
        with tempfile.TemporaryDirectory() as tmp, patch('recordings.compact_shop_button', side_effect=lambda im: im is scout), \
                patch('recordings.opposing_bar_candidate', side_effect=lambda im: im is fight):
            match = MatchCapture(Path(tmp), '19.2')
            for t in (100, 102, 124):
                match.frame('3-2', t, clear)
            match.frame('3-3', 125, scout)
            match.frame('3-2', 126, fight)
            group, = json.loads((match.directory/'match.json').read_bytes())['groups']
            self.assertEqual(group['viewBreaks'], [25])
            self.assertIn('both-bars', group['frames'])
            self.assertNotIn('before-bars', group['frames'])
            self.assertEqual(group['stage'], '3-2')

    def test_stage_confirmation_requires_distinct_samples_and_no_contradictions(self):
        clear = Image.new('RGB', (800, 450), '#272735')
        for tail in ([(100,'3-2')], [(101,None),(102,None),(103,'3-2')],
                     [(102,None),(108,'3-2')], [(101,'3-3'),(102,'3-2')]):
            with self.subTest(tail=tail), tempfile.TemporaryDirectory() as tmp:
                match = MatchCapture(Path(tmp), '19.2')
                match.frame('3-2', 100, clear)
                for stamp, stage in tail:
                    match.frame(stage, stamp, clear)
                match.finish(True, auto_analyze=True)
                self.assertFalse(match.manifest['autoPending'])
                self.assertFalse(any(g['stage'] for g in match.groups))

    def test_old_frames_keep_chronological_ai_numbers(self):
        group = {'frames': ['first', 'last', 'middle']}
        self.assertEqual(review_frames(group), ['first', 'middle', 'last'])

    def test_review_includes_board_after_travel_even_with_duplicate_slots(self):
        times = {'before-bars': 27.2, 'planning': 27.2, 'both-bars': 28.7, 'opening': 28.7,
                 'opening-alt': 31.8, 'opening-late': 34.8, 'combat-sample': 39.3, 'last': 75.6}
        chosen = review_frames({'frames': list(times), 'frameTimes': times})
        self.assertIn('opening-alt', chosen)
        self.assertEqual(len({times[slot] for slot in chosen}), 5)

    def test_next_round_capture_cannot_explain_previous_fight(self):
        report = json.loads((app.ROOT / 'demo.json').read_bytes())
        report['perspectives'] = [dict(number=1, view='내 실제 교전', beforeMovement=True,
                                       basis='교전 표시', visibleStage='2-1')]
        for board in report['boards'].values():
            board['captureNumber'] = 1
        report['factors'] = [{'captureNumber': 1}]
        app.apply_viewpoint_checks(report, 1, {'stage': '1-4'})
        self.assertEqual(report['perspectives'][0]['view'], '판별 불가')
        self.assertEqual(report['boards']['opponent']['coverage'], '미확인')
        self.assertFalse(report['factors'])

    def test_compact_shop_frames_remain_available_but_clear_evidence_is_preferred(self):
        times = {'first': 0, 'middle': 15, 'planning': 27, 'opening': 29, 'opening-alt': 32,
                 'before-bars': 33, 'both-bars': 35, 'combat-sample': 40, 'last': 66}
        group = dict(index=3, frames=list(times), frameTimes=times)
        normal = Image.new('RGB', (800, 450), '#272735')
        compact = normal.copy()
        draw = ImageDraw.Draw(compact)
        draw.rectangle((342, 387, 458, 431), fill='#30bfda')
        draw.rectangle((353, 393, 447, 427), fill='#254261')
        self.assertTrue(compact_shop_button(compact))
        self.assertFalse(compact_shop_button(normal))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for slot in times:
                image = compact if slot in ('planning', 'opening') else normal
                image.save(folder / f'3-{slot}.jpg', quality=88)
            group['compactShopFrames'] = saved_compact_views(folder, group)
        self.assertEqual(group['compactShopFrames'], ['planning', 'opening'])
        chosen = review_frames(group)
        self.assertIn('middle', chosen)
        self.assertIn('opening-alt', chosen)
        self.assertFalse(set(chosen).intersection(group['compactShopFrames']))
        self.assertEqual(group['frames'], list(times))

    def test_scout_view_does_not_claim_the_first_combat_or_followup_slots(self):
        clear = Image.new('RGB', (800, 450), '#272735')
        scout = clear.copy()
        draw = ImageDraw.Draw(scout)
        draw.rectangle((342, 387, 458, 431), fill='#30bfda')
        draw.rectangle((353, 393, 447, 427), fill='#254261')
        with tempfile.TemporaryDirectory() as tmp, patch('recordings.opposing_bar_candidate', return_value=True):
            match = MatchCapture(Path(tmp), '19.2')
            for stamp in (100, 102, 121, 125, 126, 128, 130, 132, 138, 139, 141):
                image = scout if stamp in (125,126,128,138,139) else clear
                match.frame('3-2', stamp, image.copy())
            match.finish(True)
            group, = json.loads((match.directory/'match.json').read_bytes())['groups']
            self.assertEqual(group['viewBreaks'], [25, 38])
            self.assertEqual(group['frameTimes']['both-bars'], 30)
            self.assertEqual(group['frameTimes']['combat-sample'], 41)
            self.assertNotIn('before-bars', group['frames'])
            self.assertIn('opening', group['compactShopFrames'])
            self.assertNotIn('opening', review_frames(group))
            self.assertIn('both-bars', review_frames(group))

    def test_short_round_and_duplicate_slots_exclude_even_one_flagged_timestamp(self):
        group = dict(frames=['first','opening','both-bars','last'], compactShopFrames=['opening','last'],
                     frameTimes={'first':0,'opening':24,'both-bars':24,'last':45})
        self.assertEqual(review_frames(group), ['first'])
        self.assertEqual(len(group['frames']), 4)

    def test_all_flagged_is_local_even_with_an_external_provider_selected(self):
        def analyze(payload, key):
            self.assertEqual(key, '')
            self.assertTrue(payload['local'] and payload['builtin'])
            self.assertFalse(payload['cloud'] or payload['captures'])
            return app.analyze_review(payload, key, recorded=True, local=True, builtin=True)
        with tempfile.TemporaryDirectory() as tmp, patch('app.request_review') as paid, \
                patch('app.cloud_coach.predict') as cloud, patch('app.local_ai.generate') as local:
            rec = Recorder(Path(tmp), lambda: '19.2', analyze)
            group = dict(frames=['first'], stage='3-1', index=1, compactShopFrames=['first'])
            for provider in ('openai', 'cloud', 'builtin', 'local'):
                rec.provider = provider
                report, names = rec._prepare_group('0'*32, {'patch':'19.2'}, group, 'never-use')
                self.assertFalse(names or report['factors'] or report['adjustments'] or report.get('gear'))
                self.assertTrue(report['viewBlocked'])
                self.assertEqual(report['verdict'], '판단 보류')
            paid.assert_not_called()
            cloud.assert_not_called()
            local.assert_not_called()
            with self.assertRaises(ValueError):
                app.analyze_review({'captures':[], 'viewBlocked':True}, '', local=True, builtin=True)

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
