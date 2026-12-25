import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import catalog
import recordings
from review_archive import unpack


class ArchivedReviews(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.rec=self.restart()
        self.game=recordings.MatchCapture(self.rec.root,'19.2')
        for t in (100,103,106):
            self.game.frame('2-1',t,Image.new('RGB',(640,360),'orange'))
        self.game.finish(True,True)
        self.key=self.game.id

    def restart(self):
        return recordings.Recorder(self.folder,lambda:'19.2',lambda *args:None,volatile=True)

    def analyze(self,cloud=False):
        report={'verdict':'승리','summary':'첫 공격 대상을 확인하세요.',
                'factors':[{'captureNumber':1}],'analysisProvider':'cloud' if cloud else 'local',
                'adjustments':[{'action':'전열 조정'}],'gear':{'capture':1,'holders':[]},
                'boards':{'own':{'units':[{'row':1,'column':4,'stars':2,'items':['sword']}]},
                          'opponent':{'units':[{'row':4,'column':6}]}},
                'image':'data:image/jpeg;base64,forbidden','_coach':'forbidden'}
        with patch.object(self.rec,'_prepare_group',return_value=(report,['first'])):
            if cloud:
                with patch.object(recordings.cloud_coach,'complete'):
                    self.rec._cloud_batch(self.key,[1])
            else:
                self.rec._review_saved(self.key,1,'',provider='builtin')
        self.assertFalse(self.rec.archive.problem)

    def test_next_game_and_restart_keep_completed_reports_only(self):
        self.analyze()
        self.assertEqual(self.rec.history()['total'],1)
        self.assertTrue(self.rec.image(self.key,1,'first'))
        recordings.MatchCapture(self.rec.root,'19.2')
        for rec in [self.rec,self.restart()]:
            self.assertEqual(rec.history()['total'],1)
            info=rec.matches()[0]
            self.assertTrue(info['archived'])
            self.assertFalse(info['autoPending'])
            self.assertEqual(info['captures'],0)
            self.assertIsNone(rec.image(self.key,1,'first'))
            doc=rec.match(self.key)
            self.assertNotIn('captureSession',doc)
            self.assertNotIn('forbidden',json.dumps(doc))
            report=doc['groups'][0]['review']
            self.assertEqual(report['boards']['own']['units'][0]['items'],['sword'])
            self.assertEqual(report['boards']['opponent']['units'][0]['column'],6)
            self.assertEqual(report['adjustments'][0]['action'],'전열 조정')
            with self.assertRaises(ValueError):
                rec.queue_review(self.key,1,'')
        self.assertFalse(list(self.folder.rglob('*.jpg')))
        self.assertFalse(list(self.folder.rglob('*.tmp')))

    def test_cloud_then_unit_pass_joins_saved_match_without_reanalysis(self):
        self.analyze(cloud=True)
        key=recordings.recognition_key(self.rec.match(self.key))
        row={'gear':{'holders':[{'team':1,'unitId':'x','items':[{'id':'bow'}]}]},
             'bodyMatches':[{'id':'x','team':1,'x':.43,'y':.2}]}
        evidence={'groups':{'1':row},'evidenceKey':key}
        with patch('unit_evidence.cached',return_value=evidence):
            self.rec.unit_review(self.key)
        self.assertFalse(self.rec.archive.problem)
        self.rec._archive_review(self.rec.match(self.key))
        rec=self.restart()
        with patch('unit_evidence.cached',side_effect=AssertionError('no capture access')), \
                patch.object(catalog,'load',side_effect=AssertionError('no current catalog')):
            saved=rec.unit_review(self.key)
        self.assertEqual(saved['groups']['1'],row)
        self.assertIn('dictionary',saved)
        self.assertEqual(saved['evidenceKey'],recordings.recognition_key(rec.match(self.key)))
        with closing(sqlite3.connect(rec.archive.path)) as db:
            blob=db.execute('SELECT report FROM reviews').fetchone()[0]
            self.assertNotIn('forbidden',str(unpack(blob)))

    def test_archive_failure_preserves_live_review(self):
        with patch.object(self.rec.archive,'_open',side_effect=sqlite3.OperationalError()):
            with patch.object(self.rec,'_prepare_group',return_value=({'summary':'결과'},['first'])):
                self.rec._review_saved(self.key,1,'',provider='builtin')
        self.assertTrue(self.rec.status()['archiveNotice'])
        self.assertEqual(self.rec.match(self.key)['groups'][0]['review']['summary'],'결과')
        self.assertTrue(self.rec.image(self.key,1,'first'))

    def test_no_automatic_deletion_or_limit(self):
        self.analyze()
        match=self.rec.match(self.key)
        for i in range(25):
            self.rec._archive_review(dict(match,id=f'{i:032x}',started=f'2026-12-{i+1:02}T10:00:00'))
        rec=self.restart()
        self.assertEqual(rec.history()['total'],26)
        self.assertEqual(len(rec.matches()),20)
        self.assertEqual(len(rec.history(None)['matches']),26)
        self.assertEqual(rec.match('0'*32)['groups'][0]['stage'],'2-1')
