import unittest

import numpy as np
from PIL import Image

import opening_mana as mana


class ManaTests(unittest.TestCase):
    def test_full_bar_and_color(self):
        image = np.zeros((804, 200, 3), dtype=np.uint8)
        image[60:63, 76:124] = [161, 30, 30]
        image[65:67, 76:106] = [45, 112, 175]
        self.assertEqual(mana.fraction(Image.fromarray(image), 100, 60), .625)
        image[60:63, 76:100] = 0
        self.assertIsNone(mana.fraction(Image.fromarray(image), 100, 60))

    def test_distinct_casters_only(self):
        units = {k:dict(stats=dict(range=4, startMana=m, maxMana=80)) for k,m in [('a',50),('b',0)]}
        racks = [dict(x=x, y=.1, team=1, items=[dict(id='item')]) for x in (.5,.6)]
        row = dict(teams=[[],[dict(id='a'),dict(id='b')]],gear=dict(holders=racks),
                   _size=(1000,800),_casts={('1','a'),('2','b')})
        for fill in (0,None,.32,.77):
            row['_opening'] = [(500,80,fill),(600,80,0)]
            mana.assign(row,units)
            self.assertFalse(any('unitId' in r for r in racks))
        row['_opening'] = [(500,80,.60),(600,80,0)]
        row['_casts'].add(('3','a'))
        mana.assign(row,units)
        self.assertFalse(any('unitId' in r for r in racks))
        row['_casts'].remove(('3','a'))
        mana.assign(row,units)
        self.assertEqual([r['unitId'] for r in racks],['a','b'])
