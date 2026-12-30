import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

import body_vision as body
import enemy_vision as ev


class OpponentTest(unittest.TestCase):
    def test_banner_and_body(self):
        im = Image.new('RGB', (1440, 804))
        draw = ImageDraw.Draw(im)
        draw.rectangle((700, 91, 738, 130), fill='white')
        self.assertFalse(ev.banner(im))
        draw.line((636, 150, 805, 150), fill='cyan', width=3)
        self.assertTrue(ev.banner(im))
        self.assertIsNone(ev.describe(np.zeros((68, 68, 3), np.uint8)))
        with patch.object(ev, '_descriptor', return_value=(True, 173)):
            bars = ([], [(716, 109), (903, 110), (820, 152), (823, 182)])
            self.assertEqual([p.detail for p in ev.scan(im, bars, True)], [173, 173])
            self.assertEqual([round(p.x*1440) for p in ev.scan(im, bars, True)], [903, 823])
            self.assertEqual([round(p.x*1440) for p in ev.scan(im, bars, later=True)], [716, 903])

    def test_timeline(self):
        times = {'both-bars':10, 'opening':13, 'before-bars':11.5, 'opening-late':16}
        g = dict(frameTimes=times, frames=list(times))
        self.assertEqual(ev.following(g, 'both-bars'), 'before-bars')
        self.assertIsNone(ev.following(g, 'before-combat'))
        self.assertIsNone(ev.following(g, 'opening-late'))
        self.assertIsNone(ev.following(dict(g, viewBreaks=[10.5]), 'both-bars'))
        self.assertEqual(ev.following(dict(g, viewBreaks=[9,13]), 'both-bars'), 'before-bars')
        for blocked in ['both-bars', 'before-bars', 'missing']:
            self.assertIsNone(ev.following(dict(g, compactShopFrames=[blocked]), 'both-bars'))

    def test_both_sides_must_be_stable(self):
        bars = [[(400, 350), (500, 345)], [(430, 122), (557, 110)]]
        self.assertTrue(ev.stable(bars, bars, 1))
        self.assertFalse(ev.stable(bars, [bars[0], [(430, 122), (437, 122)]], 1))
        self.assertFalse(ev.stable(bars, [[], bars[1]], 1))

    def test_reject_unreadable_alias_and_interrupted_secondary_scene(self):
        group=dict(frames=['opening','opening-alt','both-bars'],
                   frameTimes={'opening':1,'opening-alt':2.5,'both-bars':2.5})
        self.assertIsNotNone(ev.following(group,'opening'))
        for bad in (dict(unreadableFrames=['both-bars']),dict(captureUnavailable=True),
                    dict(captureGaps=[dict(after=1.5)])):
            self.assertIsNone(ev.following(dict(group,**bad),'opening'))

    def test_same_background_cannot_join_different_stages(self):
        import opening_tracks
        bars=[[(400,350),(500,345)],[(430,122),(557,110)]]
        group=dict(stage='3-1',frames=['opening','opening-alt'],frameTimes={'opening':1,'opening-alt':2.6})
        strip=np.random.default_rng(31).integers(0,256,(40,150),dtype=np.uint8)
        with TemporaryDirectory() as tmp, patch('round_hud.stage_number',return_value='3-2'), \
                patch.object(ev.board_cues,'markers',side_effect=AssertionError('wrong round')):
            path=Path(tmp)/'frame.png'
            Image.new('RGB',(1440,804)).save(path)
            row=dict(_openingScene=('opening',(1440,804),bars),_strip=strip)
            ev.supplement(tmp, group, row, lambda *_:path, lambda _:strip)
            self.assertNotIn('_uncovered',row)
            scene=opening_tracks.Scene((1440,804),bars,strip,{},['opening-alt'])
            self.assertEqual(opening_tracks.follow(scene,tmp,group,lambda *_:path,
                             lambda _:strip,{(430,122)},lambda:False),{})

    def test_preview_prefers_unobstructed_unknown_within_existing_frame(self):
        import cloud_archive
        from unit_evidence import mark_banner
        covered=dict(team=1,x=.56,y=.12)
        clear=dict(team=1,x=.38,y=.12)
        own=dict(team=0,x=.56,y=.12,bannerOverlap=True)
        later=dict(team=1,x=.54,y=.12,frame='opening-alt')
        gear=dict(points=[covered,clear,own,later],aspect=2,holders=[])
        def pick():
            return cloud_archive._crop_target(gear,{},1)[1]
        self.assertEqual(pick(),0)
        mark_banner(gear['points'],True,2)
        self.assertEqual([p.get('bannerOverlap',False) for p in gear['points']],[True,False,False,False])
        self.assertEqual(pick(),1)
        gear['holders']=[dict(clear,unitId='known',items=[dict(id='x')]*3)]
        self.assertEqual(pick(),0)
        mark_banner(gear['points'],False,2)
        self.assertNotIn('bannerOverlap',covered)
        mark_banner(gear['points'],True,3.5)
        self.assertNotIn('bannerOverlap',covered)

    def test_supplement_rejects_changed_scene(self):
        bars = [[(400, 350), (500, 345)], [(430, 122), (557, 110)]]
        group = dict(frames=['opening', 'opening-alt'], frameTimes={'opening':1, 'opening-alt':2.6})
        a = np.random.default_rng(11).integers(0, 256, (40, 150), dtype=np.uint8)
        with TemporaryDirectory() as tmp, patch.object(ev.board_cues, 'markers', return_value=bars):
            path = Path(tmp)/'frame.png'
            Image.new('RGB', (1440, 804)).save(path)
            for strip, accepted in [(255-a, False), (a, True)]:
                row = dict(_openingScene=('opening', (1440, 804), bars), _strip=a)
                ev.supplement(tmp, group, row, lambda *_: path, lambda _: strip)
                self.assertEqual('_uncovered' in row, accepted)
                self.assertNotIn('_openingScene', row)

    def setUp(self):
        self.bank = [(str(i), v, None) for i, v in enumerate(np.eye(10, ev.DIM, dtype=np.float32))]
        self.gallery = body.unit_vectors([v for _, v, _ in self.bank])
        self.rack = dict(team=1, x=.5, y=.12)
        self.row = dict(gear=dict(holders=[self.rack], aspect=2), teams=[[], []], bars=[3, 3])

    def pose(self, x=.5, score=.8):
        features = np.zeros((35, ev.DIM), np.float32)
        features[:, 0] = score
        features[:, -1] = np.sqrt(1-score*score)
        return body.Body(1, x, .12, features)

    def resolve(self, *poses, slot=None):
        ev.resolve(self.row, poses, slot, self.bank, self.gallery, 10)

    def test_only_original_can_link_items(self):
        self.resolve(self.pose(), slot='opening-late')
        self.assertEqual(self.row['teams'][1], [dict(id='0', source=ev.AFTER)])
        self.assertNotIn('unitId', self.rack)
        self.assertTrue(self.row['bodyMatches'][0]['behindBanner'])
        self.assertEqual(self.row['bodyMatches'][0]['frame'], 'opening-late')
        self.resolve(self.pose())
        self.assertNotIn('unitId', self.rack)

    def test_preserve_direct_evidence(self):
        self.resolve(self.pose())
        self.assertEqual(self.rack['unitId'], '0')
        self.rack.update(unitId='1', unitSource='results')
        self.resolve(self.pose())
        self.assertEqual(self.rack['unitId'], '1')

    def test_no_ambiguous_weak_or_duplicate_assignment(self):
        self.resolve(self.pose(), self.pose(.55))
        self.resolve(self.pose(.63, .6), slot='opening-alt')
        self.resolve(self.pose(score=1))
        self.bank[0] = ('0', self.gallery[0], {})
        self.resolve(self.pose(score=.61))
        self.bank[0] = ('0', self.gallery[0], self.row)
        self.resolve(self.pose())
        self.bank[0] = ('0', self.gallery[0], None)
        tied = self.pose(score=.7)
        tied.features[:, 1] = .69
        self.resolve(tied)
        self.assertEqual(self.row['teams'][1], [])

    def test_exact_copy_cannot_promote_a_conflicting_runner_up(self):
        pose = self.pose(score=1)
        pose.features[1, 0] = 0
        pose.features[1, 1] = .8
        pose.features[1, -1] = .6
        self.resolve(pose)
        self.assertEqual(self.row['teams'][1], [])

    def test_confirmed_team_is_closed(self):
        self.row['confirmed'] = [1]
        self.resolve(self.pose())
        self.assertNotIn('unitId', self.rack)
        self.assertEqual(self.row['teams'][1], [])
