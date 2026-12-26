import unittest
from datetime import datetime, timezone
from lesson_feed import videos, tiers, rss


class LessonFeedTests(unittest.TestCase):
    def test_filter(self):
        now = datetime(2026,12,27,tzinfo=timezone.utc)
        row = ['abcdefghijk','19.2B 롤토체스 강의','2026-12-18T00:00:00Z',100000,'02:47 - 키아나','test']
        self.assertEqual(videos([row,row], '19.2b', now)[0]['marks'],[(167,'키아나')])
        for i,value in [(0,'../secrets'),(1,'19.2 롤토체스 강의'),(1,'19.2b 롤토체스 강의 PBE'),
                        (3,99999),(2,'2026-11-01T00:00:00Z'),(2,'2027-01-01T00:00:00Z')]:
            bad = row.copy()
            bad[i]=value
            self.assertEqual(videos([bad],'19.2b',now),[])
        with self.assertRaises(ValueError):
            list(rss(b'<!DOCTYPE bad>'))

    def test_match_carry_and_variant(self):
        desk = ('<title>추천 (19.2b)</title><tr><th>락 베인</th><td>S</td>'
                '<td>4.2</td><td>55%</td><td>베인, 자크, 잭스</td></tr>')
        op = ('패치 19.2b<article><button aria-label="조합 펼치기: 락 베인"></button>'
              '<span role="img" aria-label="S">리롤 7</span>'
              + ''.join(f'<a href="/champion/DA_{i}?"><span aria-label="{u}"><img></span></a>'
                        for i,u in enumerate(['베인','자크','멜']))
              + '평균 순위 4.22 순방률 53.5% 게임 수 1,200</article>')
        self.assertEqual(tiers(op,desk)[1][0]['units'][0]['name'],'베인')
        for altered in [desk.replace('락','재즈'),desk.replace('19.2b','19.2'),desk.replace('베인','요릭'),
                        desk.replace('>S<','>B<')]:
            with self.assertRaises(ValueError):
                tiers(op,altered)
        for altered in [op.replace('1,200','999'),op.replace('53.5','48.2'),op.replace('4.22','4.61')]:
            with self.assertRaises(ValueError):
                tiers(altered,desk)
