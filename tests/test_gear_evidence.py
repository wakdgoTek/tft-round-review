import base64
import json
import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np
from PIL import Image

import gear_evidence as gear


class GearTest(unittest.TestCase):
    def test_only_opening_racks_can_gain_a_third_icon_from_the_opening(self):
        _,version,*_ = gear._index()
        icons = [dict(id=k,similarity=.94) for k in 'abc']
        opening = dict(team=1,x=.42,y=.16,items=icons[:2])
        later = dict(team=1,x=.56,y=.16,items=icons[:2],frame='opening-late')
        info = dict(version=version,holders=[later,opening])
        with patch.object(gear,'_extra_markers',return_value=[]), \
                patch.object(gear,'_icons',return_value=icons) as detect, \
                patch.object(gear,'complete_rack') as complete:
            gear.recover_opponents(Image.new('RGB',(1428,804)),info,[])
        detect.assert_called_once()
        complete.assert_not_called()
        self.assertEqual(later['items'],icons[:2])
        self.assertEqual(opening['items'],icons)

    def test_cached_strips_need_same_frame_bar_and_matching_icons(self):
        _,version,*_=gear._index()
        image=Image.new('RGB',(1428,804))
        icons=[dict(id=i,similarity=.94) for i in 'abc']
        h=dict(team=1,x=.5,y=round(125/804,4),items=icons)
        def check(holders,expected,detected=icons,edges=((364,90),)):
            info=dict(version=version,holders=holders,points=[])
            before=list(holders)
            markers=[]
            with patch.object(gear,'_extra_markers',return_value=edges), \
                    patch.object(gear,'_icons',return_value=detected):
                for _ in range(2):
                    gear.recover_opponents(image,info,markers)
            self.assertEqual(markers,expected)
            self.assertEqual(info['holders'],before)
            self.assertFalse(info['points'])  # legacy positions restored after the main pass
        check([h],[(714,125)])
        check([h],[],edges=[])
        check([h],[],detected=[dict(id='x',similarity=.99)])
        check([h],[],detected=icons[:1])
        check([h,h],[])
        check([dict(h,frame='last')],[])
        check([dict(h,team=0)],[])
        check([dict(h,x=.51)],[])

    def test_close_arena_edge_requires_a_distinct_bordered_bar_and_two_icons(self):
        _,version,*_=gear._index()
        pixels=np.zeros((804,1428,3),np.uint8)
        icons=[dict(id=i,similarity=.92) for i in 'abc']
        def check(offset,count,expected):
            info=dict(version=version,holders=[],points=[dict(team=1,x=.487,y=(125-offset)/804)])
            markers=[(696,125-offset)]
            with patch.object(gear,'_extra_markers',return_value=[(364,90)]), \
                    patch.object(gear,'_icons',return_value=icons[:count]), \
                    patch.object(gear,'complete_rack',return_value=[]):
                gear.recover_opponents(Image.fromarray(pixels),info,markers)
            self.assertEqual(len(markers),expected)
            self.assertEqual(len(info['points']),expected)
        check(8,3,1)
        pixels[124:127,691:737]=(150,20,25)
        check(8,3,2)
        check(8,1,1)
        check(1,3,1)
        pixels[117:134,691:737]=(150,20,25)
        check(8,3,1)

    def test_rack_count_cannot_invent_opening_coordinates(self):
        from lineup_review import markers
        holder=dict(team=1,x=.5,y=.1,unitId='A',items=[dict(id='a',similarity=.99)])
        row=dict(bars=[0,1],gear=dict(aspect=2,points=[],holders=[holder]))
        self.assertEqual(markers(row,1),[])
        self.assertEqual(row['gear']['points'],[])

    def test_one_ambiguous_strip_cannot_identify_two_units(self):
        from lineup_review import markers
        points=[dict(team=1,x=x,y=.1) for x in (.5,.504,.61)]
        holder=dict(team=1,x=.502,y=.1,unitId='A',items=[dict(id='a',similarity=.98)])
        row=dict(bars=[0,3],gear=dict(aspect=2,points=points,holders=[holder]),
                 bodyMatches=[dict(team=1,x=.502,y=.1,id='A'),dict(points[2],id='B')])
        units=markers(row,1)
        self.assertEqual([s.name for s in units if s.name],['B'])
        self.assertFalse(any(s.holder for s in units))

    def test_recovered_opponent_bar_and_rack_share_one_opening_point(self):
        _,version,*_=gear._index()
        image=Image.new('RGB',(1428,804))
        original=dict(team=0,x=.5,y=.4)
        info=dict(version=version,holders=[],points=[original])
        bars=[]
        items=[dict(id='a',similarity=.94)]*3
        with patch.object(gear,'_extra_markers',return_value=[(364,90)]), \
                patch.object(gear,'_icons',return_value=items):
            for _ in range(2):
                gear.recover_opponents(image,info,bars)
            self.assertEqual(len(info['holders']),1)
            self.assertEqual(bars,[(714,125)])
            self.assertEqual(info['points'],[original,dict(team=1,x=.5,y=round(125/804,4))])
            self.assertEqual(info['points'][1]['y'],info['holders'][0]['y'])
            # A duplicate edge on an existing bar must not add a second point.
            other=dict(version=version,holders=[],points=[original])
            gear.recover_opponents(image,other,[(715,126)])
            self.assertEqual(other['points'],[original])
            # Legacy boards restore all their points together in unit_evidence.
            legacy=dict(version=version,holders=[],points=[])
            gear.recover_opponents(image,legacy,[])
            self.assertFalse(legacy['points'])

    def test_conservative_matching(self):
        _, _, keys, matrix, _ = gear._index()
        img = np.zeros((100, 200, 3), dtype=np.uint8)
        self.assertEqual(gear._icons(img, 100, 50, keys, matrix), [])
        features = json.loads(Path(gear.__file__).with_name('item-signatures.json').read_bytes())['features']
        names = ['DA_TitansResolve', 'DA_HandOfJustice']
        for k, name in enumerate(names):
            icon = np.frombuffer(base64.b64decode(features[name]), dtype=np.uint8).reshape(8, 8, 3)
            left = 70 + 19*k
            img[58:74, left:left+16] = icon.repeat(2, axis=0).repeat(2, axis=1)
        found = gear._icons(img, 100, 50, keys, matrix)
        self.assertEqual([m['id'] for m in found], names)
        self.assertEqual(gear._icons(img, 100, 90, keys, matrix), [])

        catalog = gear._index()[-1]
        def recover(known):
            return gear.complete_rack(img, 100, 50, known, keys, matrix, catalog)
        added = recover(found[:1])
        self.assertEqual([m['id'] for m in added], names[1:])
        self.assertTrue(added[0]['recovered'])
        self.assertEqual(recover(found), [])
        self.assertEqual(recover([dict(found[0], similarity=.61)]), [])
        self.assertEqual(recover([dict(found[0], id='not-in-set')]), [])
        img[58:74, 89:105] = 0
        self.assertEqual(recover(found[:1]), [])

    def test_withhold_mismatched_version(self):
        image = Image.new('RGB', (1200, 804))
        season, version, keys, _, items = gear._index()
        self.assertIsNone(gear.inspect(image, {'set': season, 'dataVersion': 'unknown'}, 2))
        self.assertIsNone(gear.inspect(image, {'set': season+1, 'dataVersion': version}, 2))
        self.assertTrue(set(keys).issubset(items))

    @staticmethod
    def three_icons(ids, weak=None):
        features = json.loads(Path(gear.__file__).with_name('item-signatures.json').read_bytes())['features']
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        for j, uid in enumerate(ids):
            icon = np.frombuffer(base64.b64decode(features[uid]), np.uint8).reshape(8, 8, 3)
            x = 69 + 20*j
            image[58:74, x:x+16] = icon.repeat(2, axis=0).repeat(2, axis=1)
            if j == weak:
                image[58:60, x:x+16] = 170
        return image

    def test_weak_icon_provenance_stays_on_the_recovered_slot(self):
        _, _, keys, matrix, _ = gear._index()
        for weak in (0, 1, 2):
            with self.subTest(weak=weak):
                ids = ['DA_GuinsoosRageblade', 'DA_HandOfJustice']
                ids.insert(weak, 'DA_Bard19_UniqueItem')
                clear = gear._icons(self.three_icons(ids), 100, 50, keys, matrix, bridge=True)
                self.assertEqual([m['id'] for m in clear], ids)
                self.assertFalse(any('recovered' in m for m in clear))
                faint = self.three_icons(ids, weak)
                resolved = gear._icons(faint, 100, 50, keys, matrix, bridge=True)
                self.assertEqual([m['id'] for m in resolved], ids)
                self.assertEqual([i for i,m in enumerate(resolved) if m.get('recovered')], [weak])
                self.assertEqual([m for m in resolved if not m.get('recovered')],
                                 [m for i,m in enumerate(clear) if i != weak])
                if weak == 0:
                    self.assertEqual(gear._icons(faint, 100, 50, keys, matrix), resolved)

    def test_coach_signals_use_direct_icons_even_when_the_rack_was_completed(self):
        import app
        season, version, *_ = gear._index()
        data = dict(set=season, dataVersion=version, patchAtSync='19.2')
        markers = [[(714,250), (714,400)], [(714,120)]]
        scene = ([{'basis':'fixture'}], (1, *markers), None, None)
        for faint in (False, True):
            with self.subTest(faint=faint):
                pixels = np.zeros((804,1428,3), np.uint8)
                for y in (120, 250, 400):
                    left = 'DA_Component_BFSword' if y == 400 else 'DA_ArchangelsStaff'
                    strip = self.three_icons([left, 'DA_JeweledGauntlet', 'DA_HandOfJustice'])
                    if faint:
                        strip[58:60,69:85] = 170 if y == 400 else 240
                    pixels[y-50:y+50,614:814] = strip[:,:,::-1]
                # Exercise the local reader and pending numeric row only, never the network.
                with patch.object(gear.board_cues,'inspect',return_value=scene), \
                        patch.object(gear.board_cues,'markers',return_value=markers), \
                        patch.object(app,'catalog_for',return_value=data):
                    report = app.board_review(dict(captures=[dict(phase='opening')],details=dict(stage='3-2')),
                                              [dict(type='recorded_frame',frame=Image.fromarray(pixels))],
                                              False, cloud=True)
                holders = report['gear']['holders']
                self.assertEqual([len(h['items']) for h in holders], [3,3,3])
                for h in holders:
                    self.assertEqual([bool(item.get('recovered')) for item in h['items']], [faint,False,False])
                # No false mismatch, loose component or second enemy magic icon.
                expected = [2,2,0,0,0,1] if faint else [3,2,1,1,0,2]
                self.assertEqual(report['gear']['counts'], expected)
                self.assertEqual(report['_coach'][0][9:], expected)

    def test_weak_glove_still_blocks_rolls_before_filtering_and_duplicate_items_keep_their_slots(self):
        season, version, *_ = gear._index()
        data = dict(set=season, dataVersion=version, patchAtSync='19.2')
        image = Image.new('RGB', (1428,804))
        item = dict(id='DA_InfinityEdge', similarity=.94)
        for name, key, expected in [('DA_ThiefsGloves', 'recovered', 0),
                                    ('DA_ThiefsGlovesRadiant', 'fromResult', 0),
                                    ('DA_InfinityEdge', 'recovered', 2),
                                    ('DA_InfinityEdge', 'fromResult', 2)]:
            with self.subTest(name=name, key=key):
                matches = [item, dict(id=name, similarity=.85, **{key: True}), item]
                with patch.object(gear, '_icons', return_value=matches):
                    result = gear.inspect(image, data, 1, bars=[[(714,250)],[(714,120)]])
                self.assertEqual(result['counts'], [expected,0,0,0,expected,0])
                self.assertTrue(all(h['items']==matches for h in result['holders']))

    def test_bridge_does_not_mistake_the_second_copy_for_a_direct_read(self):
        _, version, keys, matrix, _ = gear._index()
        ids = ['DA_HandOfJustice', 'DA_Bard19_UniqueItem', 'DA_Bard19_UniqueItem']
        for weak in (1, 2):
            with self.subTest(weak=weak):
                rack = self.three_icons(ids, weak)
                direct = gear._icons(rack, 100, 50, keys, matrix)
                self.assertEqual([m['id'] for m in direct], ids[:2])
                pixels = np.zeros((804,1428,3), dtype=np.uint8)
                pixels[70:170,614:814] = rack[:,:,::-1]
                holder = dict(team=1, x=.5, y=120/804, items=direct)
                info = dict(version=version,holders=[holder])
                with patch.object(gear,'_extra_markers',return_value=[]):
                    gear.recover_opponents(Image.fromarray(pixels), info, [(714,120)])
                self.assertEqual(holder['items'][:2], direct)
                self.assertEqual([m['id'] for m in holder['items']], ids)
                self.assertTrue(holder['items'][2].get('recovered'))
                self.assertLess(holder['items'][2]['similarity'],direct[1]['similarity'])

    def test_two_clear_anchors_can_rescue_a_faint_trailing_icon(self):
        _, _, keys, matrix, _ = gear._index()
        ids = ['DA_Component_TearOfTheGoddess', 'DA_GuinsoosRageblade', 'DA_Bard19_UniqueItem']
        image = self.three_icons(ids, 2)
        first = gear._icons(image, 100, 50, keys, matrix)
        self.assertEqual([m['id'] for m in first], ids[:2])
        resolved = gear._icons(image, 100, 50, keys, matrix, bridge=True)
        self.assertEqual([m['id'] for m in resolved], ids)
        self.assertEqual(first, resolved[:2])
        image[58:74, 109:125] = 0
        self.assertEqual(gear._icons(image, 100, 50, keys, matrix, bridge=True), first)
