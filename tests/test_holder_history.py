"""Anonymous, generated data only. No screenshots or player records."""
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import gear_evidence as gear
import unit_evidence as units


def rack(*items, team=0, uid=None, x=.45):
    h = dict(team=team, x=x, y=.4, back=True, items=[dict(id=i, similarity=.96) for i in items])
    h['_patch'] = np.random.default_rng(44).integers(0, 256, (24, 26, 3), dtype=np.uint8)
    if uid:
        h.update(unitId=uid, unitSource='결과 장비 대조')
    return h


def fight(stage, *holders):
    return dict(stage=stage, index=int(stage[-1]), teams=[[dict(id='A')], []],
                gear=dict(holders=list(holders), capture=1, aspect=1.8), bars=[3, 3])


class HolderHistory(unittest.TestCase):
    def test_repeated_tile_and_unique_item_need_visual_support_and_a_real_anchor(self):
        start = rack('sword')
        end = rack('sword', 'armor', uid='A')
        rows = [fight('3-3', start), fight('3-5', rack('sword')), fight('3-6', end)]
        units.carry_links(dict(enumerate(rows)))
        self.assertEqual(start['unitId'], 'A')
        self.assertEqual(start['witness']['stage'], '3-6')
        self.assertEqual(len(start['items']), 1)
        self.assertNotIn('_patch', repr(rows))

    def test_movement_gap_new_holder_badge_drop_and_flat_portrait_break_the_trail(self):
        for case in ('lost', 'moved', 'absent', 'duplicate', 'badge', 'swapped', 'rolled', 'copied', 'flat'):
            with self.subTest(case=case):
                first, middle, anchor = rack('a','b'), rack('a','b'), rack('a','b', uid='A')
                rows = [fight('3-1', first), fight('3-2', middle), fight('3-3', anchor)]
                if case == 'lost':
                    rows.pop(1)
                elif case == 'moved':
                    middle['x'] += .055
                elif case == 'absent':
                    rows[1]['teams'][0] = []
                elif case == 'duplicate':
                    rows[1]['gear']['holders'].append(rack('a','b', x=.75))
                elif case == 'badge':
                    first['badge'], anchor['badge'] = 3, 2
                elif case == 'swapped':
                    first['items'].append(dict(id='other',similarity=.69))
                    anchor['items'].append(dict(id='changed',similarity=.97))
                elif case == 'rolled':
                    middle['items'].append(dict(id='DA_ThiefsGloves',similarity=.65))
                elif case == 'copied':
                    anchor['unitSource'] = '직전 교전 장비·위치'
                elif case == 'flat':
                    anchor['_patch'][:] = (255,0,0)
                units.carry_links(dict(enumerate(rows)))
                self.assertNotIn('unitId', first)

    def test_user_side_does_not_identify_a_glove_roll_or_conflicting_third_slot(self):
        for glove in gear.GLOVES:
            h = rack('a','b',glove)
            h['items'][-1]['similarity'] = .68
            self.assertEqual(units.evidence(h), [])
            row = fight('3-2', h)
            units.bind_equipment(row, 0, {}, [dict(id='A',items=['a','b'])], [rack('a','b',uid='A')])
            self.assertNotIn('unitId', h)
        h = rack('a','b','c')
        h['items'][-1]['similarity'] = .65
        units.bind_equipment(fight('3-2',h), 0, {}, [dict(id='A',items=['a','b','x'])], [rack('a','b','x',uid='A')])
        self.assertNotIn('unitId', h)

    def test_glove_guess_needs_cast_or_matching_fight_and_appearance(self):
        for repeat in (False, True):
            a = rack('a','b','DA_ThiefsGloves',team=1,uid='X')
            b = rack('x','y','DA_ThiefsGloves',team=1,uid='X')
            rows = [fight('4-1', a), fight('5-3', b)]
            for row in rows:
                row['gear']['holders'][0]['unitSource'] = '도적의 장갑·상대 덱 추정'
                row['teams'][1].append(dict(id='X',source='도적의 장갑·상대 덱 추정'))
                if repeat:
                    row['_casts'] = {('1','C'),('2','B')}
            units.corroborate_gloves(rows, [1,1])
            self.assertEqual(bool(a.get('unitId')), repeat)
            self.assertEqual(bool(a.get('witness')), repeat)
            self.assertEqual(bool(rows[0]['teams'][1]), repeat)

    def test_temporary_icons_stay_visible_but_not_in_coach_counts(self):
        image = Image.new('RGB', (1280, 804))
        season, version, *_ = gear._index()
        for glove in gear.GLOVES:
            matches = rack('DA_InfinityEdge', 'DA_Deathblade', glove)['items']
            with patch.object(gear, '_icons', return_value=matches):
                result = gear.inspect(image, {'set':season,'dataVersion':version,'patchAtSync':'19.2'}, 1,
                                      bars=[[(640,450)],[(640,150)]])
            self.assertEqual(result['counts'], [0]*6)
            self.assertTrue(all(len(h['items'])==3 for h in result['holders']))
