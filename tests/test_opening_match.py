import unittest

import numpy as np

import local_parts as parts
from unit_evidence import verified_opening


class OpeningMatchTest(unittest.TestCase):
    def test_only_uninterrupted_combat(self):
        frames = ['opening', 'opening-alt', 'opening-late']
        views = [dict(number=n, view='내 실제 교전') for n in (1, 2, 3)]
        group = dict(frames=frames, reviewFrames=frames, review=dict(perspectives=views),
                     frameTimes=dict(zip(frames, [12, 12.2, 13])))
        self.assertTrue(verified_opening(group, 'opening'))
        for extra in (dict(viewBreaks=[12.4]), dict(compactShopFrames=['opening-alt']),
                      dict(captureGaps=[12]), dict(unreadableFrames=['opening-alt'])):
            self.assertFalse(verified_opening({**group, **extra}, 'opening'))
        views[1]['view'] = '정찰'
        self.assertFalse(verified_opening(group, 'opening'))
        views[0]['view'], views[1]['view'] = '내 준비 화면', '내 실제 교전'
        self.assertTrue(verified_opening(group, 'opening-alt'))

    def test_texture_competition_and_roster_guard(self):
        def pick(rival=.2, seen=False, confirmed=False):
            return parts.texture_choice({'a':(.8,.4),'b':(rival,.2)}, {'c'},
                                        {'a'} if seen else set(), confirmed, 1, set())
        self.assertEqual(pick(), 'a')
        self.assertIsNone(pick(.76))
        self.assertIsNone(pick(seen=True))
        self.assertIsNone(pick(confirmed=True))

    def test_shifted_pattern_and_pause(self):
        img = np.random.default_rng(934).integers(0,256,(80,76,3),dtype=np.uint8)
        refs = [np.roll(img, 3, axis=1), np.flip(img,axis=1)]
        scores = parts.texture_scores([img], refs, lambda:False)
        self.assertGreater(scores[0,0], .85)
        self.assertLess(scores[0,1], .5)
        self.assertIsNone(parts.texture_scores([img], refs, lambda:True))

    def test_feature_vote_requires_independent_spread_and_different_stage(self):
        coords = np.array([[16,40],[26,30],[31,45],[49,35]],np.float32)
        descriptors = np.eye(4,dtype=np.float32)
        owners = np.zeros(4,dtype=int)
        bank = (['unit'],coords,owners,descriptors)
        query = (coords+2,descriptors)
        self.assertEqual(parts.distinctive_vote(query,bank,np.array([True]))[0], 0)
        self.assertIsNone(parts.distinctive_vote(query,bank,np.array([False])))
        coords[:] = [37,39]
        self.assertIsNone(parts.distinctive_vote((coords,descriptors),bank,np.array([True])))
