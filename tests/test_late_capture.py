"""Offline late-start capture through the real snapshot, archive and restore paths."""
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

import armory
import catalog
import game_lifecycle
import unit_evidence
from recordings import MatchCapture, Recorder, read_json, write_json


class LateCaptureTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.stats=self.folder/'TFT'/'Saved'/'Logs'/'TFTEoGStats.json'
        self.stats.parent.mkdir(parents=True)
        self.items=self.folder/'items.json'
        self.items.write_text(json.dumps({'items':[{'id':'fixture-item'}]}),encoding='utf-8')
        self.catalog={'patchAtSync':'19.2','dataVersion':'19.2.1','units':[{'id':'fixture-unit'}]}
        self.db={}
        self.rec=self.client()
        self.start=datetime(2026,12,30,12,tzinfo=timezone.utc)
        # The local recorder uses the desktop's zone, the TFT transition UTC.
        local=timezone(timedelta(hours=9))
        self.joined=(self.start+timedelta(seconds=400)).astimezone(local)
        self.end=(self.start+timedelta(seconds=490)).astimezone(local)
        # The game process predates the InGame transition by two minutes.
        birth=(int(self.start.timestamp())-120+11644473600)*10_000_000
        self.session=f'1234:{birth}/2026.12.30-12.00.00:000'

    def client(self):
        rec=Recorder(self.folder/'TftRoundReview',lambda:'19.2',None,vault_credentials=Mock())
        rec.auto_analyze=True
        rec.vault.transport=self.transport
        rec.vault.connect('a'*64)
        return rec

    def transport(self,path,token,payload=None,headers=None):
        self.assertEqual(token,'a'*64)
        if path=='/list':
            return dict(rows=[r[0] for r in self.db.values()],available=True)
        if path=='/save':
            row=dict(info=headers['X-Info'],created=int(time.time()*1000))
            self.db[headers['X-Match']]=(row,payload)
            return dict(created=row['created'],available=True)
        if path=='/load':
            return self.db[headers['X-Match']][1]
        self.fail(f'Unexpected request {path}')

    def capture(self,*,duration=490,offset=-3,recovered=False,session=None):
        piece=dict(championName='fixture-unit',starLevel=2,itemNames=['fixture-item'])
        players=[dict(boardPieces=[piece],PUUID='private-value') for _ in range(2)]
        result=dict(statsBlock=dict(gameLengthSeconds=duration,players=players))
        self.stats.write_text(json.dumps(result),encoding='utf-8')
        stamp=self.end.timestamp()+offset
        os.utime(self.stats,(stamp,stamp))
        frame=Image.new('RGB',(640,360),'orange')
        with patch('recordings.now_label',side_effect=[self.joined.isoformat(),self.end.isoformat()]):
            game=MatchCapture(self.rec.root,'19.2',self.session if session is None else session)
            game.clock_origin=self.joined.timestamp()-100
            for elapsed in (0,4,16,34,50,55,70,85):
                game.frame(None,100+elapsed,frame)
            game.finish(True,True)
        match=self.rec.match(game.id)
        self.assertEqual(match['status'],'complete')
        self.assertEqual([g['stage'] for g in match['groups']],[None,None])
        self.assertFalse(match['autoPending'])
        if recovered:
            match['recoveredEnd']=True
            write_json(self.rec.root/game.id/'match.json',match)
        self.rec._snapshots[game.id]=None
        with patch.object(catalog,'DATA_DIR',self.folder),patch.object(catalog,'load',return_value=self.catalog), \
                patch.object(armory,'BUNDLED',self.items):
            self.assertTrue(self.rec._run_unit_task())
        return game.id,read_json(self.rec.root/game.id/'end-boards.json',[])

    def test_late_join_preserves_partial_record_after_server_restore(self):
        ident,boards=self.capture()
        self.assertEqual(len(boards),2)
        self.assertEqual(boards[0][0]['items'],['fixture-item'])
        self.assertEqual(list(self.db),[ident])
        self.assertFalse(self.rec.vault.pending)
        fresh=self.client()
        summary=fresh.matches()[0]
        self.assertTrue(summary['partialReview'])
        self.assertEqual(summary['analyzed'],0)
        record=fresh.match(ident)
        self.assertTrue(record['partialReview'])
        self.assertEqual(record['captureDelaySeconds'],400)
        self.assertEqual(record['started'],self.joined.isoformat())
        self.assertEqual([g['elapsedSeconds'] for g in record['groups']],[0,50])
        self.assertFalse(any(g.get('review') for g in record['groups']))
        self.assertFalse(record['samples'])
        for text in ('captureSession','captureTimes','private-value','fixture-unit','fixture-item'):
            self.assertNotIn(text,json.dumps([summary,record]))
        self.assertFalse(list(self.folder.rglob('*.jpg')))

    def test_unrelated_or_unverified_result_cannot_create_partial_history(self):
        for options in (dict(duration=90),dict(duration=1600),dict(offset=-110),dict(offset=25),
                        dict(recovered=True),dict(session='1234'),dict(session='1234:bad/not-a-time')):
            with self.subTest(options=options):
                ident,boards=self.capture(**options)
                self.assertFalse(boards)
                self.assertNotIn(ident,list(self.db))
                self.assertFalse(self.rec.vault.pending)

    def test_session_time_is_local_and_requires_an_earlier_process(self):
        measure=game_lifecycle.capture_delay_seconds
        record=dict(captureSession=self.session,started=self.joined.isoformat(),ended=self.end.isoformat())
        self.assertEqual(measure(record),400)
        self.assertEqual(measure(dict(record,started=self.joined.astimezone(
            timezone(timedelta(hours=9))).isoformat())),400)
        birth=(int(self.joined.timestamp())+11644473600)*10_000_000
        for change in (dict(archived=True),dict(captureSession=None),
                       dict(captureSession='1:000000000000000000/2026.12.30-12.00.00:000'),
                       dict(captureSession=f'1:{birth}/2026.12.30-12.00.00:000'),
                       dict(captureSession=self.session+'bad'),dict(started=self.start.isoformat()),
                       dict(started=(self.start+timedelta(seconds=89)).isoformat()),
                       dict(started=self.joined.replace(tzinfo=None).isoformat()),
                       dict(ended=None),dict(ended=(self.start+timedelta(hours=4)).isoformat())):
            self.assertEqual(measure(dict(record,captureDelaySeconds=400,**change)),0)

    def test_result_timing_does_not_extend_the_audio_window(self):
        record=dict(captureSession=self.session,started=self.joined.isoformat(),ended=self.end.isoformat())
        template=('[2026.12.30-{}][ 23]TFT: [Client] TFTAudioEventSubsystem: '
                  'Trigger[Audio.Event.VO.Unit.Spell] Actor[TFTCharacter_81 {{DA_Ziggs19}}]\n')
        log=self.folder/'TFT.log'
        log.write_text(''.join(template.format(t) for t in ('12.01.00:000','12.07.00:000')),encoding='ascii')
        os.utime(log,(self.end.timestamp(),)*2)
        events=unit_evidence.audio_events(self.folder,record,{'DA_Ziggs19'})
        self.assertEqual([t-self.start.timestamp() for t,*_ in events],[420])

    def test_replaced_result_is_not_linked_even_with_a_matching_length(self):
        read=Path.read_bytes
        def replace(path):
            raw=read(path)
            if path==self.stats:
                os.utime(path,(self.end.timestamp(),)*2)
            return raw
        with patch.object(Path,'read_bytes',replace):
            ident,boards=self.capture()
        self.assertFalse(boards)
        self.assertNotIn(ident,self.db)
