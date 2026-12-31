"""The same number of saved reviews does not imply the same combat evidence."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import board_cues
import catalog
import recordings
import unit_evidence


class RecognitionRefresh(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.recorder = recordings.Recorder(Path(folder.name), lambda: '19.2', None)
        self.data = json.loads(catalog.BUNDLED.read_bytes())
        self.identifier = 'a'*32
        self.directory = self.recorder.root / self.identifier
        self.directory.mkdir(parents=True)
        self.path = self.directory/'match.json'
        self.group = dict(index=1, stage='3-2', frames=['opening','both-bars','opening-alt'],
                          reviewFrames=['opening','opening-alt'], frameTimes={'opening':20,'both-bars':20,'opening-alt':23},
                          review=dict(analysisProvider='local', factors=[dict(captureNumber=1)],
                                      perspectives=[dict(number=1, view='내 실제 교전'),dict(number=2, view='내 실제 교전')],
                                      gear=dict(capture=1, holders=[])))
        self.match = dict(id=self.identifier, groups=[self.group], patch=self.data['patchAtSync'],
                          started='2026-12-20T04:00:00+00:00', ended='2026-12-20T04:35:00+00:00')
        self.save()
        mock = patch.object(unit_evidence, 'result_boards', return_value=[])
        mock.start()
        self.addCleanup(mock.stop)

    def save(self):
        recordings.write_json(self.path, self.match)

    def cached(self):
        return unit_evidence.cached(self.recorder, self.identifier, self.data)

    def seed_previous(self, recovered=False):
        import lineup_review
        local = patch.object(catalog, 'DATA_DIR', self.directory)
        local.start()
        self.addCleanup(local.stop)
        holder = dict(team=1, unitId='A', items=[dict(id='armor')])
        row = dict(index=1, stage='3-2', teams=[[], []],
                   gear=dict(capture=2 if recovered else 1, holders=[holder]))
        if recovered:
            row['recoveredFrom'] = 1
        previous = dict(groups={'1':row}, indices=[1], revision=42, bodyLibrary=[0, 0, 0],
                        evidenceKey=recordings.recognition_key(self.match), lineupRevision=lineup_review.REVISION,
                        version=self.data['dataVersion'], patch=self.data['patchAtSync'],
                        catalogRevision=self.data.get('dataRevision'))
        self.cache_file = self.directory/'postgame-units.json'
        recordings.write_json(self.cache_file, previous)
        return previous

    def test_previous_board_survives_missing_and_empty_frames_and_snapshot_reads(self):
        old = self.seed_previous(recovered=True)
        before = self.cache_file.read_bytes()
        with patch.object(unit_evidence, 'analyze') as analyze:
            self.assertEqual(self.cached(), old)
            (self.directory/'1-opening.jpg').write_bytes(b'primary')
            (self.directory/'1-opening-alt.jpg').touch()
            self.assertEqual(self.cached(), old)
            (self.directory/'1-opening-alt.jpg').write_bytes(b'other')
            self.assertEqual(unit_evidence.cached(self.recorder, self.identifier, self.data, snapshot_only=True), old)
            analyze.assert_not_called()
        self.assertEqual(self.cache_file.read_bytes(), before)

    def test_alternate_cannot_be_reused_when_its_original_slot_is_wrong(self):
        old = self.seed_previous(recovered=True)
        old['groups']['1']['recoveredFrom'] = 2
        recordings.write_json(self.cache_file, old)
        self.assertEqual(unit_evidence.cached(self.recorder, self.identifier, self.data, snapshot_only=True), {})

    def test_complete_reanalysis_upgrades_once(self):
        old = self.seed_previous()
        (self.directory/'1-opening.jpg').write_bytes(b'primary')
        fresh = deepcopy(old)
        fresh['groups']['1']['sourceUpdated'] = True
        with patch.object(unit_evidence, 'analyze', return_value=fresh) as analyze:
            result = self.cached()
            self.assertEqual(result['revision'], unit_evidence.CACHE_REVISION)
            self.assertTrue(result['groups']['1']['sourceUpdated'])
            self.assertEqual(self.cached(), result)
            analyze.assert_called_once()

    def check_gear_refresh(self, recovered):
        old = self.seed_previous(recovered=recovered)
        gear = old['groups']['1']['gear']
        gear['holders'][0].update(x=.4, y=.2, items=[
            dict(id='armor',similarity=.92), dict(id='bow',similarity=.95)])
        recordings.write_json(self.cache_file, old)
        before = self.cache_file.read_bytes()
        for name in ('opening', 'opening-alt'):
            (self.directory/f'1-{name}.jpg').write_bytes(b'present')
        for change in ('missing', 'icon', 'name', 'alternate', 'capture', 'wrong', 'later', 'result', 'scout'):
            with self.subTest(change=change):
                self.cache_file.write_bytes(before)
                fresh = deepcopy(old)
                row = fresh['groups']['1']
                rack = row['gear']['holders'][0]
                if change == 'missing':
                    row['gear']['holders'].clear()
                elif change == 'icon':
                    rack['items'].pop()
                elif change == 'name':
                    rack.pop('unitId')
                elif change == 'alternate':
                    row.pop('recoveredFrom',None)
                    row['gear']['capture'] = 2
                elif change == 'capture':
                    row['gear']['capture'] = 99
                elif change == 'wrong':
                    row['recoveredFrom'] = 2
                elif change == 'later':
                    rack['items'][0]['later'] = True
                elif change == 'result':
                    rack['items'][1]['fromResult'] = True
                else:
                    rack['items'][0]['capture'] = 1 if recovered else 2
                self.recorder._failed_unit_refresh = None
                with patch.object(unit_evidence,'analyze',return_value=fresh) as analyze:
                    self.assertEqual(self.cached(),old)
                    self.assertEqual(self.cached(),old)
                    analyze.assert_called_once()
                self.assertEqual(self.cache_file.read_bytes(),before)
        self.recorder._failed_unit_refresh = None
        self.cache_file.write_bytes(before)
        fresh = deepcopy(old)
        fresh['groups']['1']['gear']['holders'][0]['items'].append(dict(id='vest',similarity=.93))
        with patch.object(unit_evidence,'analyze',return_value=fresh) as analyze:
            result = self.cached()
            self.assertEqual(result['revision'],unit_evidence.CACHE_REVISION)
            self.assertEqual(len(result['groups']['1']['gear']['holders'][0]['items']),3)
            self.assertEqual(self.cached(),result)
            analyze.assert_called_once()

    def test_primary_gear_survives_incomplete_reanalysis(self):
        self.check_gear_refresh(False)

    def test_verified_retry_gear_survives_incomplete_reanalysis(self):
        self.check_gear_refresh(True)

    def test_weak_racks_and_old_estimates_do_not_pin_a_stale_cache(self):
        old = self.seed_previous()
        (self.directory/'1-opening.jpg').write_bytes(b'present')
        for flags in ({'similarity':.74}, {'recovered':True}, {'fromResult':True},
                      {'later':True}, {'capture':2}, {'similarity':True}, {'similarity':1.1}):
            with self.subTest(flags=flags):
                old['groups']['1']['gear']['holders'][0]['items'] = [dict({'id':'bow','similarity':.95},**flags)]
                recordings.write_json(self.cache_file,old)
                fresh = deepcopy(old)
                fresh['groups']['1']['gear']['holders'].clear()
                with patch.object(unit_evidence,'analyze',return_value=fresh):
                    self.assertEqual(self.cached()['revision'],unit_evidence.CACHE_REVISION)
        rack = old['groups']['1']['gear']['holders'][0]
        rack.update(unitSource='기물 외형 추정', items=[dict(id='bow',similarity=.95)])
        recordings.write_json(self.cache_file,old)
        fresh = deepcopy(old)
        fresh['groups']['1']['gear']['holders'][0].pop('unitId')
        with patch.object(unit_evidence,'analyze',return_value=fresh):
            self.assertEqual(self.cached()['revision'],unit_evidence.CACHE_REVISION)

    def test_reanalysis_cannot_drop_an_opening_or_move_it_back_to_the_wrong_frame(self):
        old = self.seed_previous(recovered=True)
        before = self.cache_file.read_bytes()
        for name in ('opening','opening-alt'):
            (self.directory/f'1-{name}.jpg').write_bytes(b'present')
        earlier = deepcopy(old)
        earlier['groups']['1']['gear'] = dict(capture=1,holders=[])
        for failure in (None, {}, dict(groups={}), OSError(), earlier):
            self.recorder._failed_unit_refresh = None
            with patch.object(unit_evidence, 'analyze', side_effect=[failure]) as analyze:
                self.assertEqual(self.cached(), old)
                analyze.assert_called_once()
            self.assertEqual(self.cache_file.read_bytes(), before)

    def test_reopening_truncated_source_waits_until_repair_or_cooldown(self):
        old = self.seed_previous()
        path = self.directory/'1-opening.jpg'
        path.write_bytes(b'truncated')
        with patch.object(unit_evidence, 'analyze', return_value={}) as analyze, \
                patch.object(unit_evidence, 'monotonic', return_value=20) as clock:
            for _ in range(3):
                self.assertEqual(self.cached(), old)
            analyze.assert_called_once()
            clock.return_value = 81
            self.assertEqual(self.cached(), old)
            self.assertEqual(analyze.call_count, 2)
            path.write_bytes(b'repaired source')
            analyze.return_value = deepcopy(old)
            self.assertEqual(self.cached()['revision'], unit_evidence.CACHE_REVISION)
            self.assertEqual(analyze.call_count, 3)

    def test_scout_correction_invalidates_fallback_even_during_failed_refresh(self):
        self.seed_previous()
        (self.directory/'1-opening.jpg').write_bytes(b'present')
        def correct(*args):
            self.group['review']['perspectives'][0]['view'] = '정찰'
            self.save()
            return {}
        with patch.object(unit_evidence, 'analyze', side_effect=correct) as analyze:
            self.assertEqual(self.cached(), {})
            analyze.assert_called_once()
            self.assertEqual(unit_evidence.cached(self.recorder, self.identifier, self.data, snapshot_only=True), {})

    def inspect_rounds(self, read, *, count=3, paused=lambda: False):
        match=dict(self.match,groups=[dict(self.group,index=i,stage=f'3-{i}') for i in range(1,count+1)])
        with patch.object(unit_evidence,'inspect_group',side_effect=read):
            return unit_evidence._inspect_rounds(self.directory,match,{},[],self.data,paused)

    def test_temporary_read_retries_same_fight_before_advancing_lineup(self):
        locked=PermissionError()
        locked.winerror=32
        for failure in (BlockingIOError(), InterruptedError(), TimeoutError(), locked):
            calls=[]
            def read(folder,g,roster,events,previous,data,bounds):
                calls.append((g['index'],previous))
                if len(calls)==2:
                    raise failure
                return dict(teams=[[dict(id=str(g['index']))],[]])
            rows=self.inspect_rounds(read)
            self.assertEqual(list(rows),['1','2','3'])
            self.assertEqual(calls,[(1,set()),(2,{'1'}),(2,{'1'}),(3,{'2'})])

    def test_read_retries_are_bounded_and_never_revisit_bad_frames_or_scouts(self):
        calls=[]
        def read(folder,g,*args):
            calls.append(g['index'])
            raise BlockingIOError()
        self.assertEqual(self.inspect_rounds(read,count=6),{})
        self.assertEqual(calls,[1,1,2,2,3,4,5,6])
        for failure in (PermissionError(),FileNotFoundError(),OSError('truncated image'),
                        ValueError(),IndexError(),KeyError(),TypeError(),None):
            calls.clear()
            def permanent(folder,g,*args):
                calls.append(g['index'])
                if failure:
                    raise failure
                return None
            self.assertEqual(self.inspect_rounds(permanent),{})
            self.assertEqual(calls,[1,2,3])
        calls.clear()
        self.assertIsNone(self.inspect_rounds(read,paused=lambda:bool(calls)))
        self.assertEqual(calls,[1])

    def test_followup_failures_do_not_drop_opening_boards_or_leak_partial_cues(self):
        def primary(folder,g,*args):
            return dict(teams=[[],[]],gear={'capture':1},_openingScene=True)
        def adjacent(folder,g,row,*args):
            row['_later']=(g['index'],[])
            if g['index']==1:
                raise KeyError()
        def banner(folder,g,row,*args):
            row.pop('_openingScene')
            row['_uncovered']=g['index']
            if g['index']==2:
                raise IndexError()
        with patch.object(unit_evidence,'check_adjacent',side_effect=adjacent), \
                patch.object(unit_evidence.enemy_vision,'supplement',side_effect=banner):
            rows=self.inspect_rounds(primary)
        self.assertEqual([r['gear']['capture'] for r in rows.values()],[1,1,1])
        self.assertEqual([k for k,r in rows.items() if '_later' in r],['2','3'])
        self.assertEqual([k for k,r in rows.items() if '_uncovered' in r],['1','3'])
        self.assertFalse(any('_openingScene' in r for r in rows.values()))

    def test_interrupted_read_never_commits_a_partial_cache(self):
        def interrupt(*args):
            self.recorder.active=True
            raise BlockingIOError()
        with patch.object(unit_evidence,'inspect_group',side_effect=interrupt) as read:
            self.assertEqual(self.cached(),{})
            self.assertEqual(read.call_count,1)
        self.assertFalse((self.directory/'postgame-units.json').exists())
        self.recorder.active=False
        with patch.object(unit_evidence,'inspect_group',side_effect=[TimeoutError(),None]) as read:
            first=self.cached()
            self.assertEqual(first['groups'],{})
            self.assertEqual(self.cached(),first)
            self.assertEqual(read.call_count,2)

    def test_log_rotation_can_supply_only_manual_choices_for_the_same_verified_rack(self):
        point=dict(team=1,x=.5,y=.239)
        rack=dict(point,items=[dict(id='armor',similarity=.93)])
        row=dict(index=1,stage='3-2',bars=[2,2],teams=[[],[]],
                 gear=dict(aspect=1.78,capture=1,holders=[rack],points=[point]))
        data=dict(self.data,units=[dict(id='X',stats=dict(range=1,startMana=0,maxMana=50))])
        old=dict(groups={'1':deepcopy(row)},indices=[1],evidenceKey='one',
                 patch=data['patchAtSync'],version=data['dataVersion'],catalogRevision=data['dataRevision'])
        old['groups']['1']['teams'][1]=[dict(id='X',source='교전 스킬 추정')]
        rack['openingMana']=0
        def run(existing=old, adjust=None):
            result=dict(groups={'1':deepcopy(row)},indices=[1],evidenceKey='one',
                        patch=data['patchAtSync'],version=data['dataVersion'],catalogRevision=data['dataRevision'])
            new=result['groups']['1']
            if adjust:
                adjust(new)
            unit_evidence.retain_review_candidates(dict(self.match,status='complete'),existing,result,data,self.path)
            self.assertNotIn('unitId',new['gear']['holders'][0])
            self.assertNotIn('suggestions',new['gear']['points'][0])
            self.assertEqual(new['teams'],[[],[]])
            return result,new['gear']['points'][0].get('reviewCandidates')
        refreshed, hints=run()
        self.assertEqual(hints,['X'])
        self.assertEqual(run(refreshed)[1],['X'])
        for change in (dict(evidenceKey='other'),dict(catalogRevision='other'),dict(indices=[])):
            self.assertIsNone(run(dict(old,**change))[1])
        for adjust in (lambda r:r['gear'].update(capture=2),
                       lambda r:r['gear']['holders'][0].update(openingMana=40),
                       lambda r:r['gear']['holders'][0]['items'][0].update(id='bow'),
                       lambda r:r['gear']['points'][0].update(bannerOverlap=True),
                       lambda r:r.update(bodyMatches=[dict(point,id='X')])):
            self.assertIsNone(run(adjust=adjust)[1])
        self.group['review']['perspectives'][0]['view']='정찰'
        self.assertIsNone(run()[1])

    def test_changed_viewpoint_invalidates_both_caches_but_prose_does_not(self):
        with patch.object(unit_evidence,'analyze',side_effect=lambda *args:dict(groups={},version=self.data['dataVersion'])) as run:
            first = self.cached()
            self.assertEqual(self.recorder.matches()[0]['evidenceKey'], first['evidenceKey'])
            self.group['review']['summary'] = 'not an input'
            self.save()
            self.assertEqual(first, self.cached())
            self.assertEqual(run.call_count, 1)
            self.group['compactShopFrames'] = ['both-bars']
            self.save()
            self.assertNotEqual(self.recorder.matches()[0]['evidenceKey'], first['evidenceKey'])
            self.recorder.active = True
            self.assertEqual(self.cached(), {})
            self.recorder.active = False
            self.assertNotEqual(first['evidenceKey'], self.cached()['evidenceKey'])
            self.assertEqual(run.call_count, 2)
            self.assertEqual(recordings.read_json(self.path, None), self.match)

    def test_skip_write_when_manifest_changes_during_pass(self):
        def race(*args):
            self.group['viewBreaks'] = [20.5]
            self.save()
            return dict(groups={},version=self.data['dataVersion'])
        with patch.object(unit_evidence,'analyze',side_effect=race):
            self.assertEqual(self.cached(), {})
        self.assertFalse((self.directory/'postgame-units.json').exists())

    def test_cache_version_includes_window_and_marker_selection(self):
        key = recordings.recognition_key(self.match)
        for fields in [dict(captureGaps=[dict(after=24, seconds=8)]),dict(stage='4-2'),dict(reviewFrames=['opening-alt','opening']),dict(viewBreaks=[22]),
                       dict(frameTimes={'opening':19}),dict(unreadableFrames=['opening'])]:
            other = deepcopy(self.match)
            other['groups'][0].update(fields)
            self.assertNotEqual(key, recordings.recognition_key(other))
        self.assertNotEqual(key, recordings.recognition_key(dict(self.match, recoveredEnd=True)))
        self.group['review']['factors'][0]['captureNumber'] = 2
        self.assertNotEqual(key, recordings.recognition_key(self.match))

    def test_reject_scout_alias_or_reclassified_view_at_every_entry_point(self):
        for change in [dict(captureGaps=[dict(after=20, seconds=8)]),dict(compactShopFrames=['both-bars']), dict(unreadableFrames=['opening']),
                       dict(compactShopFrames='opening'), dict(frameTimes={'opening':-1}),
                       dict(reviewFrames=['absent']), dict(reviewFrames=None), dict(viewBreaks=[20])]:
            group = dict(self.group, **change)
            held = board_cues.checked_group(group)
            self.assertTrue(held['review']['viewBlocked'])
            self.assertNotIn('gear', held['review'])
            self.assertFalse(held['review']['factors'])
            self.assertIsNone(recordings.combat_slot(group))
            with patch.object(unit_evidence.Image, 'open', side_effect=AssertionError('unsafe file read')):
                self.assertIsNone(unit_evidence.inspect_group(self.directory,group,{},[],set(),self.data,(1,2)))
        self.assertIn('gear', self.group['review'])
        for fields in [dict(view='정찰'),dict(visibleStage='3-3'),dict(number=2)]:
            group = deepcopy(self.group)
            group['review']['perspectives'][0].update(fields)
            self.assertIsNone(recordings.combat_slot(group))

    def test_wrong_gear_capture_does_not_replace_the_actual_fight(self):
        self.group['review']['gear']['capture'] = 2
        safe = board_cues.checked_group(self.group)
        self.assertNotIn('gear',safe['review'])
        self.assertEqual(recordings.combat_slot(safe),'opening')
        self.assertEqual(self.group['review']['gear']['capture'],2)

    def test_scout_hold_hides_stale_hud_and_advice_on_the_display_copy_only(self):
        self.match['status'] = 'complete'
        review = self.group['review']
        review.update(state=dict(stage='3-2', health='9', healthSource='combat', gold='55', level='7'),
                      economy=dict(best='레벨업', reason='연승 중입니다.', level={'when':'즉시'}),
                      verdict='승리', streak='4연승', endStreak='5연승')
        self.assertEqual(board_cues.for_display(self.match)['groups'][0]['review'], review)
        for provider, blocked in [('local', False), ('cloud', False), ('local', True)]:
            with self.subTest(provider=provider, blocked=blocked):
                match = deepcopy(self.match)
                group = match['groups'][0]
                group['streakEstimate'] = dict(verdict='승리', streak='5연승')
                saved = group['review']
                saved['analysisProvider'] = provider
                saved['perspectives'][-1]['basis'] = '종료 무렵 연속 기록 표시 · 5연승'
                if blocked:
                    saved.update(viewBlocked=True, factors=[])
                    del saved['gear']
                else:
                    saved['perspectives'][0]['view'] = '정찰'
                before = deepcopy(match)
                display = board_cues.for_display(match)
                held = display['groups'][0]
                self.assertNotIn('streakEstimate', held)
                report = held['review']
                self.assertTrue(report['viewBlocked'])
                self.assertNotIn('5연승', str(report))
                self.assertEqual(report['perspectives'][0]['view'], saved['perspectives'][0]['view'])
                self.assertEqual(report['state'], dict(stage='3-2', health='미확인', gold='미확인', level='미확인'))
                self.assertEqual(report['economy']['best'], '판단 보류')
                self.assertNotIn('연승', report['economy']['reason'])
                for key in ('save', 'reroll', 'level'):
                    self.assertEqual(report['economy'][key], dict.fromkeys(('benefit', 'risk', 'when'), '판단 보류'))
                self.assertEqual(board_cues.for_display(display), display)
                self.assertEqual(match, before)

    def test_shared_frame_alias_cases(self):
        slots = self.group['frames']
        for case in json.loads(Path(__file__).with_name('frame-aliases.json').read_bytes()):
            with self.subTest(case=case['case']):
                views = [dict(number=i+1, view=value, visibleStage=case.get('stages', ['']*3)[i])
                         for i, value in enumerate(case['views'])]
                g = dict(self.group, reviewFrames=slots, frameTimes=dict(zip(slots, case['time'])),
                         review=dict(self.group['review'], perspectives=views))
                expected = [k if ok else None for k, ok in zip(slots, case['use'])]
                self.assertEqual([recordings.combat_slot(g, n) for n in (1,2,3)], expected)
                self.assertEqual(recordings.conflicting_frames(g), {slots[n-1] for n in case['hold']})

    def test_conflicting_slot_is_held_before_decoding_and_raw_report_is_preserved(self):
        self.group['reviewFrames'] = self.group['frames']
        self.group['review']['perspectives'] += [dict(number=3,view='내 실제 교전')]
        self.group['review']['perspectives'][1]['view'] = '정찰'
        before = deepcopy(self.group)
        held = board_cues.checked_group(self.group)['review']
        self.assertIn('같은 순간',held['viewBlockedReason'])
        self.assertEqual(board_cues.checked_group(dict(self.group, review=held))['review'], held)
        self.assertNotIn('gear',held)
        self.assertFalse(held['factors'])
        with patch.object(unit_evidence, 'captured', side_effect=AssertionError('unsafe access')):
            self.assertIsNone(unit_evidence.inspect_group(self.directory,self.group,{},[],set(),self.data,(1,2)))
        self.assertEqual(self.group,before)
        self.assertEqual(recordings.combat_slot(self.group,3),'opening-alt')

    def test_banner_check_cannot_jump_over_a_scout_or_reuse_an_unreviewed_alias(self):
        self.group.update(frames=['opening','both-bars','opening-alt','opening-late'],
                          reviewFrames=['opening','both-bars'],
                          frameTimes={'opening':2, 'both-bars':3, 'opening-alt':3, 'opening-late':4})
        self.group['review']['perspectives'][1]['view'] = '정찰'
        with patch.object(unit_evidence, 'captured', side_effect=AssertionError('crossed scouting view')):
            unit_evidence.check_adjacent(self.directory,self.group,
                                         dict(_openingScene=True,gear=dict(capture=1)),{},lambda:False)
            unit_evidence.retry_opening(self.directory,self.group,{},[],set(),self.data,(1,2),{},0)
        self.assertEqual(recordings.combat_slot(self.group),'opening')
        self.assertIsNone(unit_evidence.enemy_vision.following(self.group,'opening'))
        self.assertFalse(recordings.reviewed_combat_span(self.group,'opening','opening-late'))
        incomplete = deepcopy(self.group)
        incomplete['review']['perspectives'].pop()
        self.assertFalse(recordings.reviewed_combat_span(incomplete,'opening','opening-late'))
        self.assertEqual(recordings.combat_slot(incomplete),'opening')
        self.group['frameTimes']['both-bars'] = 5
        self.assertEqual(unit_evidence.enemy_vision.following(self.group,'opening'),'opening-alt')
        self.assertTrue(recordings.reviewed_combat_span(self.group,'opening','opening-late'))

    def test_undated_scout_cannot_clear_a_later_frame_or_cached_equipment(self):
        g=self.group
        g['reviewFrames']=['opening','both-bars','opening-alt']
        del g['frameTimes']['both-bars']
        for view, allowed in [('정찰',False),('내 실제 교전',True),('미확인',False),(None,False)]:
            with self.subTest(view=view):
                g['review']['perspectives']=[dict(number=1,view='내 실제 교전'),dict(number=3,view='내 실제 교전')]
                if view:
                    g['review']['perspectives'].append(dict(number=2,view=view))
                self.assertEqual(recordings.combat_slot(g,1),'opening')
                self.assertEqual(recordings.reviewed_combat_span(g,'opening','opening-alt'),allowed)
                self.assertEqual(recordings.blocked_followup(g,'opening'),not allowed)
                self.assertEqual(unit_evidence.enemy_vision.following(g,'opening') is not None,allowed)
        g['review']['perspectives']=[]
        self.assertFalse(recordings.reviewed_combat_span(g,'opening','opening-alt'))
        g['frameTimes']['both-bars']=21
        self.assertTrue(recordings.reviewed_combat_span(g,'opening','opening-alt'))

    def test_only_affected_followups_invalidate_pre_guard_cache(self):
        prev = {'groups':{'1':dict(stage='3-2',gear=dict(capture=1))}}
        path = self.directory/'postgame-units.json'
        recordings.write_json(path,prev)
        for view, changed in [('정찰', True), ('내 실제 교전', False)]:
            self.group['review']['perspectives'][1]['view'] = view
            with patch.object(recordings, 'blocked_followup', return_value=False):
                old = recordings.recognition_key(self.match)
            self.assertEqual(old != recordings.recognition_key(self.match),changed)
            self.assertEqual(unit_evidence.compatible_cache(prev,self.match,path),not changed)
            self.assertEqual(recordings.combat_slot(self.group),'opening')

    def test_legacy_cache_requires_a_matching_stage_and_safe_slot(self):
        prev = {'groups':{'1':dict(stage='3-2',gear=dict(capture=2))}}
        path = self.directory/'postgame-units.json'
        recordings.write_json(path, prev)
        self.assertTrue(unit_evidence.compatible_cache(prev,self.match,path))
        self.group['stage'] = '3-3'
        self.assertFalse(unit_evidence.compatible_cache(prev,self.match,path))
        self.group.update(stage='3-2',compactShopFrames=['opening-alt'])
        self.assertFalse(unit_evidence.compatible_cache(prev,self.match,path))
