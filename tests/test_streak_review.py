"""Only independently corroborated counters on adjacent PvP rounds may be compared."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

import board_cues
import recordings


def group(index, stage, start, **extra):
    slots = ['planning', 'opening', 'last']
    views = [dict(number=i, view=view, visibleStage='', basis='표시')
             for i, view in enumerate(['내 준비 화면', '내 실제 교전', '판별 불가'], 1)]
    review = dict(analysisProvider='local', verdict='판단 보류', endStreak='',
                  streak=board_cues.label(start), perspectives=views,
                  streakReadings={'planning': start, 'opening': start})
    return dict(index=index, stage=stage, reviewFrames=slots, frames=slots,
                frameTimes=dict(planning=15, opening=23, last=46), review=review, **extra)


class StreakReview(unittest.TestCase):
    def setUp(self):
        self.match = dict(status='complete', groups=[group(1, '3-1', -2), group(2, '3-2', 1)])
        self.a, self.b = self.match['groups']

    def estimate(self):
        return board_cues.for_display(self.match)['groups'][0].get('streakEstimate')

    def test_legacy_economy_reversals_are_display_only_and_require_consistent_counters(self):
        review = self.a['review']
        review.update(economy=dict(best='판단 보류', reason='연패 중입니다. 남은 체력을 확인하세요.'),
                      verdict='승리', endStreak='1연승')
        review['streakReadings']['last'] = 1
        def displayed():
            before = deepcopy(self.match)
            result = board_cues.for_display(self.match)['groups'][0]['review']['economy']['reason']
            self.assertEqual(self.match, before)
            return result
        self.assertIn('2연패가 끊겼', displayed())
        review['streakReadings']['last'] = -3
        self.assertIn('종료 흐름은 확인되지', displayed())
        review.update(verdict='판단 보류', endStreak='')
        del review['streakReadings']['last']
        self.assertEqual(self.estimate()['verdict'], '승리')
        self.assertNotIn('끊겼', displayed())
        self.a['frameTimes']['opening'] = self.a['frameTimes']['planning']
        self.assertNotIn('2연패', displayed())
        review['economy']['reason'] = '별도 분석'
        self.assertEqual(displayed(), '별도 분석')

    def test_economy_does_not_treat_partial_health_or_missing_end_as_a_result(self):
        reason = board_cues.economy_reason
        self.assertIn('4연승이 끊겼', reason(4,-1,{}))
        self.assertIn('종료 무렵 5연승', reason(4,5,{}))
        self.assertIn('종료 무렵 3연패', reason(-2,-3,{}))
        self.assertIn('종료 흐름은 확인되지', reason(-2,2,{}))
        self.assertIn('일부 화면', reason(4,5,dict(healthSource='partial',health='9')))
        self.assertNotIn('체력 9', reason(4,5,dict(healthSource='partial',health='9')))
        self.assertNotIn('체력 9', reason(4,5,dict(health='9')))

    def test_following_start_is_only_a_display_estimate(self):
        self.b['review'].update(analysisProvider='cloud', verdict='패배')
        previous = deepcopy(self.match)
        self.assertEqual(self.estimate(), dict(verdict='승리', index=2, stage='3-2', streak='1연승'))
        self.assertEqual(previous, self.match)
        self.match['groups'][1] = group(2, '3-2', -3)
        self.assertEqual(self.estimate()['verdict'], '패배')
        self.match['groups'][1] = group(2, '3-2', -4)
        self.assertIsNone(self.estimate())

    def test_missing_or_repeated_stage_and_incomplete_matches_are_not_bridged(self):
        for key, value in [('autoPending', True), ('recoveredEnd', True), ('status', 'recording')]:
            self.setUp()
            self.match[key] = value
            self.assertIsNone(self.estimate())
        for index, stage in [(2, '3-4'), (2, '3-3'), (2, '4-1'), (3, '3-2'), (2, None)]:
            self.setUp()
            self.b.update(index=index, stage=stage)
            self.assertIsNone(self.estimate())
        self.setUp()
        self.match['groups'].append(group(3, '3-2', 1))
        self.assertIsNone(self.estimate())

    def test_explicit_neutral_only(self):
        for a,b,c in [('3-3','3-4','3-5'),('4-6','4-7','5-1')]:
            self.match['groups'] = [group(1,a,-2),dict(index=2,stage=b,review=dict(verdict='판단 보류')),group(3,c,-3)]
            self.assertEqual(self.estimate()['verdict'],'패배')
            self.match['groups'][1]['review']['factors']=[{}]
            self.assertIsNone(self.estimate())
            del self.match['groups'][1]
            self.assertIsNone(self.estimate())

    def test_never_replace_observed_or_ambiguous_end(self):
        for extra in [dict(verdict='패배'), dict(endStreak='1연승'),
                      dict(streakReadings={'planning': -2, 'opening': -2, 'last': -2})]:
            self.setUp()
            self.a['review'].update(extra)
            self.assertIsNone(self.estimate())
        self.setUp()
        for g in self.match['groups']:
            del g['review']['streakReadings']
        self.assertEqual(self.estimate()['verdict'], '승리')
        self.a['review']['perspectives'][-1]['basis'] = '종료 무렵 연속 기록 표시 · 2연패'
        self.assertIsNone(self.estimate())

    def test_reject_scouts_duplicates_corruption_and_external_model(self):
        for change in [dict(captureGaps=[dict(after=14, seconds=12)]), dict(error='failed'), dict(viewBreaks=[12]), dict(compactShopFrames=['planning']),
                       dict(frameTimes=dict(planning=6, opening=6, last=49)), dict(frameTimes={}),
                       dict(frameTimes=None), dict(reviewFrames=['opening']), dict(review=None)]:
            self.setUp()
            self.b.update(change)
            self.assertIsNone(self.estimate())
        for change in [dict(viewBlocked=True), dict(analysisProvider='openai'), dict(streakReadings={}),
                       dict(streakReadings=dict(planning=-1, opening=1)), dict(streakReadings=None)]:
            self.setUp()
            self.b['review'].update(change)
            self.assertIsNone(self.estimate())
        self.setUp()
        self.b['review']['perspectives'][1].update(view='정찰')
        self.assertIsNone(self.estimate())

    def test_supplement_only_agreeing_markers(self):
        with patch('board_cues.counter', side_effect=lambda value: value):
            readings = {'opening': -2, 'last': 1}
            self.assertEqual(board_cues.recover_start(readings, [('middle', -2)]), -2)
            self.assertEqual(readings['middle'], -2)
            self.assertIsNone(board_cues.recover_start({}, [('middle', 2), ('first', -1)]))
            self.assertIsNone(board_cues.recover_start({'opening': 2, 'planning': 3}, [('first', 2)]))
            self.assertIsNone(board_cues.recover_start({'last': 1}, [('first', 1)]))

    def test_fallback_never_reuses_alias_or_scout(self):
        self.a.update(frames=self.a['frames'] + ['first', 'middle'])
        self.a['frameTimes'].update(first=0, middle=15)
        def probes():
            return list(recordings.earlier_frames(Path('unused'), self.a, self.a['reviewFrames']))
        with patch('recordings.load_capture', return_value={'_frame': 'sample'}) as load, \
                patch('recordings.compact_shop_button', return_value=False):
            self.assertEqual(probes(), [('first', 'sample')])
            self.a.update(compactShopFrames=['first'])
            self.assertFalse(probes())
            self.a.update(compactShopFrames=[], viewBreaks=[3])
            self.assertFalse(probes())
            load.assert_called_once()
