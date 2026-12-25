import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import body_vision
import catalog
import enemy_vision
import opening_tracks as tracks
import track_ai as ai
import train_track_ai as training


class TrackTests(unittest.TestCase):
    def group(self):
        times = {'planning':1., 'before-bars':2., 'both-bars':3.5, 'opening-alt':3.5,
                 'opening-late':6.5}
        return dict(index=1, stage='3-2', frames=list(times), frameTimes=times,
                    reviewFrames=['both-bars','opening-late'],review={})

    def test_timestamp_aliases_and_view_boundaries(self):
        group = self.group()
        self.assertEqual(tracks.neighbors(group,'both-bars'), ['before-bars','opening-late'])
        for blocked in [dict(viewBreaks=[5]), dict(captureGaps=[dict(after=2)]),
                        dict(unreadableFrames=['opening-late']), dict(compactShopFrames=['opening-alt'])]:
            self.assertFalse(tracks.neighbors(dict(group,**blocked),'both-bars'))
        group['review']['perspectives'] = [dict(number=1,view='내 실제 교전'), dict(number=2,view='정찰')]
        self.assertEqual(tracks.neighbors(group,'both-bars'), ['before-bars'])

    def test_displaced_strip_needs_one_unique_match(self):
        rng = np.random.default_rng(1)
        frame = Image.fromarray(rng.integers(0,256,(804,1000),dtype=np.uint8))
        icon = tracks.band(frame, 530, 200)
        scene = tracks.Scene(frame.size, [[],[(500,200)]], None, {(500,200):icon}, [])
        self.assertEqual(tracks.associate(scene,frame,[[],[(530,200)]]), {(500,200):(530,200)})
        with patch.object(tracks,'band',return_value=icon):
            self.assertFalse(tracks.associate(scene,frame,[[],[(530,200),(460,200)]]))
        self.assertFalse(tracks.associate(scene,frame,[[],[(500,200)]]))
        scene.icons = {}
        self.assertFalse(tracks.associate(scene,frame,[[],[(530,200)]]))

    def test_no_io_when_paused_or_no_target(self):
        scene = tracks.Scene((10,10),None,None,{},['opening'])
        with patch.object(tracks.Image,'open') as op:
            for targets, stop in [({},False), ({(5,5)},True)]:
                self.assertFalse(tracks.follow(scene,None,{},None,None,targets,lambda:stop))
            op.assert_not_called()
        with patch.object(ai,'load') as loader:
            ai.complete(None, {}, {}, {}, {}, {}, lambda:True, None, None)
            loader.assert_not_called()

    def test_mask_removes_upper_strip(self):
        x = np.random.default_rng(2).integers(-40,40,(35,enemy_vision.DIM),dtype=np.int8)
        y = x.copy()
        y[:, :4*11*9] = -75
        np.testing.assert_array_equal(ai.wearer(x),ai.wearer(y))

    def test_weights_trained_and_bounded(self):
        data = catalog.read_snapshot(catalog.BUNDLED)
        names,_,shape,wearer = ai.load(data['set'],data['dataVersion'])
        self.assertTrue(set(names) <= {u['id'] for u in data['units']})
        self.assertLess(shape.nbytes+wearer.nbytes, 4*1024**2)
        self.assertIsNone(ai.decode(json.loads(ai.MODEL.read_bytes()),-1,data['dataVersion']))
        with tempfile.TemporaryDirectory() as tmp, patch.object(ai,'MODEL',Path(tmp)/'invalid'):
            ai.MODEL.write_bytes(b'bad')
            self.assertIsNone(ai.load(19,'bad'))
        x = np.random.default_rng(2).integers(-30,30,(4,35,enemy_vision.DIM),dtype=np.int8)
        labels = [names[0],names[0],names[1],names[1]]
        flags = np.array([True,False]*2)
        doc = training.fit(x,labels,flags,data)
        model = ai.decode(doc,data['set'],data['dataVersion'])
        self.assertEqual(ai.scores(x[0],model,True).shape,(3,2))
        x[0] = x[2]
        with self.assertRaises(ValueError):
            training.fit(x,labels,flags,data)

    def test_temporal_confirmation_and_veto(self):
        p = body_vision.Body(1,.4,.25,None,150)
        def scores(a,b):
            return np.array([[a,b]]*3)
        with patch.object(ai,'scores',return_value=scores(.34,.28)):
            self.assertIsNone(ai.decide(p, [], (['A','B'],), True, set()))
            with patch.object(tracks,'resemblance',return_value=.7):
                self.assertEqual(ai.decide(p,[('opening',p)],(['A','B'],),True,set())[2], ['opening'])
            with patch.object(tracks,'resemblance',return_value=1.):
                self.assertIsNone(ai.decide(p,[('opening',p)],(['A','B'],),True,set()))
        with (patch.object(ai,'scores',side_effect=[scores(.7,.1),scores(.15,.6)]),
              patch.object(tracks,'resemblance',return_value=.65)):
            self.assertIsNone(ai.decide(p,[('opening',p)],(['A','B'],),True,set()))

    def test_obscured_marker_needs_stationary_consistent_peer(self):
        p = body_vision.Body(1,.5,.25,None)
        other = body_vision.Body(1,.5,.25,None,150)
        model = (['A','B'],)
        with patch.object(ai,'scores',return_value=np.array([[.63,.21]]*3)):
            self.assertEqual(ai.decide(p,[('opening',other)],model,False,set())[0],'A')
            other.x = .52
            self.assertIsNone(ai.decide(p,[('opening',other)],model,False,set()))
        other.x = .5
        with patch.object(ai,'scores',side_effect=[np.array([[.63,.21]]*3),np.array([[.21,.63]]*3)]):
            self.assertIsNone(ai.decide(p,[('opening',other),('planning',other)],model,False,set()))

    def test_original_location_slot_order_and_ambiguity(self):
        p = body_vision.Body(1,.5,.25,None,150)
        h = dict(team=1, x=.5,y=.25,items=[dict(id='vest')])
        row = dict(gear=dict(holders=[h],points=[]),teams=[[],[]],_opponents=[p])
        scene = tracks.Scene((1000,800),[[],[(500,200)]],None,{},[])
        t = ai.candidates(row,scene)
        with patch.object(ai,'decide',return_value=('A',.55,['opening'])):
            ai.apply(row,{**t,(525,200):t[500,200]}, {},{},None,lambda:False)
            self.assertNotIn('unitId',h)
            row['confirmed']=[1]
            ai.apply(row,t,{}, {},None,lambda:False)
            self.assertNotIn('unitId',h)
            row['confirmed']=[]
            ai.apply(row,t,{}, {},None,lambda:False)
            self.assertEqual(h['unitId'],'A')
            self.assertEqual(h['items'],[dict(id='vest')])
            self.assertEqual(row['bodyMatches'][0]['x'],.5)
            self.assertFalse(ai.candidates(row,scene))
            self.assertEqual(row['teams'],[[],[]])
