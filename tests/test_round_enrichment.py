import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

import board_cues
import cloud_coach
import recordings
import round_augments
import unit_evidence as ue


def rack(*ids):
    return dict(team=1,x=.4,y=.08,items=[dict(id=i,similarity=.9) for i in ids])


class ReviewEnrichmentTests(unittest.TestCase):
    def test_double_ocr_jump_cannot_lock_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture=recordings.MatchCapture(Path(tmp),'19.2')
            def feed(label,stamp):
                capture.frame(label,stamp,Image.new('RGB',(640,360)))
            for label,t in [('1-1',0),('3-3',6),('1-2',11),('1-3',47),('1-4',78),('2-1',86)]:
                feed(label,t)
                feed(label,t+1.5)
            self.assertEqual([g['stage'] for g in capture.groups],['1-1','1-2','1-3','1-4','2-1'])
            feed('2-5',150)
            feed('2-5',152)
            self.assertEqual(capture.groups[-1]['stage'],'2-5')

    def test_tall_player_nameplate_and_duplicate_under_rack(self):
        frame=Image.new('RGB',(1280,804))
        draw=ImageDraw.Draw(frame)
        for x,y,h in [(530,55,9),(690,60,3),(690,88,3),(815,66,3)]:
            draw.rectangle([x,y,x+48,y+h-1],fill=(220,15,16))
        self.assertEqual(len(board_cues.markers(frame,equipment=True)[1]),2)

    def test_distinct_persistent_views_not_one_offer_or_tie(self):
        a=('DA_A','A',.92,.25)
        b=('DA_B','B',.94,.08)
        accepted=round_augments.consensus
        self.assertFalse(accepted([(0,[a]),(0,[a])]))
        self.assertFalse(accepted([(0,[a]),(2,[a]),(3,[b])]))
        self.assertFalse(accepted([(0,[a]),(2,[('DA_A','A',.90,.01)])]))
        self.assertEqual(accepted([(0,[a]),(2,[a])]),[dict(id='DA_A',name='A',slot=1)])
        self.assertGreater(len(round_augments.library()[2]),300)

    def test_scout_duplicate_does_not_count_as_own_augment(self):
        g = dict(stage='3-2', reviewFrames=['opening'], frameTimes=dict(opening=1, planning=1),
                 review=dict(perspectives=[dict(number=1,view='정찰')]))
        self.assertFalse(round_augments.own_view(g, 'planning'))
        g['review']['perspectives'][0]['view'] = '내 준비 화면'
        self.assertTrue(round_augments.own_view(g, 'planning'))

    def test_ambiguous_lanes_and_gloves_do_not_force_a_name(self):
        roster={uid:dict(stats=dict(range=4,startMana=0,maxMana=60)) for uid in 'AB'}
        def check(reads,casts,holder):
            r=dict(gear=dict(holders=[holder]),_readings=reads,_casts=casts,teams=[[],[dict(id='A'),dict(id='B')]])
            ue.resolve_opening(r,roster,None,[])
            return holder.get('unitId')
        one=[(.4,.08,0)]
        spells=[(1,'A'),(2,'tank')]
        self.assertEqual(check(one,spells,rack('axe')),'A')
        self.assertIsNone(check(one,spells,rack('DA_ThiefsGloves','axe')))
        self.assertIsNone(check(one+[(.5,.08,None)],spells,rack('axe')))
        self.assertIsNone(check(one,spells+[(3,'B')],rack('axe')))

    def test_late_rack_separate_from_opening_no_shared_or_moved_name(self):
        a=dict(id='A',items=['axe','gem'])
        b=dict(id='B',items=['axe','gem'])
        def check(board):
            r=dict(gear=dict(holders=[]),_later=('opening',[rack('axe','gem')]))
            ue.resolve_hidden(r,board)
            self.assertFalse(r['gear']['holders'])
            self.assertNotIn('_later',r)
            return r.get('followup')
        self.assertFalse(check([a,b]))
        self.assertFalse(check(None))
        self.assertEqual(check([a]),[dict(id='A',items=['axe','gem'],frame='opening')])

    def test_no_secondary_read_across_scout_or_capture_gap(self):
        for detail in [dict(viewBreaks=[1]),dict(compactShopFrames=['opening']),dict(captureGaps=[{}])]:
            ue.check_adjacent(None,detail,dict(_openingScene=True),{},lambda:False)

    def test_only_quantified_alignment_and_actual_streak_break(self):
        base=('a','b')
        left=[42,3,-1,75,40,32,13,2,1]
        action,note=cloud_coach.contextualize(left,'A',base)
        self.assertIn('왼쪽',action)
        self.assertIn('3연승',note)
        left[2]=0
        left[3]=-1
        self.assertEqual(cloud_coach.contextualize(left,'A',base),base)
