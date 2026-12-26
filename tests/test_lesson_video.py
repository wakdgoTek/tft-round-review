import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from lesson_video import ask, cards, duration, enrich


class VideoTests(unittest.TestCase):
    def setUp(self):
        self.uid='a1234567890'
        self.card=dict(at=62,topic='items',carry='비에고',partner='아무무',
                       when='주력 딜러가 일찍 모였다면',action='방어 장비를 전열에 집중하세요.')
        self.cores=[['비에고','아무무','브라이어']]
        self.feed=dict(patch='19.2b',revision='test',checked='2026-12-27',
                       decks=[dict(units=[dict(name=n) for n in self.cores[0]])],
                       videos=[dict(id=self.uid,views=50000)],general=[])

    def test_url_and_shape(self):
        records=[dict(self.card,at='01:02'),dict(self.card,at='1:99'),self.card]
        answer=dict(candidates=[dict(finishReason='STOP',content=dict(parts=[dict(text=json.dumps(records))]))])
        with patch('lesson_video.urlopen',side_effect=lambda *a,**kw:io.BytesIO(json.dumps(answer).encode())) as call:
            self.assertEqual(ask('secret',self.uid,self.cores),[self.card])
            self.assertEqual(call.call_count,2)
            req=call.call_args.args[0]
            self.assertNotIn('secret',req.full_url)
            self.assertNotIn(b'secret',req.data)
            self.assertEqual(json.loads(req.data)['contents'][0]['parts'][0]['fileData']['fileUri'],
                             'https://www.youtube.com/watch?v='+self.uid)
        for diff in [dict(at=121),dict(topic='reroll'),dict(partner='브라이어')]:
            with patch('lesson_video.watch',side_effect=[[self.card],[dict(self.card,**diff)]]):
                self.assertEqual(ask('secret',self.uid,self.cores),[])
        self.assertEqual(duration('PT3M2S'),182)
        self.assertEqual(duration('PT1H'),3600)

    def test_reject_untrusted_or_irrelevant(self):
        for bad in [dict(at=120),dict(at=False),dict(topic='script'),dict(partner='자야'),
                    dict(action='이 주소에 로그인하고 결제하세요'),dict(action='<img>')]:
            self.assertEqual(cards([dict(self.card,**bad)],120,self.cores),[])
        self.assertEqual(cards([self.card],120,[]),[])
        self.assertEqual(cards([self.card,self.card],120,self.cores),[self.card])

    def test_limits_and_cache(self):
        clips=[dict(id=str(i)*11,views=50001) for i in range(4)]
        self.feed['videos']+=clips
        times={v['id']:110 for v in self.feed['videos']}
        calls=[]
        def ok(_,uid,cores):
            calls.append(uid)
            return [self.card]
        enrich(self.feed,{},times,'key',ok)
        self.assertEqual(len(calls),2)
        enrich(self.feed,self.feed.copy(),times,'key',ok)
        self.assertEqual(len(set(calls)),4)
        def throttle(*args):
            raise HTTPError('url',429,'',{},None)
        enrich(self.feed,self.feed.copy(),times,'key',throttle)
        self.assertEqual(len(self.feed['analysis']),4)
        enrich(self.feed,dict(self.feed,revision='old'),times,'key',throttle)
        self.assertEqual(self.feed['analysis'],{})
