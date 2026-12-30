import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import app
import catalog
import pose_classifier
import recognition_stats
from recordings import MatchCapture, Recorder


class FirstRunTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def recorder(self):
        def review(payload, key):
            self.assertTrue(payload['local'] and payload['builtin'])
            self.assertFalse(key or payload['cloud'])
            return app.analyze_review(payload, key, recorded=True, local=True, builtin=True)
        return Recorder(self.folder, lambda: '19.2', review)

    def test_decoded_frames_are_internal_only(self):
        payload = dict(captures=[{'_frame': Image.new('RGB', (640, 360)), 'phase': '미지정'}])
        with patch('app.request_review') as paid, patch('local_ai.decode') as decode:
            for kwargs in [dict(recorded=True), dict(local=True), dict(cloud=True)]:
                with self.assertRaises(ValueError):
                    app.analyze_review(payload, '', **kwargs)
            report = app.analyze_review(payload, '', recorded=True, local=True, builtin=True)
            self.assertNotIn('_frame', json.dumps(report))
            decode.assert_not_called()
            paid.assert_not_called()

    def test_fresh_works_without_keys_models_or_consent(self):
        rec = self.recorder()
        self.assertEqual((rec.enabled, rec.provider, rec.auto_analyze, rec.share_since), (True, 'builtin', True, 0))
        m = MatchCapture(rec.root, '19.2')
        for t in [100, 103]:
            m.frame('3-1', t, Image.new('RGB', (640, 360)))
        m.finish(True, auto_analyze=True)
        points = ([(350, 110), (410, 180)], [(260, 50), (300, 55)])
        with patch('board_cues.markers', return_value=points), patch('app.request_review') as paid, \
                patch('cloud_coach.complete') as cloud, patch('local_ai.generate') as local, \
                patch('recognition_stats.send') as stats:
            rec._review_saved(m.id, 1, '')
            match = rec.match(m.id)
            self.assertFalse(match['autoPending'])
            result = match['groups'][0]['review']
            self.assertTrue(result['builtin'] and result['factors'] and result['adjustments'])
            recognition_stats.schedule(rec, m.id, {'1': self.group('3-1')})
            for mock in (paid, cloud, local, stats):
                mock.assert_not_called()

    def test_explicit_off_survives_upgrade_and_bad_settings_fail_closed(self):
        rec = self.recorder()
        rec.settings.write_text('{"enabled":false,"autoAnalyze":true,"provider":"cloud"}')
        rec = self.recorder()
        self.assertEqual((rec.enabled, rec.provider, rec.auto_analyze), (False, 'cloud', True))
        rec.settings.write_text('{"enabled":true,"autoAnalyze":true,"provider":"unknown"}')
        self.assertEqual(self.recorder().provider, 'builtin')
        rec.settings.write_text('not json')
        self.assertFalse(self.recorder().enabled)
        rec.settings.write_text('[]')
        self.assertFalse(self.recorder().enabled)

    def group(self, stage='4-2'):
        own = [dict(team=0, x=x, y=.42) for x in (.32, .4, .48, .56, .64)]
        enemy = [dict(team=1, x=x, y=.24) for x in (.34, .42, .50, .58)]
        casts = [dict(id=uid, source='교전 스킬 추정') for uid in ('private', 'skill-only')]
        return dict(index=1, stage=stage, bars=[5, 4], teams=[[], casts],
                    gear=dict(capture=1, aspect=2, points=own+enemy, holders=[
                        dict(own[0], items=[dict(id='a')]),
                        dict(enemy[0], items=[dict(id='b')], unitId='name'),
                        dict(enemy[1], items=[dict(id='c')])]), image='private')

    def test_stats_aggregate_post_consent_only_and_once(self):
        rec = self.recorder()
        m = MatchCapture(rec.root, '19.2')
        m.frame('4-2', 100, Image.new('RGB', (640, 360)))
        m.finish(True)
        match = rec.match(m.id)
        slots = ['opening', 'opening-alt']
        views = [dict(number=n, view='내 실제 교전', visibleStage='4-2') for n in (1, 2)]
        match['groups'] = [dict(index=1, stage='4-2', frames=slots, reviewFrames=slots,
                                frameTimes=dict(zip(slots, [3, 5])),
                                review=dict(state=dict(stage='4-2'), perspectives=views,
                                            factors=[dict(captureNumber=1)]))]
        rec.configure(True, True, '', share_stats=True)
        self.assertTrue(self.recorder().status()['shareStats'])
        with patch.object(rec, 'match', return_value=match), \
                patch('recognition_stats.send', return_value=True) as send, \
                patch('recognition_stats.threading.Thread') as thread:
            thread.side_effect = lambda target, daemon: type('Sync', (), {'start': staticmethod(target)})()
            def share():
                recognition_stats.schedule(rec, m.id, {'1': self.group()})
            share()
            send.assert_not_called()
            rec.share_since = time.time()-60
            rec.active = True
            share()
            send.assert_not_called()
            rec.active = False
            match['autoPending'] = True
            share()
            match['autoPending'] = False
            match['groups'][0]['review']['viewBlocked'] = True
            share()
            send.assert_not_called()
            match['groups'][0]['review']['viewBlocked'] = False
            share()
            share()
            send.assert_called_once_with([[0]*5,[1,4,1,2,1],[0]*5])
            self.assertNotIn('private', json.dumps(send.call_args.args))
            recognition_stats.schedule(rec, m.id)
            recognition_stats.schedule(rec, m.id)
            self.assertEqual(send.call_count, 2)
            send.assert_called_with(['edited'])
            rec.configure(True, True, '', share_stats=False)
            self.assertFalse(self.recorder().status()['shareStats'])
            self.assertNotIn('private', json.dumps(send.call_args.args))

    def test_offline_items_use_exact_paths(self):
        icons = app.bundled_icons()
        self.assertGreater(len(icons), 100)
        for path in icons.values():
            self.assertTrue(app.item_icon(path).startswith(b'\x89PNG'))
        self.assertIsNone(app.item_icon('/item-art/../../VERSION'))

    def test_bundle_is_locked_to_catalog(self):
        data = catalog.load()
        models = pose_classifier.load(data['set'], data['dataVersion'])
        if data['dataVersion'] == json.loads(pose_classifier.MODEL.read_bytes())['version']:
            self.assertEqual(set(models), {'ally','enemy'})
        self.assertEqual(pose_classifier.load('other', 'next'), {})
        self.assertLess(pose_classifier.MODEL.stat().st_size, 145_000)
