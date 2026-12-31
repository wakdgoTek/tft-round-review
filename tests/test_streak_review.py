"""Only independently corroborated counters on adjacent PvP rounds may be compared."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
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

    def alias(self, end):
        self.a.update(frames=['planning','both-bars','combat-sample','last'], compactShopFrames=[],
                      frameTimes={'planning':23,'both-bars':29,'combat-sample':38,'last':end})
        self.a['reviewFrames'] = recordings.review_frames(self.a)
        self.a['review'].update(streakReadings={'planning':-2,'combat-sample':-2},
                                perspectives=[dict(number=i, visibleStage='', basis='표시',
                                    view='내 실제 교전' if k=='both-bars' else '판별 불가')
                                    for i,k in enumerate(self.a['reviewFrames'],1)])

    def test_display_does_not_promote_a_deduplicated_end_to_an_opening_vote(self):
        self.alias(46)
        self.assertEqual(self.estimate()['verdict'],'승리')
        self.alias(38)
        self.assertNotIn('last', self.a['reviewFrames'])
        self.assertIsNone(self.estimate())
        # A separate earlier reading still corroborates the opening.
        self.a['review']['streakReadings']={'planning':-2,'both-bars':-2}
        self.assertEqual(self.estimate()['verdict'],'승리')
        self.a['review']['perspectives'][0]['view']='내 결과 화면'
        self.assertIsNone(self.estimate())

    def test_end_alias_remains_a_board_candidate_without_voting_for_the_streak(self):
        def analyze(payload, key):
            captures=payload['captures']
            readings={}
            _,best,start,_=board_cues.inspect([c['slot'] for c in captures],captures,'3-1',readings=readings)
            return best[0],start,readings
        reader=SimpleNamespace(root=Path('unused'),provider='cloud',analyze=analyze)
        def prepare(end):
            self.alias(end)
            with patch('recordings.load_capture',side_effect=lambda path,slot,**kw:dict(slot=slot)), \
                    patch('board_cues.compact_shop_button',return_value=False), \
                    patch('board_cues.markers',side_effect=lambda k:([1,2],[3,4]) if k=='combat-sample' else ([],[])), \
                    patch('board_cues.counter',side_effect=lambda k:-2 if k in ('planning','combat-sample') else None):
                return recordings.Recorder._prepare_group(reader,'sample',{'patch':'19.2'},self.a,'')[0]
        self.assertEqual(prepare(46),(3,-2,{'planning':-2,'combat-sample':-2}))
        self.assertEqual(prepare(38),(3,None,{'planning':-2}))

    def adjacent(self, opening=-3, end=None):
        a,b,c=group(1,'3-1',1),group(2,'3-2',opening),group(3,'3-3',-4)
        for g in (a,b,c):
            g['review'].update(factors=[dict(captureNumber=2)],state=dict(stage=g['stage']))
        a['review'].update(verdict='승리',endStreak='2연승')
        a['review']['streakReadings']['last']=2
        b['review']['state'].update(health='14',healthSource='combat')
        if end:
            b['review'].update(verdict=board_cues.transition(opening,end),endStreak=board_cues.label(end))
            b['review']['streakReadings']['last']=end
        reason=board_cues.economy_reason(opening,end,b['review']['state'])
        b['review']['economy']=dict(best='판단 보류',reason=reason)
        return dict(status='complete',groups=[a,b,c])

    def test_conflicting_start_is_display_only_and_cannot_seed_next_estimate(self):
        for end in (None,-4):
            for old in (True,False):
                with self.subTest(end=end,old=old):
                    match=self.adjacent(end=end)
                    current=match['groups'][1]
                    if old:
                        current['review']['economy']['reason']='연패 중입니다. 추가 지출을 확인하세요.'
                    if not end:
                        current['streakEstimate']=dict(verdict='패배',streak='4연패')
                    original=deepcopy(match)
                    display=board_cues.for_display(match)
                    flagged=display['groups'][1]
                    self.assertIs(flagged.get('streakConflict'),True)
                    self.assertNotIn('streakEstimate',flagged)
                    self.assertNotIn('streakConflict',flagged['review'])
                    for key in ('verdict','streak','endStreak','streakReadings','state'):
                        self.assertEqual(flagged['review'][key],current['review'][key])
                    reason=flagged['review']['economy']['reason']
                    self.assertIn('체력 14',reason)
                    self.assertNotIn('연패',reason)
                    self.assertEqual(match,original)
                    self.assertEqual(board_cues.for_display(display),display)
        match=self.adjacent()
        self.assertNotIn('streakEstimate',board_cues.for_display(match)['groups'][1])
        match['groups'][1]['review']['economy']['reason']='별도 분석'
        self.assertEqual(board_cues.for_display(match)['groups'][1]['review']['economy']['reason'],'별도 분석')

    def test_confirmed_end_compares_only_with_a_verified_opening(self):
        match=self.adjacent(2,3)
        match['groups'][2]=group(3,'3-3',3)
        self.assertEqual(board_cues.for_display(match),match)
        for case in ('held','scout','late','late-selected','late-basis','missing','mismatch',
                     'gap','alias','reversed','duplicate','unverified','stage'):
            with self.subTest(case=case):
                match=self.adjacent()
                a,b,c=match['groups']
                if case=='held': a['review']['verdict']='판단 보류'
                if case=='scout': a['review']['perspectives'][0]['view']='정찰'
                if case=='late': b['review']['streakReadings']={'planning':-3,'last':-3}
                if case=='late-selected':
                    b['review']['factors'][0]['captureNumber']=3
                    b['review']['perspectives'][-1]['view']='내 실제 교전'
                if case=='late-basis': b['review']['perspectives'][0]['basis']='종료 무렵 연속 기록 표시 · 3연패'
                if case=='missing': a['review']['endStreak']=''
                if case=='mismatch': a['review']['streakReadings']['last']=-1
                if case=='gap': a['captureGaps']=[dict(after=30,seconds=10)]
                if case=='alias': a['frameTimes']['last']=a['frameTimes']['opening']
                if case=='reversed': b['frameTimes']['last']=2
                if case=='duplicate': match['groups'].append(group(4,'3-1',1))
                if case=='unverified': a['streakEstimate']=dict(verdict='승리',streak='2연승')
                if case=='stage': a['review']['state']['stage']='3-2'
                self.assertNotIn('streakConflict',board_cues.for_display(match)['groups'][1])

    def test_conflict_only_crosses_one_explicit_neutral_round(self):
        a,b,c=self.adjacent()['groups']
        for g,i,stage in ((a,1,'3-3'),(b,3,'3-5'),(c,4,'3-6')):
            g.update(index=i,stage=stage)
            g['review']['state']['stage']=stage
        neutral=dict(index=2,stage='3-4',review=dict(verdict='판단 보류'))
        match=dict(status='complete',groups=[a,neutral,b,c])
        shown=board_cues.for_display(match)['groups']
        self.assertNotIn('streakConflict',shown[1])
        self.assertTrue(shown[2]['streakConflict'])
        self.assertNotIn('streakEstimate',shown[2])
        neutral['reviewFailed']=True
        self.assertNotIn('streakConflict',board_cues.for_display(match)['groups'][2])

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
