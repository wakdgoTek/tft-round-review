import unittest

from appearance_gate import Marker, check


class TestRecognitionGate(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c = [Marker(1,'2',1,x,.2) for x in (.4,.5,.6)]
        self.labels = {self.a: ('a',True,True),self.b: ('b',True,False),self.c: ('c',False,False)}

    def compare(self,new):
        return check(self.labels,{self.a:'a'},new,games=[1])

    def test_missing_marker_cannot_be_hidden_by_two_gains(self):
        r = self.compare({self.b:'b',self.c:'c'})
        self.assertTrue(r['improved'])
        self.assertFalse(r['passes'])
        self.assertEqual(r['losses'],[self.a])
        self.assertEqual(r['stats']['wearer','after'],0)
        self.assertEqual(r['stats']['middle_enemy','labels'],2)

    def test_wrong_change_and_incomplete_games(self):
        self.assertFalse(self.compare({self.a:'a',self.b:'c'})['passes'])
        self.assertTrue(self.compare({self.a:'a',self.b:'b'})['passes'])
        with self.assertRaises(ValueError):
            check(self.labels,{}, {},games=[1,2])
        with self.assertRaises(ValueError):
            check({}, {}, {},games=[])

    def test_different_positions_or_sides_are_not_interchangeable(self):
        other=Marker(1,'2',0,.4,.2)
        self.assertFalse(self.compare({other:'a'})['passes'])
        self.assertFalse(self.compare({self.b:'a'})['passes'])
