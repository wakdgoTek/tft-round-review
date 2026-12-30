import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from PIL import Image
import meta_research
import recordings
import session_store


class VolatileTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.rec=recordings.Recorder(self.folder,lambda:'19.2',lambda *a:{},volatile=True)

    def test_record_preview_replay_rotate_without_disk(self):
        rec=self.rec
        match=recordings.MatchCapture(rec.root,'19.2')
        image=Image.new('RGB',(640,360),'orange')
        for t in (100,103,106):
            match.frame('2-1',t,image)
        match.finish(True)
        self.assertEqual(rec.matches()[0]['status'],'complete')
        self.assertTrue(rec.image(match.id,1,'first',preview=True))
        path=match.directory/'1-first.jpg'
        with Image.open(path) as decoded:
            self.assertEqual(decoded.size,image.size)
        self.assertFalse(list(self.folder.iterdir()))
        recordings.MatchCapture(rec.root,'19.2')
        self.assertFalse(rec.matches())
        self.assertFalse(path.exists())
        with self.assertRaises(FileNotFoundError):
            path.store(b'old')
        self.assertFalse(list(self.folder.iterdir()))

    def test_memory_cap_and_legacy_preservation(self):
        base=self.folder/'recordings'
        old=base/('a'*32)
        old.mkdir(parents=True)
        (old/'legacy.jpg').write_bytes(b'old')
        root=session_store.SessionRoot(base,5)
        path=root.begin('b'*32)/'1-first.jpg'
        path.store(b'12345')
        path.store(b'1')
        self.assertEqual(root.size,1)
        with self.assertRaises(session_store.SessionFull):
            path.store(b'123456')
        self.assertEqual(path.read_bytes(),b'1')
        self.assertEqual((root/old.name/'legacy.jpg').read_bytes(),b'old')

    def test_report_reserve_compresses_only_when_needed_and_counts_physical_bytes(self):
        root=session_store.SessionRoot(self.folder,limit=0,legacy=False)
        folder=root.begin('c'*32)
        path=folder/'postgame-units.json'
        spare=4096
        used=4*1024*1024-spare
        with patch.object(session_store.zlib,'compress',side_effect=AssertionError('unexpected compression')):
            (folder/'occupied').store(b'x'*used)
            path.store(b'{}')
            with self.assertRaises(session_store.SessionFull):
                (folder/'1-first.jpg').store(b'x'*50000)
        raw=b'{"boards":['+b'{"index":1},'*3200+b'{}]}'
        path.store(raw)
        self.assertEqual(path.stat().st_size,len(raw))
        self.assertEqual(path.read_bytes(),raw)
        self.assertEqual(len(recordings.read_json(path,{})['boards']),3201)
        self.assertLessEqual(root.size,4*1024*1024)
        self.assertGreater(root.size,used)
        stored=root.size
        with self.assertRaises(session_store.SessionFull):
            path.store(b'x'*(8*1024*1024+1))
        self.assertEqual(root.size,stored)
        self.assertEqual(path.read_bytes(),raw)
        path.store(b'{}')
        self.assertEqual(root.size,used+2)
        path.store(raw)
        path.unlink()
        self.assertEqual(root.size,used)
        path.store(raw)
        root.begin('d'*32)
        self.assertEqual(root.size,0)
        self.assertFalse(path.exists())
        self.assertFalse(list(self.folder.iterdir()))

    def test_consent_separate_and_no_backfill(self):
        rec=self.rec
        rec.configure(False,False,'',share_stats=True)
        self.assertFalse(rec.study_since)
        rec.study.file=self.folder/'result'
        rec.study.file.write_text('{}')
        rec.configure(False,False,'',study_consent=True)
        with patch.object(meta_research.threading,'Thread') as thread:
            rec.study.check(rec)
            thread.assert_not_called()
        self.assertTrue(rec.status()['studyConsent'])
        rec.configure(False,False,'',study_consent=False)
        self.assertFalse(rec.study_since)
        self.assertTrue(rec.share_since)

    def test_numeric_lobby_only(self):
        root=Path(meta_research.__file__).parent
        data=json.loads((root/'catalog.json').read_bytes())
        items=json.loads((root/'armory.json').read_bytes())['items']
        if data['patchAtSync']!='19.2':
            self.skipTest('Refresh study dictionary')
        board=[dict(championName=u['id'],starLevel=2,itemNames=[items[1]['id']]) for u in data['units'][:3]]
        players=[dict(ffaStanding=i,boardPieces=board,summonerName='private') for i in range(1,9)]
        doc=dict(queueId=1090,queueType='NORMAL_TFT',gameMode='TFT',
                 statsBlock=dict(setCoreName='TFTSet19',players=players))
        payload=meta_research.summarize(doc,data,items)
        self.assertEqual(payload[1][0][-3:],[8,4,1])
        self.assertTrue(all(type(n) is int for row in payload[1] for n in row))
        players.pop()
        self.assertIsNone(meta_research.summarize(doc,data,items))
