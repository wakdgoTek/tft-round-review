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

    def test_legacy_cache_requires_a_matching_stage_and_safe_slot(self):
        prev = {'groups':{'1':dict(stage='3-2',gear=dict(capture=2))}}
        path = self.directory/'postgame-units.json'
        recordings.write_json(path, prev)
        self.assertTrue(unit_evidence.compatible_cache(prev,self.match,path))
        self.group['stage'] = '3-3'
        self.assertFalse(unit_evidence.compatible_cache(prev,self.match,path))
        self.group.update(stage='3-2',compactShopFrames=['opening-alt'])
        self.assertFalse(unit_evidence.compatible_cache(prev,self.match,path))
