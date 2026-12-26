import unittest

from appearance_gate import Marker, check, diagnose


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

    def test_labels_split_by_camera_match_and_error_type(self):
        d = Marker(2,'3',0,.5,.3)
        labels = {**self.labels, d:('d',False,False)}
        observations = [(1,1,'a')]*8 + [(2,0,'a'), (2,1,'b'), (2,1,'b'), (2,1,'c')]
        predictions = {self.b:'wrong', d:'d'}
        diag = diagnose(labels, predictions, observations, {self.b:3,self.c:4}, games=[1,2])
        self.assertEqual(diag['breakdown']['middle_enemy_wearer','unseen','unknown'],1)
        self.assertEqual(diag['breakdown']['enemy','top3','wrong'],1)
        self.assertEqual(diag['by_unit'][1,'c','one_game','below3','unknown'],1)
        self.assertEqual(diag['totals']['own','none','correct'],1)
        self.assertEqual(sum(n for (s,_,_),n in diag['totals'].items() if s=='all'),4)
        stats = check(labels,predictions,{d:'d'},games=[1,2])['stats']
        self.assertEqual(stats['all','wrong_before'],1)
        self.assertEqual(stats['all','wrong_after'],0)
        self.assertEqual(stats['all','unknown_after'],3)

    def test_missing_measurements_do_not_count_as_missing_training_data(self):
        d = Marker(2,'3',0,.5,.3)
        labels = {self.a:('a',True,False),d:('a',False,False)}
        def audit(ranks):
            return diagnose(labels,{d:'a'},[(2,1,'a')],ranks,games=[1,2])
        self.assertEqual(audit({self.a:None})['breakdown']['enemy','unscored','unknown'],1)
        for ranks in ({}, {self.a:0}, {self.a:True}):
            with self.assertRaises(ValueError):
                audit(ranks)
        with self.assertRaises(ValueError):
            diagnose(labels,{},[(3,1,'a')],{},games=[1,2])
