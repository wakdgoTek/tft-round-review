import base64
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import cloud_archive as ca
from recordings import Recorder, MatchCapture, recognition_key, summarize_match, write_json


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db={}
        self.creds=Mock()
        self.creds.load.return_value=''
        self.rec=self.restart()
        self.v=self.rec.vault

    def test_legacy_device_counters_are_disabled_in_account_builds(self):
        self.rec.settings.write_text('{"shareSince": 1234}', encoding='utf-8')
        rec=self.restart()
        self.assertFalse(rec.status()['shareStats'])
        self.assertFalse(rec.status()['betaConsent'])
        with self.assertRaises(ValueError):
            rec.configure(True,True,'',share_stats=True)
        rec.configure(True,True,'',provider='builtin')
        self.assertFalse(self.restart().share_since)

    def restart(self):
        rec=Recorder(self.root,lambda:'19.2',lambda *_:None,vault_credentials=self.creds)
        rec.vault.transport=self.transport
        return rec

    def transport(self,path,token='',payload=None,headers=None):
        self.assertEqual(token,'a'*64)
        if path=='/list':
            return {'rows':[row[0] for row in self.db.values()],'available':True}
        if path=='/load':
            return self.db[headers['X-Match']][1]
        if path=='/save':
            meta={'info':headers['X-Info'],'created':int(time.time()*1000)}
            self.db[headers['X-Match']]=(meta,payload)
            return dict(meta,available=True)
        if path=='/delete':
            self.db.clear()
        return {'available':True}

    def sample(self,*,pending=False):
        game=MatchCapture(self.rec.root,'19.2')
        for t in (100,103,106):
            game.frame('3-1',t,Image.new('RGB',(640,360),'orange'))
        game.finish(True,True)
        m=self.rec.match(game.id)
        row=m['groups'][0]
        row['review']={'verdict':'승리','summary':'테스트','image':'forbidden','factors':[{'captureNumber':1}]}
        row['reviewFrames']=['first']
        row['apiKey']='forbidden'
        if not pending:
            m['autoPending']=False
            write_json(self.rec.root/game.id/'match.json',m)
        return m

    def test_no_login_no_network_no_disk(self):
        self.v.transport=Mock()
        self.assertFalse(self.v.permitted())
        backend=Mock()
        self.rec._capture(backend,42)
        backend.WindowFrames.assert_not_called()
        self.assertFalse(self.rec.history()['matches'])
        self.v.transport.assert_not_called()
        with self.assertRaises(ValueError):
            self.v.action({'action':'login','terms':ca.TERMS,'agree':False})
        self.assertFalse(list(self.root.iterdir()))

    def detail(self,rec,identifier):
        # Exercise the actual dispatch without opening a socket.
        import app
        handler=object.__new__(app.ReviewHandler)
        handler.server=Mock(recorder=rec)
        handler.local_request=lambda:True
        handler.send_json=lambda status,body:(status,body)
        handler.path='/api/recordings/'+identifier
        return handler.do_GET()

    def remote_record(self):
        self.v.connect('a'*64)
        match=self.sample()
        self.rec._archive_review(match)
        rec=self.restart()
        rec.vault.connect('a'*64)
        return rec,match['id']

    def test_view_scope_is_random_local_and_rotates_only_on_session_change(self):
        self.assertNotIn('viewSession',self.v.snapshot())
        binding='f'*64
        self.v.transport=Mock(return_value=dict(rows=[],available=True,vaultBinding=binding))
        self.v.connect('a'*64)
        first=self.rec.status()['vault']['viewSession']
        self.assertRegex(first,'^[0-9a-f]{32}$')
        self.assertNotIn(binding,str(self.v.snapshot()))
        self.v.action({'action':'refresh'})
        self.assertEqual(self.v.snapshot()['viewSession'],first)
        self.v.connect('b'*64)
        second=self.v.snapshot()['viewSession']
        self.assertNotEqual(second,first)
        self.v.transport.return_value['vaultBinding']='e'*64
        self.v.action({'action':'refresh'})
        third=self.v.snapshot()['viewSession']
        self.assertNotIn(third,(first,second))
        self.v.action({'action':'logout'})
        self.assertNotIn('viewSession',self.v.snapshot())
        self.v.connect('b'*64)
        self.assertNotIn(self.v.snapshot()['viewSession'],(first,second,third))
        for scope in (first,second,third,self.v.snapshot()['viewSession']):
            self.assertNotIn(scope,str(self.v.transport.call_args_list))

    def test_detail_transport_failures_are_request_scoped_and_recover(self):
        rec,ident=self.remote_record()
        v=rec.vault
        scope=v.snapshot()['viewSession']
        for exc in (TimeoutError(),ca.HTTPException(),ca.StorageError('retry',retryable=True)):
            with self.subTest(error=type(exc).__name__):
                v.transport=Mock(side_effect=exc)
                status,body=self.detail(rec,ident)
                self.assertEqual(status,503)
                self.assertEqual(body['viewSession'],scope)
                self.assertEqual(set(body),{'error','viewSession'})
                self.assertIsNone(rec.match(ident))
                self.assertIsNone(rec._stored(ident,boards=True))
                self.assertNotIn(scope,str(v.transport.call_args_list))
                self.assertEqual(self.detail(rec,'b'*32)[0],404)
        v.transport=self.transport
        status,record=self.detail(rec,ident)
        self.assertEqual((status,record['id']),(200,ident))
        self.assertNotIn('viewSession',record)
        self.assertTrue(record['archived'])
        self.assertFalse(list(self.root.iterdir()))

    def test_deferred_detail_requires_authorized_unexpired_record(self):
        rec,ident=self.remote_record()
        v=rec.vault
        v.transport=Mock(side_effect=AssertionError('unexpected /load'))
        for field,value in (('active',True),('processing',('other',1)),('_unit_resume',['other','key'])):
            with patch.object(rec,field,value):
                status,body=self.detail(rec,ident)
                self.assertEqual(status,503)
                self.assertEqual(body['viewSession'],v.snapshot()['viewSession'])
                self.assertIsNone(rec.match(ident))
                self.assertEqual(self.detail(rec,'c'*32)[0],404)
        rec.active=True
        for invalid in ({'expires':time.time()-1},{'expires':float('nan')},{'id':'c'*32}):
            with patch.dict(v.rows[ident],invalid):
                self.assertEqual(self.detail(rec,ident)[0],404)
        v.reset()
        self.assertEqual(self.detail(rec,ident)[0],404)
        v.transport.assert_not_called()

    def test_denied_corrupt_or_mismatched_detail_is_not_retryable(self):
        rec,ident=self.remote_record()
        v=rec.vault
        other=self.sample()
        bad_payload=ca.encode(other,None,None,[])
        for value in (ca.StorageError('denied'),ca.StorageError(ca.EXPIRED),
                      b'corrupt',bad_payload,ca.StorageError(ca.NO_AUTH)):
            with self.subTest(kind=type(value).__name__):
                v.transport=Mock(side_effect=[value])
                status,body=self.detail(rec,ident)
                self.assertEqual(status,404)
                self.assertNotIn('viewSession',body)
                self.assertIsNone(v.cached)
        self.assertFalse(v.token)
        self.assertNotIn('viewSession',v.snapshot())

    def test_expiry_during_detail_fetch_cannot_return_a_body_or_reuse_notice(self):
        rec,ident=self.remote_record()
        v=rec.vault
        for timeout in (True,False):
            v.rows[ident]['expires']=time.time()+10
            def expire(*args,**kwargs):
                v.rows[ident]['expires']=time.time()-1
                if timeout:
                    raise TimeoutError()
                return self.db[ident][1]
            v.transport=expire
            self.assertEqual(self.detail(rec,ident)[0],404)
            self.assertIsNone(v.cached)

    def test_first_check_timeout_retries_once_after_completion_not_start(self):
        self.v.connect('a'*64)
        v=self.v
        v.last_check=900
        with patch.object(ca.time,'monotonic',return_value=1000) as clock:
            checks=[]
            def slow(path,token):
                self.assertEqual(path,'/check')
                checks.append(clock())
                if len(checks)==1:
                    clock.return_value+=9
                    raise TimeoutError()
                return dict(available=True)
            v.transport=slow
            self.assertFalse(v.permitted())
            self.assertTrue(v.snapshot()['checkPending'])
            for at in (1009,1013.99):
                clock.return_value=at
                self.assertFalse(v.permitted())
            clock.return_value=1014
            self.assertTrue(v.permitted())
            self.assertTrue(v.permitted())
            self.assertFalse(v.snapshot()['checkPending'])
            self.assertEqual(checks,[1000,1014])

    def test_repeated_load_timeouts_do_not_move_probe_or_reenable_capture(self):
        rec,ident=self.remote_record()
        v=rec.vault
        v.last_check=1000
        with patch.object(ca.time,'monotonic',return_value=1000) as clock:
            v.transport=Mock(side_effect=ConnectionResetError())
            for at in (1000,1004):
                clock.return_value=at
                self.assertEqual(self.detail(rec,ident)[0],503)
                self.assertFalse(v.permitted())
            self.assertEqual(v.transport.call_count,2)
            clock.return_value=1005
            v.transport=Mock(return_value=dict(available=True))
            for field,value in (('active',True),('processing',('other',1))):
                with patch.object(rec,field,value):
                    self.assertFalse(v.permitted())
            for field,value in (('pending',object()),('busy',True)):
                with patch.object(v,field,value):
                    self.assertFalse(v.permitted())
            v.transport.assert_not_called()
            self.assertTrue(v.permitted())
            self.assertTrue(v.permitted())
            v.transport.assert_called_once_with('/check','a'*64)

    def test_load_refusal_cancels_quick_recovery(self):
        rec,ident=self.remote_record()
        v=rec.vault
        v.last_check=1000
        with patch.object(ca.time,'monotonic',return_value=1000) as clock:
            v.transport=Mock(side_effect=[TimeoutError(),ca.StorageError('429',retryable=True),dict(available=True)])
            self.assertEqual(self.detail(rec,ident)[0],503)
            clock.return_value=1001
            self.assertEqual(self.detail(rec,ident)[0],503)
            self.assertFalse(v.snapshot()['checkPending'])
            clock.return_value=1060
            self.assertFalse(v.permitted())
            clock.return_value=1061
            self.assertTrue(v.permitted())
            self.assertEqual(v.transport.call_count,3)

    def test_persistent_outage_never_turns_the_watcher_into_a_fast_poll(self):
        self.v.connect('a'*64)
        self.v.last_check=900
        self.v.transport=Mock(side_effect=TimeoutError())
        with patch.object(ca.time,'monotonic') as clock:
            calls=[]
            for second in range(301):
                clock.return_value=1000+second
                self.assertFalse(self.v.permitted())
                if self.v.transport.call_count>len(calls):
                    calls.append(second)
            self.assertEqual(calls,[0,5,65,125,185,245])

    def test_transport_loss_cannot_shorten_a_denial_or_rate_limit(self):
        for rejected in (dict(available=False),dict(available='yes'),ca.StorageError(ca.FULL),
                         ca.StorageError('rate limit',retryable=True),ca.StorageError('denied')):
            with self.subTest(rejected=rejected):
                rec,ident=self.remote_record()
                v=rec.vault
                v.last_check=900
                v.transport=Mock(side_effect=[rejected,TimeoutError(),dict(available=True)])
                with patch.object(ca.time,'monotonic',return_value=1000) as clock:
                    self.assertFalse(v.permitted())
                    clock.return_value=1003
                    self.assertIsNone(rec.match(ident))
                    clock.return_value=1059
                    self.assertFalse(v.permitted())
                    self.assertFalse(v.snapshot()['checkPending'])
                    self.assertEqual(v.transport.call_count,2)
                    clock.return_value=1060
                    self.assertTrue(v.permitted())

    def test_successful_reconnect_and_signout_clear_pending_checks(self):
        self.v.connect('a'*64)
        self.v.last_check=900
        with patch.object(ca.time,'monotonic',return_value=1000) as clock:
            self.v.transport=Mock(side_effect=TimeoutError())
            self.assertFalse(self.v.permitted())
            self.v.transport=self.transport
            self.v.connect('a'*64)
            self.v.transport=Mock(side_effect=TimeoutError())
            clock.return_value=1006
            self.assertTrue(self.v.permitted())
            self.v.transport.assert_not_called()
            clock.return_value=1060
            self.assertFalse(self.v.permitted())
            self.v.reset()
            clock.return_value=1100
            self.assertFalse(self.v.permitted())
            self.assertFalse(self.v.snapshot()['checkPending'])
            self.v.transport.assert_called_once_with('/check','a'*64)

    def test_reopen_on_another_client_logout_delete_and_no_local_files(self):
        self.v.connect('a'*64)
        m=self.sample()
        key=m['id']
        units={'groups':{'1':{'bars':[6,6]}},'evidenceKey':recognition_key(m)}
        self.rec._archive_review(m,units)
        self.assertFalse(self.v.problem)
        self.assertEqual(len(self.db),1)
        recent = self.rec.history()['matches'][0]
        self.assertTrue(recent['savedReview'])
        self.assertEqual(recent['sampleCount'],0)
        self.assertAlmostEqual(recent['expires'],time.time()+7*86400,delta=10)
        self.assertNotIn('forbidden',str(ca.decode(self.db[key][1],key)))
        new=self.restart()
        self.assertEqual(new.history()['total'],0)
        new.vault.connect('a'*64)
        self.assertEqual(new.history()['total'],1)
        self.assertTrue(new.match(key)['archived'])
        self.assertEqual(new.unit_review(key)['groups']['1']['bars'],[6,6])
        self.v.action({'action':'logout'})
        self.assertEqual(self.rec.root.size,0)
        self.assertIsNone(self.rec.match(key))
        self.assertFalse(self.v.permitted())
        new.vault.action({'action':'delete','confirm':'DELETE'})
        self.assertEqual(self.db,{})
        self.assertFalse(list(self.root.iterdir()))

    def test_return_to_party_during_cloud_analysis_survives_reopening(self):
        from game_lifecycle import MatchLifecycle
        from recordings import auto_targets
        from tests.test_game_lifecycle import screen, transition

        self.v.connect('a'*64)
        rec = self.rec
        rec.enabled = rec.auto_analyze = True
        rec.provider = 'cloud'
        rec.analyze = lambda *_: dict(verdict='승리', summary='테스트')
        path = self.root / 'TFT.log'
        path.write_bytes(transition('Client', 1, 'InGame') + screen('Lobby')
                         + transition('Client', 10, 'EndOfGameInterstitial')
                         + transition('Client', 11, 'EndOfGameSummary'))
        rec.lifecycle = MatchLifecycle(path)
        _, start = rec.lifecycle.poll('12:900', force=True)
        game = MatchCapture(rec.root, '19.2')
        game.manifest['captureSession'] = '12:900/' + start
        frame = Image.new('RGB', (640, 360), 'orange')
        for i in range(34):
            for stamp in (100, 103, 106):
                game.frame(f'{i//7+1}-{i%7+1}', stamp+i*50, frame)
        game.finish(True, True)
        backend = Mock()
        backend.window_session.return_value = '12:900'
        backend.WindowFrames.side_effect = AssertionError('unexpected party capture')

        def return_to_party(reports):
            with path.open('ab') as stream:
                stream.write(transition('Standalone', 16, 'SocialMode'))
            rec.lifecycle.poll('12:900', force=True)
            rec._capture(backend, 1)

        # Insert the real transition between analysis and the first archive write.
        targets = auto_targets(rec.match(game.id))
        self.assertEqual(len(targets), 34)
        with patch('cloud_coach.complete', side_effect=return_to_party) as coach:
            rec._cloud_batch(game.id, targets)
        coach.assert_called_once()
        backend.WindowFrames.assert_not_called()
        # The real worker hands off to the board pass before the first upload.
        self.assertNotIn(game.id, self.db)
        rec.processing=None
        match = rec.match(game.id)
        rec._archive_review(match, {'groups': {str(i): {'bars': [6, 6]} for i in targets},
                                    'evidenceKey': recognition_key(match)})
        self.assertIn(game.id, self.db)
        reopened = self.restart()
        reopened.vault.connect('a'*64)
        restored = reopened.match(game.id)
        self.assertTrue(restored['archived'])
        self.assertEqual(sum(bool(g.get('review')) for g in restored['groups']), 34)
        self.assertEqual(len(reopened.unit_review(game.id)['groups']), 34)
        self.assertFalse(list(self.root.rglob('*.jpg')))

    def test_optional_images_can_not_displace_a_review_at_the_size_limit(self):
        self.v.connect('a'*64)
        m=self.sample()
        key=m['id']
        units={'groups':{'1':{'bars':[6,6]}},'evidenceKey':recognition_key(m)}
        encode=ca.encode
        def size(record,board,catalog,crops):
            return bytes(ca.LIMIT+1) if crops else encode(record,board,catalog,[])
        with patch.object(ca,'encode',side_effect=size) as packed, \
                patch.object(ca,'samples',return_value=[[1,1,'example',0]]):
            self.rec._archive_review(m,units)
        self.assertEqual(packed.call_count,2)
        saved=ca.decode(self.db[key][1],key)
        self.assertEqual(saved['samples'],[])
        self.assertEqual(saved['boards']['groups']['1']['bars'],[6,6])
        self.assertEqual(self.rec.history()['matches'][0]['sampleCount'],0)
        self.assertFalse(list(self.root.iterdir()))

    def test_failure_full_and_expired_never_write_files(self):
        for ex in (ca.StorageError(ca.FULL),OSError(),ca.StorageError(ca.NO_AUTH)):
            self.v.transport=self.transport
            self.v.connect('a'*64)
            self.v.transport=Mock(side_effect=ex)
            self.rec._archive_review(self.sample())
            self.assertTrue(self.v.problem)
            self.assertFalse(self.v.permitted())
            self.assertFalse(list(self.root.iterdir()))
        self.assertFalse(self.v.token)

    def completed(self):
        m=self.sample()
        m['autoPending']=False
        write_json(self.rec.root/m['id']/'match.json',m)
        return m,{'groups':{'1':{'bars':[6,5]}},'evidenceKey':recognition_key(m)}

    def test_outage_merges_finished_boards_without_retry_storm(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        ident=match['id']
        self.v.transport=Mock(side_effect=OSError())
        with patch('cloud_archive.time.monotonic',return_value=100):
            self.rec._archive_review(match)
            self.assertFalse(self.v.snapshot()['pendingBoards'])
            self.rec._archive_review(match,units)
            self.rec._archive_review(match,units)
            self.rec._archive_review(match)
            state=self.rec.status()['vault']
            self.assertEqual(state['pendingUploads'],1)
            self.assertTrue(state['pendingBoards'])
            self.assertEqual(state['retryAfter'],5)
            self.assertNotIn('bars',str(state))
            self.assertTrue(self.rec.review_busy())
            self.assertIn('메모리',self.rec.close_warning())
            self.assertFalse(self.v.permitted())
            backend=Mock()
            self.rec._capture(backend,77)
            backend.WindowFrames.assert_not_called()
            self.assertEqual(self.rec.root.active,ident)
            self.v.retry_if_due()
            self.assertEqual(self.v.transport.call_count,1)
        with patch('cloud_archive.time.monotonic',return_value=105):
            self.v.retry_if_due()
            self.assertEqual(self.v.transport.call_count,2)
            self.assertEqual(self.v.snapshot()['retryAfter'],15)
        self.v.transport=self.transport
        self.v.action({'action':'retry'})
        self.assertFalse(self.rec.review_busy())
        self.assertFalse(self.rec.close_warning())
        self.assertEqual(self.rec.status()['vault']['pendingUploads'],0)
        self.assertTrue(self.rec.history()['matches'][0]['hasBoards'])
        self.assertEqual(ca.decode(self.db[ident][1],ident)['boards']['groups'],units['groups'])
        self.assertFalse(list(self.root.iterdir()))

    def test_failed_board_ack_does_not_mark_older_report_as_complete(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        self.rec._archive_review(match)
        self.assertTrue(self.rec.history()['matches'][0]['savedReview'])
        snapshots=[]
        def lose_ack(path,token,payload,headers):
            snapshots.append(self.v.snapshot())
            self.transport(path,token,payload,headers)
            raise TimeoutError()
        self.v.transport=lose_ack
        self.rec._archive_review(match,units)
        self.assertTrue(snapshots[0]['retrying'])
        row=self.rec.history()['matches'][0]
        self.assertTrue(row['uploadPending'])
        self.assertFalse(row.get('savedReview') or row.get('hasBoards'))
        self.v.transport=self.transport
        self.v.action({'action':'refresh'})
        self.assertEqual(len(self.db),1)
        self.assertFalse(self.v.pending)
        self.assertTrue(self.rec.history()['matches'][0]['hasBoards'])
        self.assertFalse(list(self.root.iterdir()))

    def test_quota_suspends_capture_then_recorder_retries_even_with_tft_closed(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        self.v.transport=Mock(side_effect=ca.StorageError(ca.FULL))
        with patch('cloud_archive.time.monotonic',return_value=20):
            self.rec._archive_review(match,units)
            self.assertEqual(self.v.snapshot()['retryAfter'],300)
        with patch('cloud_archive.time.monotonic',return_value=319):
            self.v.retry_if_due()
            self.assertFalse(self.v.permitted())
            self.assertEqual(self.v.transport.call_count,1)
        self.rec.enabled=False
        self.v.transport=self.transport
        with patch('cloud_archive.time.monotonic',return_value=320), \
                patch.object(self.rec,'_wait',side_effect=lambda _:self.rec.shutdown.set()):
            self.rec._run()
        self.assertFalse(self.v.pending)
        self.assertIn(match['id'],self.db)
        self.assertFalse(list(self.root.iterdir()))

    def test_bad_ack_and_logout_require_explicit_discard(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        self.v.transport=Mock(return_value={'created':True,'available':'yes'})
        self.rec._archive_review(match,units)
        self.assertFalse(self.v.saved)
        self.assertTrue(self.v.pending)
        with self.assertRaises(ValueError):
            self.v.action(dict(action='logout'))
        with self.assertRaises(ValueError):
            self.v.action(dict(action='logout',discardPending=1))
        self.assertEqual(self.v.transport.call_count,1)
        self.v.action(dict(action='logout',discardPending=True))
        self.assertFalse(self.v.pending or self.rec.root.size or self.v.token)
        self.assertFalse(list(self.root.iterdir()))

    def test_quota_retry_probes_without_resending_bytes_while_full(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        self.v.transport=Mock(side_effect=ca.StorageError(ca.FULL))
        self.rec._archive_review(match,units)
        self.v.transport=Mock(return_value={'available':False})
        self.v.action({'action':'retry'})
        self.v.transport.assert_called_once_with('/check','a'*64)
        self.assertTrue(self.v.pending)
        self.assertFalse(self.v.available)
        self.assertFalse(list(self.root.iterdir()))

    def test_invalid_catalog_and_preview_cannot_prevent_review_or_board_upload(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        with patch.object(ca,'dictionary',side_effect=KeyError('missing')), \
                patch.object(ca,'samples',side_effect=ValueError('bad crop')):
            self.rec._archive_review(match,units,{'set':19})
        loaded=ca.decode(self.db[match['id']][1],match['id'])
        self.assertEqual(loaded['samples'],[])
        self.assertEqual(loaded['boards']['groups'],units['groups'])
        self.assertTrue(loaded['record']['groups'][0]['review'])

    def test_dictionary_failure_preserves_board_hints_and_jpeg_on_reopen(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        ident=match['id']
        point=dict(team=1,x=.5,y=.24,suggestions=[dict(id='A',basis='마나·외형')])
        holder=dict(team=1,x=.5,y=.24,items=[dict(id='item',similarity=.92)],
                    comparison=dict(index=2,stage='3-2',sharedItems=1))
        units['groups']['1']['gear']=dict(capture=1,points=[point],holders=[holder])
        jpeg=BytesIO()
        Image.new('RGB',(48,48),'orange').save(jpeg,'JPEG')
        samples=[[1,1,base64.b64encode(jpeg.getvalue()).decode('ascii'),0]]
        with patch.object(ca,'dictionary',side_effect=KeyError('missing')), \
                patch.object(ca,'samples',return_value=samples):
            self.rec._archive_review(match,units,{'set':19})
        self.assertEqual(self.v.rows[ident]['sampleCount'],1)
        other=self.restart()
        other.vault.connect('a'*64)
        self.assertEqual(other.match(ident)['samples'],samples)
        board=other.unit_review(ident)
        self.assertNotIn('dictionary',board)
        self.assertEqual(board['groups'],units['groups'])
        self.assertFalse(list(self.root.iterdir()))

    def test_oversized_third_wearer_keeps_other_previews_and_dictionary(self):
        import zlib
        match=self.three_rounds()
        units=self.boards_for(match,[1,2])
        points=[dict(team=1,x=x,y=.19) for x in (.40,.49,.58)]
        units['groups']['1']['gear'].update(capture=1,points=points)
        units['groups']['2']['gear'].update(capture=1,points=points[:1])
        photos=[]
        for index,ordinal,color in [(1,0,'blue'),(1,1,'green'),(1,2,'orange'),(2,0,'red')]:
            stream=BytesIO()
            Image.new('RGB',(48,48),color).save(stream,'JPEG')
            photos.append([index,1,base64.b64encode(stream.getvalue()).decode('ascii'),ordinal])
        older=photos[:2]+photos[3:]
        catalog={'set':19}
        with patch.object(ca,'dictionary',return_value=catalog):
            base=ca.encode(match,units,catalog,older)
            full=ca.encode(match,units,catalog,photos)
            self.assertLess(len(base),len(full))
            for field,limit in [('LIMIT',len(base)),('DECODE_LIMIT',len(zlib.decompress(base)))]:
                with self.subTest(field=field),patch.object(ca,field,limit),patch.object(ca,'encode',wraps=ca.encode) as pack:
                    raw,count=ca.server_packet(match,units,catalog,photos)
                    self.assertEqual(count,3)
                    self.assertEqual(pack.call_count,2)
                    packet=ca.decode(raw,match['id'])
                    self.assertEqual(packet['samples'],older)
                    self.assertEqual(packet['boards']['dictionary'],catalog)
                    self.assertEqual(packet['boards']['groups'],units['groups'])
            with patch.object(ca,'encode',wraps=ca.encode) as pack:
                self.assertEqual(ca.server_packet(match,units,catalog,photos),(full,4))
                pack.assert_called_once()
            # If even the original pair is too large, keep the dictionary
            # and board before trying any photo-only alternative.
            report=ca.encode(match,units,catalog,[])
            with patch.object(ca,'LIMIT',len(report)),patch.object(ca,'encode',wraps=ca.encode) as pack:
                self.assertEqual(ca.server_packet(match,units,catalog,photos),(report,0))
                self.assertEqual(pack.call_count,3)

    def test_packet_preview_count_is_bounded_before_reporting(self):
        self.v.connect('a'*64)
        match=self.timeline(('3-1','3-2','3-3','3-5','3-6'))
        units=self.boards_for(match,range(1,6))
        photos=[[i,1,'example',n] for i in range(1,6) for n in range(3)]
        raw,count=ca.server_packet(match,units,None,photos)
        self.assertEqual(count,12)
        self.assertCountEqual(ca.decode(raw,match['id'])['samples'],photos[:12])

    def test_packet_size_fallback_tries_each_available_combination_once(self):
        board={'groups':{'1':{'bars':[6,5]}}}
        photos=[[1,1,'sample',0]]
        catalog={'set':19}
        for reference,crops,expected in [
                (catalog,photos,[(True,True),(True,False)]),
                (catalog,photos,[(True,True),(True,False),(False,True)]),
                (catalog,photos,[(True,True),(True,False),(False,True),(False,False)]),
                (None,photos,[(False,True),(False,False)]),
                (catalog,[],[(True,False),(False,False)]),
                (None,[],[(False,False)])]:
            with self.subTest(expected=expected):
                attempts=[]
                def encode(match,units,labels,images):
                    self.assertIs(units,board)
                    attempts.append((bool(labels),bool(images)))
                    return b'fits' if attempts[-1]==expected[-1] else b'too large'
                with patch.object(ca,'LIMIT',4),patch.object(ca,'encode',side_effect=encode):
                    raw,count=ca.server_packet({},board,reference,crops)
                self.assertEqual((raw,count),(b'fits',int(expected[-1][1])))
                self.assertEqual(attempts,expected)

    def test_stale_server_ack_never_unlocks_next_capture(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        self.v.transport=Mock(return_value={'created':1,'available':True})
        self.rec._archive_review(match,units)
        self.assertFalse(self.v.saved or self.v.permitted())
        self.assertTrue(self.v.snapshot()['uploadBlocked'])
        self.assertTrue(self.rec.close_warning())
        self.assertIn(ca.EXPIRED,self.v.problem)

    def test_expired_token_recovery_requires_server_confirmed_owner(self):
        sent=[]
        owners={'a':'1','b':'2','c':'','d':'1'}
        def send(path,token,payload=None,headers=None):
            if path=='/list':
                return dict(rows=[],available=True,vaultBinding=owners[token[0]]*64)
            self.assertEqual(path,'/save')
            if token=='a'*64:
                raise ca.StorageError(ca.NO_AUTH)
            sent.append(token)
            return self.transport(path,'a'*64,payload,headers)
        self.v.transport=send
        self.v.connect('a'*64)
        match,units=self.completed()
        self.rec._archive_review(match,units)
        self.assertFalse(self.v.token or self.rec.root.size or self.rec.matches())
        self.assertTrue(self.v.snapshot()['uploadBlocked'])
        self.assertNotIn('1'*64,str(self.v.snapshot()))
        for other in ('b','c'):
            with self.assertRaises(ca.StorageError):
                self.v.connect(other*64)
            self.v.retry_if_due(force=True)
            self.assertFalse(self.v.token or sent)
        self.v.connect('d'*64)
        self.assertEqual(sent,['d'*64])
        self.assertFalse(self.v.pending)
        self.assertIn(match['id'],self.db)
        self.assertFalse(list(self.root.iterdir()))

    def test_enabling_research_does_not_backfill_the_finished_in_memory_match(self):
        self.v.connect('a'*64)
        before, units = self.completed()
        def transport(path, token, payload=None, headers=None):
            if path == '/participation':
                return {'study':True}
            raise TimeoutError()
        self.v.transport = transport
        self.v.action(dict(action='participation',terms=ca.STUDY,enable=True))
        self.assertFalse(self.v.study_allowed(before['id']))
        with patch.object(self.v,'incident'), patch.object(ca,'dictionary',return_value={}):
            self.rec._archive_review(before,dict(units,_study=[['old']]),{'set':19,'dataVersion':'1'})
            self.assertTrue(self.v.pending.raw)
            self.assertFalse(self.v.pending.study)
            self.v.pending = None
            after, units = self.completed()
            self.assertTrue(self.v.study_allowed(after['id']))
            self.rec._archive_review(after,dict(units,_study=[['new']]),{'set':19,'dataVersion':'1'})
            self.assertIn(b'new',self.v.pending.study)

    def test_pending_upload_cannot_replay_revoked_statistics_or_study(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        code='B'*12
        self.v.account_code=code
        self.v.start_diagnostics(match['id'])
        self.v.study=True
        units['_study']=[['sample']]
        self.v.transport=Mock(side_effect=TimeoutError())
        with patch.object(self.v,'incident'), patch.object(ca,'dictionary',return_value={}):
            self.rec._archive_review(match,units,{'set':19,'dataVersion':'1'})
        self.assertTrue(self.v.pending.diagnostic and self.v.pending.study)
        def send(path,token,payload=None,headers=None):
            if path=='/participation':
                return {'study':False,'accountCode':''}
            self.assertEqual(path,'/save')
            self.assertNotIn('X-Account-Stats',headers)
            self.assertNotIn('sample',str(ca.decode(payload,match['id'])['boards']))
            return self.transport(path,token,payload,headers)
        self.v.transport=send
        for terms in (ca.STUDY,ca.ACCOUNT):
            self.v.action(dict(action='participation',terms=terms,enable=False))
        self.assertFalse(self.v.pending.diagnostic or self.v.pending.study)
        self.v.action({'action':'retry'})
        self.assertFalse(self.v.pending)
        self.assertFalse(list(self.root.iterdir()))

    def test_oversize_does_not_spill_or_spin_and_discard_releases_gate(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        self.v.transport=Mock()
        with patch.object(ca,'encode',return_value=bytes(ca.LIMIT+1)):
            self.rec._archive_review(match,units)
        self.assertTrue(self.v.snapshot()['uploadBlocked'])
        self.assertFalse(self.v.pending.raw)
        self.v.retry_if_due(force=True)
        self.v.transport.assert_not_called()
        with self.assertRaises(ValueError):
            self.v.action({'action':'discard'})
        self.v.action({'action':'discard','confirm':'DISCARD'})
        self.assertFalse(self.v.pending or self.rec.root.size)
        self.assertTrue(self.v.token)
        self.assertFalse(list(self.root.iterdir()))

    def test_next_game_cannot_replace_auto_review_before_worker_or_while_processing(self):
        self.v.connect('a'*64)
        self.rec.auto_analyze=True
        self.rec.provider='builtin'
        match=self.sample(pending=True)
        self.assertFalse(self.rec._start_signal(1,Mock()))
        match['autoPending']=False
        write_json(self.rec.root/match['id']/'match.json',match)
        self.rec.processing=(match['id'],1)
        self.assertFalse(self.rec._start_signal(2,Mock()))
        self.rec.processing=None
        self.rec._unit_resume=[match['id'],recognition_key(match)]
        self.assertFalse(self.rec._start_signal(3,Mock()))
        self.rec._unit_resume=None
        self.assertTrue(self.rec._start_signal(4,Mock()))

    def test_updater_waits_for_unclaimed_review_and_retry_of_report_only(self):
        import desktop
        self.v.connect('a'*64)
        self.rec.auto_analyze=True
        self.rec.provider='builtin'
        match=self.sample(pending=True)
        with patch.object(desktop.game_window,'find_tft_window',return_value=None) as find:
            self.assertTrue(desktop.update_hold(self.rec))
            match['autoPending']=False
            write_json(self.rec.root/match['id']/'match.json',match)
            self.v.transport=Mock(side_effect=TimeoutError())
            self.rec._archive_review(match)
            self.assertTrue(desktop.update_hold(self.rec))
            self.assertFalse(self.v.snapshot()['pendingBoards'])
            find.assert_not_called()
            self.v.transport=self.transport
            self.v.action({'action':'retry'})
            self.assertFalse(desktop.update_hold(self.rec))
            self.assertTrue(self.rec.history()['matches'][0]['savedReview'])
            self.assertFalse(self.rec.history()['matches'][0]['hasBoards'])

    def test_interactive_login_retries_after_browser_callback_finishes(self):
        sent=[]
        def send(path,token='',payload=None,headers=None):
            if path=='/list':
                return dict(rows=[],available=True,vaultBinding='f'*64)
            if path=='/challenge':
                return {}
            if path=='/login':
                return {'token':'b'*64}
            self.assertEqual(path,'/save')
            if token=='a'*64:
                raise ca.StorageError(ca.NO_AUTH)
            self.assertFalse(self.v.busy)
            sent.append(token)
            return self.transport(path,'a'*64,payload,headers)
        self.v.transport=send
        self.v.connect('a'*64)
        match,units=self.completed()
        self.rec._archive_review(match,units)
        def finish(challenge,complete,cancel):
            complete({})
            self.assertTrue(self.v.busy)
            self.assertFalse(sent)
        self.v.busy=True
        with patch('google_login.authenticate',side_effect=finish):
            self.v.login(False)
        self.assertEqual(sent,['b'*64])
        self.assertFalse(self.v.pending)
        self.assertTrue(self.rec.matches()[0]['hasBoards'])
        self.assertFalse(list(self.root.iterdir()))

    def timeline(self,stages):
        game=MatchCapture(self.rec.root,'19.2')
        frame=Image.new('RGB',(640,360),'orange')
        for i,stage in enumerate(stages):
            for t in (100,103,120,136):
                game.frame(stage,t+50*i,frame)
        game.finish(True,True)
        return self.rec.match(game.id)

    def test_automatic_failure_preserves_timing_and_full_analysis_can_replace_it(self):
        self.v.connect('a'*64)
        match=self.timeline(('3-1','3-2'))
        self.rec._archive_review(match)
        self.assertFalse(self.db)
        match['autoPending']=False
        for group in match['groups']:
            group['reviewFailed']=True
        write_json(self.rec.root/match['id']/'match.json',match)
        self.rec._archive_review(match)
        row=self.rec.matches()[0]
        self.assertTrue(row['partialReview'])
        self.assertEqual(row['analysisError'],ca.PARTIAL)
        self.assertEqual(row['analyzed'],0)
        loaded=ca.decode(self.db[match['id']][1],match['id'])['record']
        self.assertTrue(loaded['partialReview'])
        self.assertEqual([g['elapsedSeconds'] for g in loaded['groups']],[0,50])
        self.assertNotIn('captureTimes',str(loaded))
        self.assertFalse(any(g.get('review') for g in loaded['groups']))
        match['groups'][0]['review']={'verdict':'승리','summary':'재분석 성공'}
        self.rec._archive_review(match)
        loaded=ca.decode(self.db[match['id']][1],match['id'])['record']
        self.assertNotIn('partialReview',loaded)
        self.assertEqual(loaded['groups'][0]['review']['summary'],'재분석 성공')
        self.assertEqual(len(self.db),1)
        self.assertFalse(list(self.root.iterdir()))

    def test_unreadable_stages_require_verified_postgame_snapshot_and_no_data_leak(self):
        self.v.connect('a'*64)
        match=self.timeline((None,None,None))
        self.assertFalse(match['autoPending'])
        self.assertGreaterEqual(len(match['groups']),2)
        self.rec._archive_review(match)
        self.assertFalse(self.db)
        write_json(self.rec.root/match['id']/'end-boards.json',[[{'id':'not-to-send'}]])
        self.rec.auto_analyze=False
        self.rec._archive_review(match)
        self.assertFalse(self.db)
        self.rec.auto_analyze=True
        self.rec._snapshots[match['id']]=None
        with patch.object(self.rec,'unit_review',return_value={}):
            self.assertTrue(self.rec._run_unit_task())
        loaded=ca.decode(self.db[match['id']][1],match['id'])
        self.assertTrue(loaded['record']['partialReview'])
        self.assertNotIn('not-to-send',str(loaded))
        self.assertEqual(loaded['samples'],[])
        self.assertFalse(list(self.root.iterdir()))

    def test_no_quota_slot_for_pregame_or_short_unconfirmed_recording(self):
        self.v.connect('a'*64)
        for stages in (('1-1','1-2'),('2-1',),('2-1','4-2'),(None,None)):
            match=self.timeline(stages)
            match['autoPending']=False
            self.rec._archive_review(match)
            self.assertFalse(self.db)
            self.assertFalse(self.v.pending)

    def test_concurrent_retry_and_auto_save_share_one_ack_and_status_never_waits(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        self.v.transport=Mock(side_effect=OSError())
        self.rec._archive_review(match,units)
        entered=threading.Event()
        release=threading.Event()
        def send(*args,**kwargs):
            entered.set()
            release.wait(3)
            return self.transport(*args,**kwargs)
        self.v.transport=Mock(side_effect=send)
        manual=threading.Thread(target=self.v.action,args=({'action':'retry'},))
        auto=threading.Thread(target=self.v.retry_if_due,kwargs={'force':True})
        manual.start()
        try:
            self.assertTrue(entered.wait(2))
            auto.start()
            self.assertTrue(self.rec.status()['vault']['retrying'])
            self.assertTrue(self.rec.close_warning())
            self.assertTrue(self.rec.matches()[0]['uploadPending'])
        finally:
            release.set()
            manual.join(3)
            if auto.ident is not None:
                auto.join(3)
        self.assertFalse(manual.is_alive() or auto.is_alive())
        self.assertEqual(self.v.transport.call_count,1)
        self.assertFalse(self.v.pending)
        self.assertIn(match['id'],self.db)

    def test_first_401_only_after_every_round_and_board_pass(self):
        self.v.connect('a'*64)
        match=self.timeline(('3-1','3-2','3-3'))
        rec=self.rec
        rec.provider='builtin'
        rec.auto_analyze=True
        sent=[]
        def expired(path,token,payload,headers):
            self.assertEqual(path,'/save')
            sent.append(ca.decode(payload,match['id']))
            raise ca.StorageError(ca.NO_AUTH)
        def boards(_rec,identifier,_data,_snapshot):
            finished=rec.match(identifier)
            self.assertFalse(sent or finished['autoPending'])
            self.assertTrue(all(g['review'] for g in finished['groups']))
            return {'groups':{str(g['index']):{'bars':[4,5]} for g in finished['groups']},
                    'evidenceKey':recognition_key(finished)}
        self.v.transport=expired
        with patch.object(rec,'_prepare_group',return_value=({'summary':'완료'},['first'])) as analyze, \
                patch('catalog.load',return_value={}),patch('unit_evidence.cached',side_effect=boards) as detect, \
                patch.object(rec.analysis_wake,'wait',side_effect=lambda _:rec.shutdown.set()):
            rec._review_queue()
        self.assertEqual(analyze.call_count,3)
        self.assertEqual(detect.call_count,1)
        self.assertEqual(len(sent),1)
        self.assertFalse(self.v.token or rec.root.size)
        self.assertTrue(self.v.pending.boards)
        self.assertEqual(len(sent[0]['boards']['groups']),3)
        self.assertTrue(all(g['review'] for g in sent[0]['record']['groups']))
        self.assertEqual(ca.decode(self.v.pending.raw,match['id']),sent[0])
        self.assertFalse(list(self.root.iterdir()))

    def test_round_coaching_source_survives_upload_retry_and_reconnect(self):
        import app
        import cloud_coach
        self.v.connect('a'*64)
        self.rec.provider='cloud'
        self.rec.auto_analyze=True
        self.rec.analyze=lambda payload,key:app.analyze_review(
            payload,key,recorded=True,cloud=payload['cloud'],local=payload['local'],builtin=payload['builtin'])
        ident=self.timeline(('3-1','3-2','3-3','3-4','3-5'))['id']
        bars=([(350,110),(410,180)],[(260,50),(300,55)])
        # Mixed reports must retain their own source, independent of the
        # provider configured on the next client. 3-4 is not an AI pick.
        with patch('board_cues.markers',return_value=bars), \
                patch('app.catalog_for',return_value=None),patch('gear_evidence.inspect',return_value=None), \
                patch('app.request_review') as paid,patch('local_ai.generate') as local, \
                patch.object(cloud_coach,'predict',side_effect=[
                    TimeoutError('private transport error'),(['A','B'],1)]) as predict:
            self.rec._review_saved(ident,1,'',provider='builtin')
            self.rec._cloud_batch(ident,[2])
            self.rec._cloud_batch(ident,[3,4,5])
        self.assertEqual([len(call.args[0]) for call in predict.call_args_list],[1,2])
        paid.assert_not_called()
        local.assert_not_called()
        self.rec.processing=None
        current=self.rec.match(ident)
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(current,self.boards_for(current,[1,2,3,5]))
        self.assertTrue(self.v.pending)
        packet=self.v.pending.raw
        self.v.transport=self.transport
        self.v.action({'action':'retry'})
        self.assertEqual(self.db[ident][1],packet)
        other=self.restart()
        other.vault.connect('a'*64)
        summary=other.vault.rows[ident]
        for key in ('analysisProvider','analysisModel','builtin','coachFocus','_coach'):
            self.assertNotIn(key,summary)
        status,detail=self.detail(other,ident)
        self.assertEqual(status,200)
        self.assertTrue(detail['archived'])
        expected=[
            ('local',True,'배치 규칙',False),
            ('local',True,'배치 규칙 · 온라인 코칭 이용 불가',False),
            ('cloud',False,'Llama 3.1 8B',False),
            ('cloud',False,'화면 확인만 수행',False),
            ('cloud',False,'Llama 3.1 8B',True),
        ]
        for record in (ca.decode(packet,ident)['record'],detail):
            reports=[g['review'] for g in record['groups']]
            self.assertEqual([(r['analysisProvider'],r['builtin'],r['analysisModel'],r.get('coachFocus',False))
                              for r in reports],expected)
            self.assertTrue(reports[1]['factors'] and reports[1]['adjustments'])
            self.assertFalse(reports[3]['factors'] or reports[3]['adjustments'])
            self.assertNotIn('_coach',str(record))
            self.assertNotIn('private transport error',str(record))
        self.assertFalse(list(self.root.iterdir()))

    def test_online_outage_preserves_auto_reviews_gear_and_selected_frames_after_restart(self):
        import app
        import cloud_coach
        self.v.connect('a'*64)
        self.rec.provider='cloud'
        self.rec.auto_analyze=True
        self.rec.analyze=lambda payload,key:app.analyze_review(
            payload,key,recorded=True,cloud=payload['cloud'],local=payload['local'],builtin=payload['builtin'])
        bars=([(350,110),(410,180)],[(260,50),(300,55)])
        for failure in (RuntimeError('private details'),TimeoutError(),ValueError()):
            match=self.timeline(('3-1','3-2','3-3'))
            ident=match['id']
            match['groups'][2]['compactShopFrames']=match['groups'][2]['frames']
            write_json(self.rec.root/ident/'match.json',match)
            with patch('board_cues.markers',return_value=bars), \
                    patch('app.request_review') as paid,patch('local_ai.generate') as local, \
                    patch.object(cloud_coach,'predict',side_effect=failure) as request:
                self.rec._cloud_batch(ident,[1,2,3])
            request.assert_called_once()
            paid.assert_not_called()
            local.assert_not_called()
            self.rec.processing=None
            current=self.rec.match(ident)
            self.assertEqual(self.rec.provider,'cloud')
            self.assertFalse(current['autoPending'] or current['analysisError'])
            self.assertNotIn('_coach',str(current))
            self.assertNotIn('private details',str(current))
            for g in current['groups'][:2]:
                report=g['review']
                self.assertEqual(report['analysisProvider'],'local')
                self.assertIn('온라인 코칭 이용 불가',report['analysisModel'])
                self.assertTrue(report['builtin'] and report['adjustments'])
                self.assertFalse(report.get('coachFocus'))
                number=report['factors'][0]['captureNumber']
                self.assertEqual(report['perspectives'][number-1]['view'],'내 실제 교전')
            held=current['groups'][2]['review']
            self.assertTrue(held['viewBlocked'])
            self.assertFalse(held['factors'] or held['adjustments'])
            self.rec._archive_review(current,self.boards_for(current,[1,2]))
            other=self.restart()
            other.vault.connect('a'*64)
            reopened=other.match(ident)
            self.assertEqual(len([g for g in reopened['groups'] if g['review']]),3)
            self.assertEqual(set(other.unit_review(ident)['groups']),{'1','2'})
            self.assertFalse(list(self.root.iterdir()))

    def test_completed_boards_reach_server_even_when_optional_ram_cache_cannot_fit(self):
        import json
        import catalog
        import unit_evidence
        data=json.loads(catalog.BUNDLED.read_bytes())
        self.v.connect('a'*64)
        for free in (4000,0):
            with self.subTest(remaining=free):
                m,units=self.completed()
                ident=m['id']
                data['patchAtSync']=m['patch']
                root=self.rec.root
                folder=root/ident
                root.limit=root.size
                (folder/'occupied').store(b'x'*(4*1024*1024-free))
                result=dict(units,version=data['dataVersion'],
                            groups={'1':dict(bars=[4,6],gear={'capture':1},
                                             traits=[{'id':'test','count':3}]*950)})
                self.rec._unit_resume=[ident,recognition_key(m)]
                with patch.object(catalog,'load',return_value=data), \
                        patch.object(unit_evidence,'result_boards',return_value=[]), \
                        patch.object(unit_evidence,'analyze',return_value=result) as run:
                    self.assertTrue(self.rec._run_unit_task())
                    self.assertEqual(run.call_count,1)
                self.assertEqual((folder/'postgame-units.json').exists(),bool(free))
                self.assertLessEqual(root.size,root.limit+4*1024*1024)
                self.assertEqual(ca.decode(self.db[ident][1],ident)['boards']['groups'],result['groups'])
                self.assertFalse(self.rec.review_busy())
                self.assertFalse(list(self.root.iterdir()))
                root.limit=160*1024*1024

    def test_missing_or_failed_board_pass_still_saves_all_reports(self):
        self.v.connect('a'*64)
        for error in (None,ValueError('no model')):
            match,units=self.completed()
            self.rec._unit_resume=[match['id'],units['evidenceKey']]
            with patch.object(self.rec,'unit_review',return_value={},side_effect=error):
                self.assertTrue(self.rec._run_unit_task())
            loaded=ca.decode(self.db[match['id']][1],match['id'])
            self.assertTrue(loaded['record']['groups'][0]['review'])
            self.assertFalse(loaded['boards'])
            self.assertFalse(self.rec.review_busy())

    def test_manual_and_ui_reads_do_not_send_half_analyzed_records(self):
        self.v.connect('a'*64)
        m=self.timeline(('3-1','3-2'))
        self.rec.queue_builtin(m['id'])
        self.assertFalse(self.rec.match(m['id'])['autoPending'])
        m['autoPending']=False
        m['groups'][0]['review']={'summary':'첫 라운드만 완료'}
        self.v.transport=Mock(side_effect=ca.StorageError(ca.NO_AUTH))
        self.rec._archive_review(m,{'groups':{'1':{}},'evidenceKey':recognition_key(m)})
        self.v.transport.assert_not_called()
        self.assertTrue(self.rec.root.size)

    def test_401_on_lookup_or_probe_cannot_erase_live_or_unclaimed_frames(self):
        self.v.connect('a'*64)
        match=self.sample(pending=True)
        old='c'*32
        self.v.rows[old]=dict(id=old,expires=time.time()+60)
        self.v.transport=Mock(side_effect=ca.StorageError(ca.NO_AUTH))
        self.v.last_check=-100
        for active in (True,False):
            self.rec.active=active
            self.assertFalse(self.v.permitted())
            self.assertIsNone(self.v.load(old))
            for op in ('logout','delete','refresh'):
                with self.assertRaises(ValueError):
                    self.v.action({'action':op,'confirm':'DELETE'})
            self.assertEqual(self.rec.root.active,match['id'])
            self.assertTrue(self.rec.root.size)
        self.v.transport.assert_not_called()

    def test_oversized_promotion_keeps_prior_retryable_packet(self):
        self.v.connect('a'*64)
        m,units=self.completed()
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(m)
        prior=self.v.pending
        with patch.object(ca,'encode',return_value=bytes(ca.LIMIT+1)):
            self.rec._archive_review(m,units)
        self.assertIs(self.v.pending,prior)
        self.assertTrue(prior.raw)
        self.assertFalse(prior.blocked)
        self.assertFalse(prior.boards)
        self.v.transport=self.transport
        self.v.action({'action':'retry'})
        self.assertEqual(self.db[m['id']][1],prior.raw)
        self.assertFalse(self.v.pending)

    def test_first_oversized_board_preserves_report_only(self):
        self.v.connect('a'*64)
        m,units=self.completed()
        encode=ca.encode
        def oversized(match,board,catalog,crops):
            return bytes(ca.LIMIT+1) if board else encode(match,board,catalog,crops)
        with patch.object(ca,'encode',side_effect=oversized):
            self.rec._archive_review(m,units)
        restored=ca.decode(self.db[m['id']][1],m['id'])
        self.assertTrue(restored['record']['groups'][0]['review'])
        self.assertFalse(restored['boards'] or self.v.pending)
        self.assertTrue(self.v.rows[m['id']]['boardUnavailable'])

    def test_tight_packet_keeps_enemy_holder_proofs_before_report_only_fallback(self):
        import zlib
        match=self.three_rounds()
        ident=match['id']
        units=self.boards_for(match,[1,2,3])
        for idx,row in units['groups'].items():
            row['gear']=dict(capture=1,holders=[
                dict(team=1,unitId='unit'+str(n),x=round(.3+.021*n,3),y=.16,
                     unitSource='교전 간 외형·장비 대조',openingMana=n,
                     items=[dict(id='item'+str((i+n)%7),similarity=.91) for i in range(2)],
                     comparison=dict(index=int(idx),capture=1,sharedItems=2))
                for n in range(10)])
        # Use a reduced byte limit so this fixture exercises real zlib
        # compression without allocating a full match of artificial data.
        ordinary=ca.encode(match,units,None,[])
        tight=len(zlib.compress(zlib.decompress(ordinary),6))
        self.assertLess(tight,len(ordinary))
        with patch.object(ca,'LIMIT',tight),patch.object(ca,'samples',return_value=[]):
            self.rec._archive_review(match,units)
            self.assertLessEqual(len(self.db[ident][1]),tight)
            other=self.restart()
            other.vault.connect('a'*64)
            self.assertEqual(other.vault.load(ident,boards=True)['groups'],units['groups'])
            self.assertFalse(other.vault.rows[ident].get('boardUnavailable'))
        self.assertFalse(list(self.root.iterdir()))

    def test_reopening_oversized_board_does_not_reupload_or_block_next_match(self):
        self.v.connect('a'*64)
        m,units=self.completed()
        encode=ca.encode
        def oversized(match,board,catalog,crops):
            if board and board['groups']['1']['bars']==[6,5]:
                return bytes(ca.LIMIT+1)
            return encode(match,board,catalog,crops)
        self.v.transport=Mock(wraps=self.transport)
        with patch('unit_evidence.cached',return_value=units),patch('catalog.load',return_value={}), \
                patch.object(ca,'encode',side_effect=oversized) as pack:
            self.rec.unit_review(m['id'])
            initial=pack.call_count
            self.assertTrue(self.v.rows[m['id']]['boardUnavailable'])
            self.v.transport.side_effect=TimeoutError()
            for _ in range(3):
                self.rec.unit_review(m['id'])
            self.assertEqual(self.v.transport.call_count,1)
            self.assertEqual(pack.call_count,initial)
            self.assertTrue(self.v.permitted())
            self.assertFalse(self.v.pending)
            # Same evidence, a new compact board pass can still upgrade the report.
            self.v.transport.side_effect=None
            units['groups']['1']['bars']=[6,4]
            self.rec.unit_review(m['id'])
            self.assertEqual(self.v.transport.call_count,2)
            self.assertTrue(self.v.rows[m['id']]['hasBoards'])
            self.assertNotIn('boardUnavailable',self.v.rows[m['id']])

    def test_oversized_duplicate_during_outage_keeps_original_retry_deadline(self):
        self.v.connect('a'*64)
        m,units=self.completed()
        encode=ca.encode
        def oversized(match,board,catalog,crops):
            if board:
                raise ca.StorageError(ca.TOO_LARGE)
            return encode(match,board,catalog,crops)
        self.v.transport=Mock(side_effect=TimeoutError())
        with patch.object(ca,'encode',side_effect=oversized) as pack:
            self.rec._archive_review(m,units)
            original=self.v.pending
            deadline=original.retry_at
            self.rec._archive_review(m,dict(units,_study=['excluded']))
            self.assertIs(original,self.v.pending)
            self.assertEqual(original.retry_at,deadline)
            self.assertEqual(self.v.transport.call_count,1)
            self.v.transport=self.transport
            self.v.action({'action':'retry'})
            self.rec._archive_review(m,units)
            self.assertEqual(pack.call_count,2)
        self.assertTrue(self.v.rows[m['id']]['boardUnavailable'])
        self.assertTrue(self.v.permitted())
        self.assertFalse(self.v.pending)
        self.v.reset()
        self.assertFalse(self.v.omitted_digest)

    def test_unsuccessful_reanalysis_cannot_replace_saved_board_with_report(self):
        self.v.connect('a'*64)
        m,units=self.completed()
        self.rec._archive_review(m,units)
        old=self.db[m['id']]
        m['groups'][0]['review']['analysisProvider']='builtin'
        write_json(self.rec.root/m['id']/'match.json',m)
        revised=dict(units,evidenceKey=recognition_key(m),groups={'1':{'bars':[7,6]}})
        self.assertNotEqual(revised['evidenceKey'],units['evidenceKey'])
        self.v.transport=Mock(wraps=self.transport)
        self.rec._archive_review(m)
        encode=ca.encode
        def oversized(match,board,catalog,crops):
            return bytes(ca.LIMIT+1) if board else encode(match,board,catalog,crops)
        with patch.object(ca,'encode',side_effect=oversized):
            self.rec._archive_review(m,revised)
        self.assertEqual(self.v.transport.call_count,0)
        self.assertEqual(self.db[m['id']],old)
        self.assertFalse(self.v.pending)
        self.assertTrue(self.v.permitted())
        row=self.rec.matches()[0]
        self.assertTrue(row['previousReview'])
        self.assertFalse(row.get('savedReview'))
        self.rec._archive_review(m,revised)
        self.assertEqual(self.v.transport.call_count,1)
        self.assertTrue(self.rec.matches()[0]['hasBoards'])
        self.assertNotIn('previousReview',self.rec.matches()[0])
        self.assertEqual(ca.decode(self.db[m['id']][1],m['id'])['boards']['groups'],revised['groups'])

    def three_rounds(self):
        self.v.connect('a'*64)
        match=self.timeline(('3-1','3-2','3-3'))
        match['autoPending']=False
        for g in match['groups']:
            g['review']=dict(verdict='승리',analysisProvider='local')
        write_json(self.rec.root/match['id']/'match.json',match)
        return match

    def boards_for(self,match,indices):
        return dict(evidenceKey=recognition_key(match),
                    groups={str(i):dict(bars=[i,5],gear={'holders':[{'items':[{'id':'bow'}]}]})
                            for i in indices})

    def check_remote_board_refresh(self,initial):
        match=self.three_rounds()
        ident=match['id']
        self.rec._archive_review(match,self.boards_for(match,initial) if initial else None)
        reader=self.restart()
        v=reader.vault
        v.connect('a'*64)
        before=v.snapshot()
        previous=reader.history()['matches'][0]
        self.assertEqual(set(reader.unit_review(ident)['groups']),set(map(str,initial)))
        created=self.db[ident][0]['created']
        self.rec._archive_review(match,self.boards_for(match,[1,2]))
        # The service keeps the original expiry when promoting a saved packet.
        self.db[ident][0]['created']=created
        v.transport=Mock(wraps=self.transport)
        v.action({'action':'refresh'})
        latest=reader.history()['matches'][0]
        self.assertTrue(latest['hasBoards'])
        if initial:
            self.assertEqual(previous,latest)
        else:
            self.assertFalse(previous['hasBoards'])
        for _ in range(10):
            self.assertTrue(reader.match(ident,detail=True)['archived'])
            self.assertEqual(set(reader.unit_review(ident)['groups']),{'1','2'})
        self.assertEqual([c.args[0] for c in v.transport.call_args_list],['/list','/load'])
        self.assertEqual(v.snapshot()['viewSession'],before['viewSession'])
        self.assertEqual((before['listRevision'],v.snapshot()['listRevision']),(1,2))
        self.assertNotIn('listRevision',str(v.transport.call_args_list))
        self.assertNotIn('listRevision',str(v.cached))
        self.assertNotIn('listRevision',latest)

    def test_refresh_reloads_report_promoted_to_boards_on_another_client(self):
        self.check_remote_board_refresh([])

    def test_refresh_reloads_more_boards_with_identical_listing(self):
        self.check_remote_board_refresh([1])

    def alternate_packets(self):
        match=self.three_rounds()
        group=match['groups'][0]
        frames=['opening','opening-alt','opening-late']
        group.update(frames=frames,reviewFrames=frames,frameTimes=dict(zip(frames,[1,2,3])))
        group['review'].update(factors=[dict(captureNumber=1)],
                               perspectives=[dict(number=n,view='내 실제 교전') for n in (1,2,3)])
        write_json(self.rec.root/match['id']/'match.json',match)
        def rack(team,x,*ids):
            return dict(team=team,x=x,y=.3,unitId='champ',items=[dict(id=i,similarity=.91) for i in ids])
        def row(capture):
            holders=[rack(0,.3,'rod','cloak'),rack(1,.6,'bow','sword')]
            if capture==2:
                holders.append(rack(1,.7,'vest'))
            return dict(index=1,stage='3-1',bars=[5,5],gear=dict(capture=capture,holders=holders))
        old=self.boards_for(match,[1])
        old['groups']['1']=dict(row(2),recoveredFrom=1)
        new=self.boards_for(match,[1,2])
        new['groups']['1']=row(1)
        return match,old,new

    def test_extra_round_cannot_drop_saved_alternate_rack(self):
        match,old,new=self.alternate_packets()
        self.rec._archive_review(match,old)
        saved=self.db[match['id']]
        self.rec._archive_review(match,new)
        self.assertEqual(saved,self.db[match['id']])
        self.assertEqual(self.v.problem,ca.KEPT_BOARDS)
        new['groups']['1']=old['groups']['1']
        self.rec._archive_review(match,new)
        self.assertEqual(self.v._receipt.slots,{'1','2'})

    def check_primary_rack_promotion(self,pending):
        match,_,new=self.alternate_packets()
        old=deepcopy(dict(new,groups={'1':new['groups']['1']}))
        self.v.transport=Mock(side_effect=TimeoutError() if pending else self.transport)
        self.rec._archive_review(match,old)
        queued=self.v.pending
        retry_at=queued.retry_at if queued else None
        for case in ('missing','name','icon','late','unrelated','invalid','confirmed'):
            with self.subTest(case=case):
                broken=deepcopy(new)
                gear=broken['groups']['1']['gear']
                enemy=gear['holders'][-1]
                if case=='missing':
                    gear['holders'].pop()
                elif case=='name':
                    enemy.pop('unitId')
                elif case=='icon':
                    enemy['items'].pop()
                elif case=='late':
                    enemy['items'][1]['later']=True
                elif case=='unrelated':
                    enemy['items'][0]['capture']=2
                elif case=='invalid':
                    gear['capture']=99
                else:
                    enemy['gearConfirmed']=True
                self.rec._archive_review(match,broken)
                self.assertEqual(self.v.transport.call_count,1)
                if pending:
                    self.assertIs(self.v.pending,queued)
                    self.assertEqual(queued.retry_at,retry_at)
                else:
                    self.assertEqual(self.v.problem,ca.KEPT_BOARDS)
        self.v.transport=self.transport
        if pending:
            self.v.action({'action':'retry'})
        reader=self.restart()
        reader.vault.connect('a'*64)
        self.assertEqual(reader.unit_review(match['id'])['groups'],old['groups'])
        # A later pass that restores all the evidence can add the new round.
        self.rec._archive_review(match,new)
        reader=self.restart()
        reader.vault.connect('a'*64)
        self.assertEqual(reader.unit_review(match['id'])['groups'],new['groups'])

    def test_new_round_does_not_erase_saved_primary_equipment(self):
        self.check_primary_rack_promotion(False)

    def test_new_round_does_not_erase_queued_primary_equipment(self):
        self.check_primary_rack_promotion(True)

    def check_displaced_equipment(self,pending):
        import unit_evidence
        match,_,full=self.alternate_packets()
        gear=full['groups']['1']['gear']
        first=gear['holders'][-1]
        first['items']=[dict(id='bow',similarity=.91),dict(id='bow',similarity=.9)]
        gear['holders'].append(dict(first,x=.7,unitId='other',items=[dict(id='vest',similarity=.86)]))
        old=deepcopy(dict(full,groups={'1':full['groups']['1']}))
        self.v.transport=Mock(side_effect=TimeoutError() if pending else self.transport)
        self.rec._archive_review(match,old)
        before=self.v.pending
        for case in ('move-copy','change-copy','swap'):
            broken=deepcopy(full)
            left,right=broken['groups']['1']['gear']['holders'][1:]
            if case=='move-copy':
                right['items'].append(left['items'].pop())
            elif case=='change-copy':
                left['items'][1]['id']='sword'
            else:
                left['items'][0],right['items'][0]=right['items'][0],left['items'][0]
            with self.subTest(case=case):
                self.rec._archive_review(match,broken)
                self.assertEqual(self.v.transport.call_count,1)
                self.assertIs(self.v.pending,before)
                if pending:
                    self.assertEqual(ca.decode(before.raw,match['id'])['boards']['groups'],old['groups'])
                else:
                    self.assertEqual(self.v._receipt.slots,{'1'})
            with self.subTest(cache=case):
                self.assertFalse(unit_evidence._keeps_openings(match,old,broken))
        # Order, refreshed similarity, and a genuine additional item must not
        # invalidate the unchanged observations or block a later full retry.
        first['items'].insert(0,dict(id='sword',similarity=.93))
        first['items'][1]['similarity']=.83
        gear['holders'].reverse()
        self.assertTrue(unit_evidence._keeps_openings(match,old,full))
        self.v.transport=self.transport
        self.rec._archive_review(match,full)
        if pending:
            self.v.action({'action':'retry'})
        reader=self.restart()
        reader.vault.connect('a'*64)
        self.assertEqual(reader.unit_review(match['id'])['groups'],full['groups'])

    def test_more_rounds_cannot_mask_displaced_saved_equipment(self):
        self.check_displaced_equipment(False)

    def test_more_rounds_cannot_mask_displaced_pending_equipment(self):
        self.check_displaced_equipment(True)

    def test_same_rounds_can_restore_missing_gear_without_replaying_a_study(self):
        match,_,full=self.alternate_packets()
        ident=match['id']
        full['_study']=[['sample']]
        self.v.study=True
        self.v.transport=Mock(wraps=self.transport)
        catalog={'set':19,'dataVersion':'1'}
        def save(units):
            self.rec._archive_review(match,units,catalog)
            self.rec._archive_review(match,deepcopy(units),catalog)
        with patch.object(ca,'dictionary',return_value={}), patch.object(ca,'samples',return_value=[]) as crops:
            missing=deepcopy(full)
            missing['groups']['1']['gear']['holders'].pop()
            save(missing)
            partial=deepcopy(full)
            rack=partial['groups']['1']['gear']['holders'][-1]
            rack.pop('unitId')
            icon=rack['items'].pop()
            save(partial)
            rack['items'].append(icon)
            save(partial)
            save(full)
            save(missing)
        self.assertEqual([c.args[0] for c in self.v.transport.call_args_list],
                         ['/save','/study','/save','/save','/save'])
        self.assertEqual(crops.call_count,4)
        reader=self.restart()
        reader.vault.connect('a'*64)
        self.assertEqual(reader.unit_review(ident)['groups'],full['groups'])

    def test_same_round_gain_must_preserve_prior_details_and_item_multiplicity(self):
        match,_,old=self.alternate_packets()
        gear=old['groups']['1']['gear']
        gear['holders'][-1]['items']=[dict(id='bow',similarity=.92)]*2
        self.rec._archive_review(match,old)
        self.v.transport=Mock(wraps=self.transport)
        for change in ('name','item','position','ally','other','manual','late','tooMany','duplicate'):
            with self.subTest(change=change):
                updated=deepcopy(old)
                holders=updated['groups']['1']['gear']['holders']
                enemy=holders[-1]
                enemy['items'].append(dict(id='vest',similarity=.9))
                if change=='name':
                    enemy['unitId']='substitute'
                elif change=='item':
                    enemy['items'][1]=dict(id='sword',similarity=.9)
                elif change=='position':
                    enemy['x']+=.03
                elif change=='ally':
                    holders[0]['items'].pop()
                elif change=='other':
                    updated['groups']['2']['bars']=[0,0]
                elif change=='manual':
                    enemy['manualName']=True
                elif change=='late':
                    enemy['items'][-1]['later']=True
                elif change=='tooMany':
                    enemy['items'].append(dict(id='cloak',similarity=.93))
                else:
                    holders.append(deepcopy(enemy))
                self.rec._archive_review(match,updated)
        self.v.transport.assert_not_called()
        gear['holders'][-1]['items'].append(dict(id='vest',similarity=.9))
        self.rec._archive_review(match,old)
        self.v.transport.assert_called_once()

    def test_repair_does_not_overwrite_a_manual_rack(self):
        match,_,new=self.alternate_packets()
        old=deepcopy(new)
        old['groups']['1']['gear']['holders'][-1]['manualGear']=True
        self.rec._archive_review(match,old)
        self.v.transport=Mock(wraps=self.transport)
        self.rec._archive_review(match,new)
        self.v.transport.assert_not_called()

    def check_gear_repair_after_lost_ack(self,fail_retry=False):
        match,_,new=self.alternate_packets()
        ident=match['id']
        missing=deepcopy(new)
        missing['groups']['1']['gear']['holders'].pop()
        partial=deepcopy(new)
        partial['groups']['1']['gear']['holders'][-1]['items'].pop()
        def lost(*args,**kwargs):
            self.transport(*args,**kwargs)
            raise TimeoutError()
        self.v.transport=Mock(side_effect=lost)
        self.rec._archive_review(match,missing)
        deadline=self.v.pending.retry_at
        for candidate in (partial,new,missing,partial):
            self.rec._archive_review(match,candidate)
            self.assertEqual(self.v.pending.retry_at,deadline)
        self.v.transport.assert_called_once()
        if fail_retry:
            # The earlier save succeeded without its acknowledgement.
            # The next two attempts fail before the server sees them.
            self.v.transport=Mock(side_effect=TimeoutError())
            for _ in range(2):
                self.v.action({'action':'retry'})
            self.assertEqual(self.v.transport.call_count,2)
        self.v.transport=Mock(wraps=self.transport)
        self.v.action({'action':'refresh'})
        self.assertIsNone(self.v.pending)
        self.assertEqual([x.args[0] for x in self.v.transport.call_args_list],['/list','/load','/save'])
        reader=self.restart()
        reader.vault.connect('a'*64)
        self.assertEqual(reader.unit_review(ident)['groups'],new['groups'])

    def test_successive_gear_repairs_after_lost_ack_validate_last_sent_packet(self):
        self.check_gear_repair_after_lost_ack()

    def test_repeated_timeouts_do_not_hide_a_previously_delivered_board(self):
        self.check_gear_repair_after_lost_ack(fail_retry=True)

    def test_unsent_intermediate_board_never_authorizes_a_remote_overwrite(self):
        match,_,new=self.alternate_packets()
        ident=match['id']
        missing=deepcopy(new)
        missing['groups']['1']['gear']['holders'].pop()
        partial=deepcopy(new)
        partial['groups']['1']['gear']['holders'][-1]['items'].pop()
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(match,missing)
        self.rec._archive_review(match,partial)
        unsent=self.v.pending.raw
        self.rec._archive_review(match,new)
        self.v.transport.assert_called_once()
        # Another instance saved exactly the intermediate candidate.
        other=self.restart()
        other.vault.connect('a'*64)
        other.root.begin(ident)
        other._archive_review(match,partial)
        self.assertEqual(self.db[ident][1],unsent)
        self.v.transport=Mock(wraps=self.transport)
        self.v.action({'action':'refresh'})
        self.assertEqual([c.args[0] for c in self.v.transport.call_args_list],['/list','/load'])
        self.assertTrue(self.v.pending.blocked)
        self.assertEqual(self.v.problem,ca.BOARD_CONFLICT)
        self.assertEqual(self.db[ident][1],unsent)

    def test_gear_repair_respects_quota_and_checks_before_retry(self):
        match,_,full=self.alternate_packets()
        missing=deepcopy(full)
        missing['groups']['1']['gear']['holders'].pop()
        self.v.transport=Mock(side_effect=ca.StorageError(ca.FULL))
        self.rec._archive_review(match,missing)
        deadline=self.v.pending.retry_at
        self.rec._archive_review(match,full)
        self.assertEqual(self.v.pending.retry_at,deadline)
        self.assertTrue(self.v.pending.quota_wait)
        self.v.transport.assert_called_once()
        self.v.transport=Mock(return_value={'available':False})
        self.v.action({'action':'retry'})
        self.v.transport.assert_called_once_with('/check','a'*64)
        self.assertEqual(ca.decode(self.v.pending.raw,match['id'])['boards']['groups'],full['groups'])

    def test_reopening_identical_gear_never_rechecks_frames_hashes_or_crops(self):
        match,_,full=self.alternate_packets()
        self.rec._archive_review(match,full)
        self.v.transport=Mock(wraps=self.transport)
        with patch.object(ca,'_opening_racks') as openings, patch.object(ca,'_repair_proof') as proof, \
                patch.object(ca,'samples') as samples:
            self.rec._archive_review(match,deepcopy(full))
        for call in (openings,proof,samples,self.v.transport):
            call.assert_not_called()

    def test_richer_item_strip_cannot_overwrite_a_newer_pending_review(self):
        match,_,full=self.alternate_packets()
        missing=deepcopy(full)
        missing['groups']['1']['gear']['holders'].pop()
        self.rec._archive_review(match,missing)
        corrected=deepcopy(match)
        corrected['groups'][0]['review']['perspectives'][1]['view']='정찰'
        newer=dict(missing,evidenceKey=recognition_key(corrected))
        self.assertNotEqual(newer['evidenceKey'],full['evidenceKey'])
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(corrected,newer)
        pending=self.v.pending
        self.assertEqual(pending.key,newer['evidenceKey'])
        self.rec._archive_review(match,full)
        self.assertIs(self.v.pending,pending)
        self.v.transport.assert_called_once()

    def test_second_pass_can_correct_a_primary_from_a_different_view(self):
        match,_,new=self.alternate_packets()
        old=deepcopy(dict(new,groups={'1':new['groups']['1']}))
        old['groups']['1']['gear']['capture']=3
        match['groups'][0]['review']['perspectives'][2]['view']='정찰'
        old['evidenceKey']=new['evidenceKey']=recognition_key(match)
        self.rec._archive_review(match,old)
        self.assertEqual(self.v._receipt.slots,{'1'})
        new['groups']['1']['gear']['holders'].pop()
        self.rec._archive_review(match,new)
        self.assertEqual(self.v._receipt.slots,{'1','2'})

    def test_extra_round_cannot_drop_pending_alternate_rack(self):
        match,old,new=self.alternate_packets()
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(match,old)
        pending=self.v.pending
        self.assertTrue(pending.raw)
        self.rec._archive_review(match,new)
        self.assertIs(self.v.pending,pending)
        self.v.transport.assert_called_once()
        self.v.transport=self.transport
        self.v.action({'action':'retry'})
        self.assertEqual(self.db[match['id']][1],pending.raw)
        self.rec._archive_review(match,new)
        self.assertEqual(self.db[match['id']][1],pending.raw)

    def test_invalid_replacement_capture_cannot_hide_saved_alternate_on_restart(self):
        match,old,new=self.alternate_packets()
        self.rec._archive_review(match,old)
        # Same labels and gear counts, but the retry refers to the wrong opening.
        new['groups']['1']=dict(old['groups']['1'],recoveredFrom=3)
        self.rec._archive_review(match,new)
        reader=self.restart()
        reader.vault.connect('a'*64)
        self.assertEqual(reader.unit_review(match['id'])['groups'],old['groups'])
        new['groups']['1']=old['groups']['1']
        self.rec._archive_review(match,new)
        self.assertEqual(self.v._receipt.slots,{'1','2'})

    def test_extra_round_cannot_hide_pending_primary_on_retry(self):
        match,_,new=self.alternate_packets()
        old=dict(new,groups={'1':new['groups']['1']})
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(match,old)
        new['groups']['1']=dict(old['groups']['1'],stage='3-3')
        self.rec._archive_review(match,new)
        self.v.transport=self.transport
        self.v.action({'action':'retry'})
        reader=self.restart()
        reader.vault.connect('a'*64)
        self.assertEqual(reader.unit_review(match['id'])['groups'],old['groups'])

    def check_repaired_same_slots(self,pending):
        match,old,new=self.alternate_packets()
        new['groups']['1']=old['groups']['1']
        broken=dict(new,groups={**new['groups'],'1':dict(old['groups']['1'],recoveredFrom=3)})
        self.v.transport=Mock(side_effect=TimeoutError() if pending else self.transport)
        self.rec._archive_review(match,broken)
        self.rec._archive_review(match,new)
        self.rec._archive_review(match,new)
        self.assertEqual(self.v.transport.call_count,1 if pending else 2)
        if pending:
            self.v.transport=self.transport
            self.v.action({'action':'retry'})
        reader=self.restart()
        reader.vault.connect('a'*64)
        self.assertEqual(reader.unit_review(match['id'])['groups'],new['groups'])

    def test_correct_link_can_repair_saved_board_without_an_extra_round(self):
        self.check_repaired_same_slots(False)

    def test_correct_link_can_repair_pending_board_without_resetting_backoff(self):
        self.check_repaired_same_slots(True)

    def test_equal_rack_count_cannot_mask_lost_wearer_or_item(self):
        match,old,new=self.alternate_packets()
        self.rec._archive_review(match,old)
        self.v.transport=Mock(wraps=self.transport)
        holders=new['groups']['1']['gear']['holders']
        holders.append(dict(team=1,x=.7,y=.3,items=[dict(id='vest',similarity=.91)]))
        self.rec._archive_review(match,new)
        holders[-1]['unitId']='champ'
        for changes in ({'fromResult':True},{'recovered':True},{'similarity':.65}):
            holders[-1]['items']=[dict({'id':'vest','similarity':.91},**changes)]
            self.rec._archive_review(match,new)
        self.v.transport.assert_not_called()

    def test_alternate_rack_does_not_protect_uncertain_items_or_changed_view(self):
        match,old,new=self.alternate_packets()
        old['groups']['1']['gear']['holders'][-1]['items'][0]['recovered']=True
        self.rec._archive_review(match,old)
        self.rec._archive_review(match,new)
        self.assertEqual(self.v._receipt.slots,{'1','2'})
        old['groups']['1']['gear']['holders'][-1]['items'][0].pop('recovered')
        old['groups'].update(self.boards_for(match,[2,3])['groups'])
        self.rec._archive_review(match,old)
        match['groups'][0]['review']['perspectives'][1]['view']='정찰'
        new['evidenceKey']=recognition_key(match)
        self.assertNotEqual(old['evidenceKey'],new['evidenceKey'])
        new['groups'].update(self.boards_for(match,[3])['groups'])
        self.rec._archive_review(match,new)
        self.assertEqual(self.v.units_saved,(match['id'],new['evidenceKey']))

    def test_failed_refresh_keeps_authorized_cache_and_revision_only_until_signout(self):
        self.assertNotIn('listRevision',self.v.snapshot())
        rec,ident=self.remote_record()
        v=rec.vault
        saved=rec.match(ident)
        cache=v.cached
        before=v.snapshot()
        for reply in (TimeoutError(),dict(available=True,rows=[{'info':'!'}])):
            v.transport=Mock(side_effect=[reply])
            v.action({'action':'refresh'})
            self.assertIs(v.cached,cache)
            self.assertEqual(rec.match(ident),saved)
            self.assertEqual(v.snapshot()['listRevision'],before['listRevision'])
            self.assertEqual(v.snapshot()['viewSession'],before['viewSession'])
            v.transport.assert_called_once()
        v.transport=Mock(side_effect=ca.StorageError(ca.NO_AUTH))
        v.action({'action':'refresh'})
        self.assertNotIn('listRevision',v.snapshot())
        self.assertNotIn('viewSession',v.snapshot())
        self.assertIsNone(v.cached)
        self.assertIsNone(rec.match(ident))
        v.transport=Mock(return_value=dict(available=True,rows=[]))
        v.connect('b'*64)
        self.assertNotEqual(v.snapshot()['viewSession'],before['viewSession'])
        self.assertEqual(v.snapshot()['listRevision'],before['listRevision']+1)
        self.assertIsNone(rec.match(ident))

    def test_reanalysis_cannot_trade_saved_rounds_for_new_boards(self):
        match=self.three_rounds()
        ident=match['id']
        original=self.boards_for(match,[1,2])
        self.rec._archive_review(match,original)
        saved=self.db[ident]
        match['groups'][2]['review']['analysisProvider']='cloud'
        write_json(self.rec.root/ident/'match.json',match)
        self.v.transport=Mock(wraps=self.transport)
        for indices in ([1],[1,3],[2,3]):
            self.rec._archive_review(match,self.boards_for(match,indices))
            self.assertEqual(self.db[ident],saved)
            self.assertFalse(self.v.pending)
            self.assertTrue(self.v.permitted())
            self.assertTrue(self.rec.matches()[0]['previousReview'])
        self.v.transport.assert_not_called()
        self.assertEqual(self.v.problem,ca.KEPT_BOARDS)
        full=self.boards_for(match,[1,2,3])
        self.rec._archive_review(match,full)
        self.assertEqual(ca.decode(self.db[ident][1],ident)['boards']['groups'],full['groups'])
        self.assertEqual([c.args[0] for c in self.v.transport.call_args_list],['/save'])
        self.assertFalse(self.v.problem)

    def test_reanalysis_preserves_pending_rounds_and_retry_backoff(self):
        match=self.three_rounds()
        ident=match['id']
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(match,self.boards_for(match,[1,2]))
        old=self.v.pending
        deadline=old.retry_at
        match['groups'][2]['review']['analysisProvider']='cloud'
        self.rec._archive_review(match,self.boards_for(match,[1,3]))
        self.assertIs(self.v.pending,old)
        self.assertEqual(old.retry_at,deadline)
        self.assertEqual(self.v.transport.call_count,1)
        self.v.transport=self.transport
        self.v.action({'action':'retry'})
        self.assertEqual(self.db[ident][1],old.raw)

    def test_same_evidence_can_fill_missing_rounds_but_cannot_swap_or_resend_them(self):
        match=self.three_rounds()
        self.v.transport=Mock(wraps=self.transport)
        for indices in ([1,2],[1,3],[1,2],[1,2,3],[1,2,3]):
            self.rec._archive_review(match,self.boards_for(match,indices))
        self.assertEqual([c.args[0] for c in self.v.transport.call_args_list],['/save','/save'])
        ident=match['id']
        self.assertEqual(set(ca.decode(self.db[ident][1],ident)['boards']['groups']),{'1','2','3'})

    def test_refresh_rejects_different_boards_even_with_same_evidence_and_counts(self):
        match=self.three_rounds()
        ident=match['id']
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(match,self.boards_for(match,[1,3]))
        old=self.v.pending
        other=self.restart()
        other.vault.connect('a'*64)
        other.root.begin(ident)
        other._archive_review(match,self.boards_for(match,[1,2]))
        saved=self.db[ident]
        self.v.transport=Mock(wraps=self.transport)
        self.v.action({'action':'refresh'})
        self.assertEqual(self.db[ident],saved)
        self.assertIs(self.v.pending,old)
        self.assertTrue(old.blocked)
        self.assertFalse(self.v.permitted())
        self.assertEqual([c.args[0] for c in self.v.transport.call_args_list],['/list','/load'])

    def test_refresh_allows_reanalysis_of_last_acknowledged_server_copy(self):
        match=self.three_rounds()
        ident=match['id']
        self.rec._archive_review(match,self.boards_for(match,[1,2]))
        self.v.transport=Mock(side_effect=TimeoutError())
        match['groups'][2]['review']['analysisProvider']='cloud'
        self.rec._archive_review(match,self.boards_for(match,[1,2,3]))
        newer=self.v.pending.raw
        self.v.transport=self.transport
        self.v.action({'action':'refresh'})
        self.assertEqual(self.db[ident][1],newer)
        self.assertFalse(self.v.pending)

    def test_lost_ack_of_pending_board_allows_its_complete_replacement(self):
        match=self.three_rounds()
        ident=match['id']
        def lose_ack(*args,**kwargs):
            self.transport(*args,**kwargs)
            raise TimeoutError()
        self.v.transport=lose_ack
        self.rec._archive_review(match,self.boards_for(match,[1,2]))
        first=self.v.pending
        self.rec._archive_review(match,self.boards_for(match,[1,2,3]))
        second=self.v.pending
        self.assertIsNot(first,second)
        self.assertEqual(second.retry_at,first.retry_at)
        self.assertEqual(self.db[ident][1],first.raw)
        self.v.transport=self.transport
        self.v.action({'action':'refresh'})
        self.assertEqual(self.db[ident][1],second.raw)
        self.assertFalse(self.v.pending)
        self.v.action({'action':'logout'})
        self.assertIsNone(self.v._receipt)

    def test_refresh_read_failure_cannot_overwrite_or_discard_waiting_boards(self):
        match=self.three_rounds()
        ident=match['id']
        self.rec._archive_review(match,self.boards_for(match,[1,2]))
        saved=self.db[ident]
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(match,self.boards_for(match,[1,2,3]))
        waiting=self.v.pending
        def interrupted(path,*args,**kwargs):
            if path=='/load':
                raise TimeoutError()
            self.assertEqual(path,'/list')
            return self.transport(path,*args,**kwargs)
        self.v.transport=interrupted
        self.v.action({'action':'refresh'})
        self.assertEqual(self.db[ident],saved)
        self.assertIs(self.v.pending,waiting)
        self.assertFalse(waiting.blocked)
        self.assertTrue(self.rec.close_warning())
        self.v.transport=self.transport
        self.v.action({'action':'retry'})
        self.assertEqual(self.db[ident][1],waiting.raw)
        self.assertFalse(self.v.pending)

    def test_board_waiting_for_retry_survives_changed_report_only(self):
        self.v.connect('a'*64)
        m,units=self.completed()
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(m,units)
        original=self.v.pending
        m['groups'][0]['review']['analysisProvider']='builtin'
        self.rec._archive_review(m)
        self.assertIs(original,self.v.pending)
        self.assertTrue(self.v.pending.boards)
        self.v.transport=self.transport
        self.v.action({'action':'retry'})
        self.assertEqual(ca.decode(self.db[m['id']][1],m['id'])['boards']['groups'],units['groups'])

    def test_refresh_checks_complete_server_board_before_report_retry(self):
        self.v.connect('a'*64)
        m,units=self.completed()
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(m)
        other=self.restart()
        other.vault.connect('a'*64)
        other.root.begin(m['id'])
        other._archive_review(m,units)
        original=self.db[m['id']]
        self.v.transport=Mock(wraps=self.transport)
        self.v.action({'action':'refresh'})
        self.assertEqual(self.db[m['id']],original)
        self.assertEqual([c.args[0] for c in self.v.transport.call_args_list],['/list'])
        self.assertFalse(self.v.pending)
        self.assertTrue(self.v.permitted())
        self.assertTrue(self.rec.matches()[0]['hasBoards'])

    def test_refresh_protects_more_complete_server_review_from_old_board_retry(self):
        self.v.connect('a'*64)
        m=self.timeline(('3-1','3-2'))
        m['autoPending']=False
        m['groups'][0]['review']=dict(verdict='승리',analysisProvider='builtin')
        write_json(self.rec.root/m['id']/'match.json',m)
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(m,dict(evidenceKey=recognition_key(m),groups={'1':{'bars':[3,4]}}))
        original=self.v.pending
        self.assertTrue(original.boards)
        other=self.restart()
        other.vault.connect('a'*64)
        other.root.begin(m['id'])
        m['groups'][1]['review']=dict(verdict='패배',analysisProvider='builtin')
        other._archive_review(m,dict(evidenceKey=recognition_key(m),
                                     groups={'1':{'bars':[3,4]},'2':{'bars':[4,5]}}))
        saved=self.db[m['id']]
        self.v.transport=self.transport
        self.v.action({'action':'refresh'})
        self.assertEqual(self.db[m['id']][1],saved[1])
        self.assertIs(self.v.pending,original)
        self.assertTrue(original.blocked)
        self.assertFalse(self.v.permitted())

    def test_refresh_never_silently_discards_conflicting_pending_report(self):
        self.v.connect('a'*64)
        m,units=self.completed()
        self.v.transport=Mock(side_effect=TimeoutError())
        self.rec._archive_review(m)
        original=self.v.pending
        other=self.restart()
        other.vault.connect('a'*64)
        other.root.begin(m['id'])
        m['groups'][0]['review']['analysisProvider']='builtin'
        other._archive_review(m,dict(units,evidenceKey=recognition_key(m)))
        saved=self.db[m['id']]
        self.v.transport=self.transport
        self.v.action({'action':'refresh'})
        self.assertEqual(self.db[m['id']],saved)
        self.assertIs(self.v.pending,original)
        self.assertTrue(original.blocked)
        self.assertFalse(self.v.permitted())
        self.assertTrue(self.rec.close_warning())

    def test_quick_start_requires_explicit_choice_and_fresh_defaults(self):
        choice=dict(action='login',terms=ca.TERMS,agree=True,remember=True,quickStart='personal-v1',autoLaunch=True)
        start=Mock()
        self.assertTrue(self.v.snapshot()['quickStart'])
        for invalid in [dict(agree=False),dict(remember=False),dict(autoLaunch='yes'),dict(quickStart='old')]:
            with self.assertRaises(ValueError):
                self.v.action({**choice,**invalid},startup=start)
        with self.assertRaises(ValueError):
            self.v.action(choice)
        self.rec.configure(False,False,'')
        self.assertFalse(self.v.snapshot()['quickStart'])
        with self.assertRaises(ValueError):
            self.v.action(choice,startup=start)
        self.assertFalse(self.rec.enabled)
        self.creds.save.assert_not_called()
        start.configure.assert_not_called()

    def test_startup_offline_then_recovers_without_reopening_or_signing_in(self):
        self.creds.load.return_value='a'*64
        self.v.transport=Mock(side_effect=[TimeoutError(),dict(rows=[],available=True)])
        with patch.object(ca,'RETRY_DELAYS',(0,)), patch('google_login.authenticate') as browser:
            self.v.restore()
        self.assertTrue(self.v.permitted())
        self.assertEqual(self.v.transport.call_count,2)
        self.assertEqual(self.creds.load.call_count,2)
        self.creds.remove.assert_not_called()
        self.creds.save.assert_not_called()
        browser.assert_not_called()
        self.assertFalse(self.v.problem or list(self.root.iterdir()))

    def test_startup_backoff_rechecks_credentials_and_stops_if_removed(self):
        self.creds.load.side_effect=['a'*64]*6+['']
        self.v.transport=Mock(side_effect=TimeoutError())
        delays=[]
        def wait(delay):
            self.assertFalse(self.v.token or self.v.permitted())
            self.assertNotIn('a'*64,str(self.v.snapshot()))
            self.assertNotIn('a'*64,self.v.problem)
            self.assertFalse(self.rec.review_busy())
            delays.append(delay)
            return False
        with patch.object(self.v.restore_stop,'wait',side_effect=wait):
            self.v.restore()
        self.assertEqual(delays,[5,15,60,180,300,300])
        self.assertEqual(self.v.transport.call_count,6)
        self.assertFalse(self.v.token or self.v.problem or self.v.restoring)
        self.creds.remove.assert_not_called()

    def test_startup_retries_transient_statuses_only(self):
        self.creds.load.return_value='a'*64
        self.v.transport=ca.exchange
        with patch.object(ca,'HTTPSConnection') as network, \
                patch.object(self.v.restore_stop,'wait',return_value=False) as delay:
            http=network.return_value
            http.getresponse.side_effect=[Mock(status=x) for x in (408,429,503,403)]
            self.v.restore()
            self.assertEqual(http.request.call_count,4)
            self.assertEqual([entry.args[0] for entry in delay.call_args_list],[5,15,60])
            self.assertFalse(self.v.token or self.v.restoring)
            self.creds.remove.assert_not_called()

    def test_startup_no_retry_when_server_refuses_storage_or_credentials_unavailable(self):
        self.creds.load.side_effect=['a'*64,OSError('credential store unavailable')]
        self.v.transport=ca.exchange
        with patch.object(ca,'HTTPSConnection') as network, \
                patch.object(self.v.restore_stop,'wait',side_effect=AssertionError('unexpected retry')):
            network.return_value.getresponse.return_value=Mock(status=507)
            self.v.restore()
            self.assertEqual(self.v.problem,ca.FULL)
            self.v.restore()
            self.assertFalse(self.v.permitted())
            self.assertEqual(network.return_value.request.call_count,1)
            self.creds.remove.assert_not_called()

    def test_startup_no_loop_after_auth_rejection_or_malformed_response(self):
        self.creds.load.return_value='a'*64
        for reply in (ca.StorageError(ca.NO_AUTH),dict(available=True),{'rows':[],'available':'yes'}):
            self.creds.remove.reset_mock()
            self.v.transport=Mock(side_effect=[reply])
            with patch.object(self.v.restore_stop,'wait',side_effect=AssertionError('unexpected retry')):
                self.v.restore()
            self.assertFalse(self.v.token or self.v.restoring)
            self.assertTrue(self.v.problem)
            self.v.transport.assert_called_once_with('/list','a'*64)
            self.assertEqual(self.creds.remove.called,isinstance(reply,ca.StorageError))

    def test_startup_backoff_wakes_on_capture_service_shutdown(self):
        self.creds.load.return_value='a'*64
        self.v.transport=Mock(side_effect=TimeoutError())
        entered=threading.Event()
        original=self.v.restore_stop.wait
        def wait(delay):
            entered.set()
            return original(delay)
        with patch.object(self.v.restore_stop,'wait',side_effect=wait):
            thread=threading.Thread(target=self.v.restore,daemon=True)
            thread.start()
            try:
                self.assertTrue(entered.wait(2))
            finally:
                self.rec.stop()
                thread.join(2)
        self.assertFalse(thread.is_alive() or self.v.token)
        self.v.transport.assert_called_once_with('/list','a'*64)

    def test_late_startup_response_cannot_override_cancel_logout_or_new_login(self):
        for op in ('cancel','logout','login'):
            with self.subTest(op=op):
                rec=self.restart()
                v=rec.vault
                self.creds.reset_mock()
                self.creds.load.return_value='a'*64
                entered,release=threading.Event(),threading.Event()
                def send(path,token='',payload=None,headers=None):
                    if path=='/challenge':
                        return {}
                    if path=='/login':
                        return {'token':'b'*64}
                    self.assertEqual(path,'/list')
                    if token=='a'*64:
                        entered.set()
                        release.wait(3)
                        if op=='login':
                            raise ca.StorageError(ca.NO_AUTH)
                        return dict(rows=[],available=True,study=True,studyTerms=ca.STUDY)
                    return dict(rows=[],available=True)
                v.transport=send
                worker=threading.Thread(target=v.restore,daemon=True)
                worker.start()
                try:
                    self.assertTrue(entered.wait(2))
                    acquired=v.mutex.acquire(blocking=False)
                    self.assertTrue(acquired)
                    if acquired:
                        v.mutex.release()
                    self.assertFalse(v.permitted() or rec.status()['vault']['connected'])
                    if op=='login':
                        with patch.object(ca.threading,'Thread'):
                            v.action(dict(action='login',terms=ca.TERMS,agree=True,remember=True))
                        with patch('google_login.authenticate',side_effect=lambda _c,finish,_s:finish({})):
                            v.login(True)
                    else:
                        v.action(dict(action=op))
                finally:
                    release.set()
                    worker.join(2)
                self.assertFalse(worker.is_alive() or v.restoring or v.study)
                self.assertEqual(v.token,'b'*64 if op=='login' else '')
                self.assertEqual(self.creds.remove.call_count,0 if op=='cancel' else 1)
                if op=='login':
                    self.creds.save.assert_called_once_with('b'*64)
                self.assertFalse(v.problem or list(self.root.iterdir()))

    def test_restore_notice_is_not_permission_and_cannot_cross_accounts(self):
        v=self.v
        seen=set()
        def transport(path,token,payload=None):
            if path=='/list':
                return dict(rows=[],available=True,study=True,studyTerms=ca.STUDY,
                            pendingNotice=None if token in seen else ca.NOTICE)
            self.assertEqual(path,'/participation')
            if payload==dict(seen=ca.NOTICE):
                seen.add(token)
                return payload
            self.assertEqual(payload,dict(accept=[ca.BETA]))
            return dict(accepted=payload['accept'])
        v.transport=transport
        self.creds.load.return_value='a'*64
        with patch('google_login.authenticate') as auth:
            v.restore()
            auth.assert_not_called()
        handle=v.snapshot()['optionNotice']
        self.assertTrue(handle)
        save=dict(action='notice-accept',id=handle,optIns=[ca.BETA])
        with self.assertRaises(ValueError):
            v.action(save)
        v.action(dict(action='notice-seen',id=handle))
        self.assertTrue(v.study)
        self.assertFalse(v.snapshot()['optionNotice'] or self.rec.beta.since)
        for invalid in [[],['old'],[ca.BETA,ca.BETA],True]:
            with self.assertRaises(ValueError):
                v.action(dict(save,optIns=invalid))
        v.action(save)
        self.assertTrue(self.rec.beta.since and v.study)
        v.reset()
        v.restore()
        self.assertFalse(v.snapshot()['optionNotice'])
        v.connect('b'*64)
        self.assertTrue(v.snapshot()['optionNotice'])
        with self.assertRaises(ValueError):
            v.action(save)
        self.assertFalse(self.rec.beta.since)

    def test_interactive_login_never_repeats_choices_and_failed_notice_is_retryable(self):
        v=self.v
        v.transport=Mock(return_value=dict(rows=[],available=True,pendingNotice=ca.NOTICE))
        v.connect('a'*64,interactive=True)
        self.assertFalse(v.snapshot()['optionNotice'])
        v.connect('b'*64)
        handle=v.snapshot()['optionNotice']
        v.transport.side_effect=OSError()
        with self.assertRaises(ca.StorageError):
            v.action(dict(action='notice-seen',id=handle))
        self.assertEqual(v.snapshot()['optionNotice'],handle)
        self.assertTrue(v.available)
        self.assertFalse(self.rec.beta.since or v.study)

    def test_scoped_opt_ins_survive_same_account_only(self):
        self.rec.beta_path.write_text('{"betaV1":1}')
        rec=self.restart()
        v=rec.vault
        self.assertFalse(rec.beta.since)
        primary='a'*64
        opted=set()
        def send(path,token,payload=None,headers=None):
            if path=='/list':
                return dict(rows=[],available=True,study=token==primary and ca.STUDY in opted,
                            studyTerms=ca.STUDY,beta=token==primary and ca.BETA in opted,betaTerms=ca.BETA)
            self.assertEqual(path,'/participation')
            self.assertEqual(token,primary)
            if 'accept' in payload:
                opted.update(payload['accept'])
                return dict(accepted=payload['accept'])
            self.assertEqual(payload,dict(enable=False,terms=ca.BETA))
            opted.discard(ca.BETA)
            return dict(beta=False)
        v.transport=send
        v.connect(primary,[ca.STUDY,ca.BETA])
        self.assertTrue(v.study and rec.beta.since)
        v.reset()
        self.assertFalse(rec.beta.since)
        v.connect('b'*64)
        self.assertFalse(v.study or rec.beta.since)
        v.connect(primary)
        self.assertTrue(v.study and rec.beta.since)
        rec.beta_consent(False)
        v.connect(primary)
        self.assertTrue(v.study)
        self.assertFalse(rec.beta.since)

    def test_opt_in_failure_keeps_review_and_rejects_ambiguous_inputs(self):
        v=self.v
        for invalid in ('all',True,None,['old'],[ca.STUDY,ca.STUDY],[ca.BETA,{}]):
            with self.assertRaises(ValueError):
                v.action(dict(action='login',agree=True,terms=ca.TERMS,optIns=invalid))
        def send(path,token,payload=None,headers=None):
            if path=='/list':
                return dict(rows=[],available=True,study=True,studyTerms='old',beta=True,betaTerms='old')
            raise OSError()
        v.transport=send
        v.connect('a'*64,[ca.STUDY,ca.BETA])
        self.assertTrue(v.available)
        self.assertFalse(v.study or self.rec.beta.since)
        self.assertIn('선택 동의',v.setup_notice)
        v.reset()
        v.cancel.set()
        with self.assertRaises(ca.StorageError):
            v.connect('b'*64,[ca.BETA])
        self.assertFalse(v.token or self.rec.beta.since)

    def test_login_failure_never_registers_startup_or_sends_study(self):
        start=Mock()
        start.status.return_value=False
        def finish(challenge,done,cancel):
            done({})
        def server(path,*args,**kwargs):
            return {'/challenge':{},'/login':{'token':'a'*64},'/list':{'rows':[],'available':True}}[path]
        self.v.transport=server
        with patch('google_login.authenticate',side_effect=finish):
            self.v.cancel.set()
            self.v.login(True,start)
            self.creds.save.assert_not_called()
            self.assertFalse(self.v.token)
            self.v.cancel.clear()
            self.creds.save.side_effect=OSError()
            self.v.login(True,start)
            self.assertTrue(self.v.token)
            self.assertIn('로그인 유지',self.v.setup_notice)
            start.configure.assert_not_called()
            self.v.reset()
            self.creds.save.side_effect=None
            start.configure.side_effect=OSError()
            self.v.login(True,start)
            self.assertIn('자동 실행',self.v.setup_notice)
            self.assertTrue(self.v.available)
            self.assertFalse(self.v.study)

    def test_research_requires_distinct_opt_in_and_failure_preserves_archive(self):
        self.v.connect('a'*64)
        self.assertFalse(self.v.study)
        calls=[]
        def send(path,token,payload=None,headers=None):
            calls.append(path)
            if path=='/participation':
                return {'study':payload['enable']}
            if path=='/study':
                raise OSError()
            return self.transport(path,token,payload,headers)
        self.v.transport=send
        with self.assertRaises(ValueError):
            self.v.action(dict(action='participation',terms=ca.TERMS,enable=True))
        self.v.action(dict(action='participation',terms=ca.STUDY,enable=True))
        self.assertTrue(self.v.study)
        m=self.sample()
        units={'groups':{},'evidenceKey':recognition_key(m),'_study':[['dummy']]}
        with patch('cloud_archive.dictionary',return_value={}):
            self.rec._archive_review(m,units,{'dataVersion':'1.2.3','set':19})
        self.assertEqual(calls[-2:],['/save','/study'])
        self.assertNotIn('dummy',str(ca.decode(self.db[m['id']][1],m['id'])))
        self.assertFalse(self.v.problem)
        self.assertTrue(self.v.study_message)
        self.v.action(dict(action='participation',terms=ca.STUDY,enable=False))
        self.assertFalse(self.v.study)

    def test_diagnostics_share_counts_only_for_new_captures(self):
        import json
        v=self.v
        code='12345678ABCD'
        sent=[]
        def transport(path,token,payload=None,headers=None):
            if path=='/list':
                return dict(rows=[],available=True,study=True,studyTerms=ca.STUDY,
                            beta=True,betaTerms=ca.BETA,accountPrompt=True,accountTerms=ca.ACCOUNT)
            if path=='/participation':
                if 'seen' in payload:
                    self.assertEqual(payload,dict(seen=ca.NOTICE2))
                    return payload
                if 'accept' in payload:
                    self.assertEqual(payload['accept'],[ca.ACCOUNT])
                    return dict(accepted=[ca.ACCOUNT],accountCode=code)
                self.assertEqual(payload,dict(enable=False,terms=ca.ACCOUNT))
                return dict(accountCode='')
            if path=='/save':
                sent.append(headers)
                return dict(created=int(time.time()*1000),available=True,shared=True)
            return self.transport(path,token,payload,headers)
        v.transport=transport
        v.connect('a'*64)
        handle=v.snapshot()['optionNotice']
        self.assertTrue(handle and v.only_account)
        v.action(dict(action='notice-seen',id=handle))
        m=self.sample()
        v.start_diagnostics(m['id'])
        self.assertFalse(v.account_header(m,None))
        v.action(dict(action='notice-accept',id=handle,optIns=[ca.ACCOUNT]))
        self.assertEqual(v.snapshot()['accountCode'],code)
        self.assertFalse(v.account_header(m,None))
        v.start_diagnostics(m['id'])
        group=m['groups'][0]
        self.rec._archive_review(m)
        self.assertEqual(len(sent),1)
        report=json.loads(base64.b64decode(sent[0]['X-Account-Stats']))
        self.assertEqual(report[:3],[code,'19.2',False])
        self.assertNotIn('forbidden',str(report))
        self.assertNotIn(m['id'],str(report))
        row=dict(stage=group['stage'],bars=[2,3],gear=dict(aspect=1.7,holders=[
            dict(team=0,unitId='secret',x=.2,y=.2,items=['sword'])],
            points=[dict(x=.2,y=.2,team=0)]))
        # Incomplete points or a missing capture cannot establish a link.
        packet=v.account_header(m,{'groups':{str(group['index']):row}})
        self.assertEqual(json.loads(base64.b64decode(packet))[3][2][1],[0]*9)
        row['gear'].update(capture=1,points=[dict(x=x,y=.2,team=0) for x in (.2,.4)]+
                           [dict(x=x,y=.3,team=1) for x in (.2,.4,.6)])
        packet=v.account_header(m,{'groups':{str(group['index']):row}})
        report=json.loads(base64.b64decode(packet))
        self.assertEqual(report[2],True)
        self.assertEqual(report[3][2][1],[1,2,1,1,1,3,0,0,0])
        self.assertNotIn('secret',str(report))
        v.action(dict(action='participation',terms=ca.ACCOUNT,enable=False))
        self.assertFalse(v.account_code or v.account_header(m,None))
        self.assertTrue(v.study and self.rec.beta.since)

    def test_prioritize_two_missing_wearers_without_extra_frame_or_losing_allied_wearer(self):
        points=[dict(x=.40,y=.15,team=1),dict(x=.51,y=.16,team=1),dict(x=.61,y=.41,team=0)]
        gear=dict(capture=1,aspect=2,points=points,holders=[
            dict(point,items=[dict(id='bow')]) for point in points])
        gear['holders'][2]['unitId']='known'
        group=dict(index=1,stage='3-2',review=dict(perspectives=[
            dict(number=n,view='내 실제 교전',visibleStage='3-2') for n in (1,2)]),
            frames=['opening','opening-alt'],reviewFrames=['opening','opening-alt'],
            frameTimes={'opening':2,'opening-alt':4})
        def plan():
            result=ca.crop_plan(dict(groups=[group]),dict(groups={'1':dict(gear=gear)}),lambda:False)
            self.assertEqual(len(result),1)
            return [choice[2] for choice in result[0][-1]]
        self.assertEqual(plan(),[0,1])
        for flag in [dict(later=True),dict(capture=2),dict(opening=False)]:
            points[0].update(flag)
            self.assertEqual(plan(),[1,2])
            points[0].pop(next(iter(flag)))
        del gear['holders'][2]['unitId']
        self.assertEqual(plan(),[0,2])

    def test_three_unidentified_rivals_can_use_a_known_allies_preview_slot(self):
        import json,zlib
        self.v.connect('a'*64)
        m=self.sample()
        enemy=[dict(x=x,y=.19,team=1) for x in (.40,.49,.58)]
        ally=dict(x=.54,y=.43,team=0)
        def row(points):
            return dict(gear=dict(capture=1,aspect=2,points=points,holders=[
                dict(p,items=[dict(id='bow')]) for p in points]))
        m['groups']=[dict(deepcopy(m['groups'][0]),index=i,stage='3-'+str(i)) for i in (1,2)]
        a,b=row(enemy),row([enemy[0],ally])
        b['gear']['holders'][1]['unitId']='known'
        units=dict(groups={'1':a,'2':b})
        def plan():
            with patch('recordings.combat_slot',return_value='opening'),patch('unit_evidence.verified_opening',return_value=True):
                return [[v[2] for v in entry[-1]] for entry in ca.crop_plan(m,units,lambda:False)]
        self.assertEqual(plan(),[[0,1,2],[0]])
        crops=[[1,1,'/9j/AAAA',i] for i in range(3)]+[[2,1,'/9j/BBBB',0]]
        encoded=ca.encode(m,units,None,crops)
        legacy=json.loads(zlib.decompress(encoded))['samples']
        self.assertEqual(legacy,crops[:2]+crops[-1:])
        self.assertCountEqual(ca.decode(encoded,m['id'])['samples'],crops)
        del b['gear']['holders'][1]['unitId']
        self.assertEqual(plan(),[[0,1],[0,1]])
        b['gear']['holders'][1]['unitId']='known'
        enemy[2]['bannerOverlap']=True
        self.assertEqual(plan(),[[0,1],[0,1]])

    def test_preview_ranks_fixed_items_ahead_of_glove_rolls_and_uncertain_icons(self):
        points=[dict(team=1,x=x,y=.19) for x in (.4,.48,.57)]
        gear=dict(capture=1,aspect=2,points=points,holders=[
            dict(points[0],items=[dict(id='bow'),dict(id='DA_ThiefsGloves'),dict(id='vest')]),
            dict(points[1],items=[dict(id='rod'),dict(id='tear',recovered=True),dict(id='vest',fromResult=True)]),
            dict(points[2],items=[dict(id='bow'),dict(id='bow')])])
        self.assertEqual(ca._crop_target(gear,{},1)[1],2)

    def test_frame_mismatched_icons_do_not_take_a_real_wearers_preview_slot(self):
        points=[dict(team=1,x=x,y=.19) for x in (.4,.48,.57)]
        first=dict(points[0],items=[dict(id='bow',capture=2),dict(id='vest',later=True)])
        gear=dict(capture=1,aspect=2,points=points,holders=[
            first,dict(points[1],items=[dict(id='rod',capture=1)])])
        self.assertEqual(ca._crop_target(gear,{},1)[1],1)
        first['items']=[dict(id='sword'),dict(id='vest'),dict(id='DA_ThiefsGlovesRadiant',frame='last')]
        self.assertEqual(ca._crop_target(gear,{},1)[1],1)
        first['items'].pop()
        self.assertEqual(ca._crop_target(gear,{},1)[1],0)

    def test_small_crops_only_for_eligible_views(self):
        self.v.connect('a'*64)
        m=self.sample()
        gear={'capture':1,'points':[{'x':.5,'y':.21,'team':1},{'x':.99,'y':.7,'team':0}]}
        units={'groups':{'1':{'gear':gear}}}
        def run():
            return ca.samples(m,units,self.rec.root/m['id'],lambda:False)
        with patch('recordings.combat_slot',return_value='first'),patch('unit_evidence.verified_opening',return_value=True):
            result=run()
            self.assertEqual(len(result),1)
            self.assertEqual(result[0][3],0)
            self.assertEqual(Image.open(BytesIO(base64.b64decode(result[0][2]))).size,(48,48))
            m['groups'][0]['compactShopFrames']=['first']
            self.assertFalse(run())
        self.assertFalse(list(self.root.iterdir()))

    def test_crop_plan_rejects_stale_identity_and_failed_review_without_rejecting_legacy(self):
        frames=['opening','opening-alt']
        views=[dict(number=n,view='내 실제 교전',visibleStage='3-2') for n in (1,2)]
        group=dict(index=1,stage='3-2',frames=frames,reviewFrames=frames,
                   frameTimes=dict(zip(frames,[2,4])),review=dict(perspectives=views))
        row=dict(stage='3-2',gear=dict(capture=1,aspect=2,points=[dict(team=1,x=.5,y=.24)]))
        def plan():
            return ca.crop_plan({'groups':[group]},{'groups':{'1':row}},lambda:False)
        self.assertTrue(plan())  # Earlier rows were keyed by index alone.
        for value in (2,True,None,'1'):
            row['index']=value
            self.assertFalse(plan())
        row['index']=1
        self.assertTrue(plan())
        group['reviewFailed']=True
        self.assertFalse(plan())

    def test_ambiguous_frame_numbers_never_link_enemy_portraits_to_the_wrong_round(self):
        self.v.connect('a'*64)
        match=self.sample()
        first=match['groups'][0]
        first.update(stage='3-2',frames=['opening','opening-alt'],reviewFrames=['opening','opening-alt'],
                     frameTimes={'opening':2,'opening-alt':4},review=dict(
                         perspectives=[dict(number=n,view='내 실제 교전',visibleStage='3-2') for n in (1,2)]))
        # Different rounds can legitimately have the same OCR label. A
        # duplicated index, however, aliases both the JPG and its holder row.
        match['groups']=[first,dict(first),dict(first,index=2)]
        gear=dict(capture=1,aspect=2,points=[dict(team=1,x=.5,y=.24)])
        units=dict(evidenceKey=recognition_key(match),groups={
            str(i):dict(index=i,stage='3-2',gear=gear) for i in (1,2)})
        planned=ca.crop_plan(match,units,lambda:False)
        self.assertEqual([p[2] for p in planned],[2])
        # Simulate a previously archived packet with both portraits.
        legacy=[[1,1,'ambiguous',0],[2,1,'verified',0]]
        with patch.object(ca,'samples',return_value=legacy):
            self.rec._archive_review(match,units)
        other=self.restart()
        other.vault.connect('a'*64)
        reopened=other.match(match['id'])
        self.assertEqual(len(reopened['groups']),3)
        self.assertEqual(reopened['samples'],[legacy[1]])

    def test_gear_endpoint_does_not_pick_the_first_of_two_conflicting_rounds(self):
        self.v.connect('a'*64)
        match=self.sample()
        first=match['groups'][0]
        def row(index,stage,x):
            gear=dict(capture=1,holders=[dict(team=1,x=x,y=.24,items=[dict(id='bow')])])
            return dict(first,index=index,stage=stage,review=dict(first['review'],gear=gear))
        match['groups']=[row(1,'3-1',.41),row(1,'3-2',.54),row(2,'3-2',.58)]
        self.rec._archive_review(match)
        other=self.restart()
        other.vault.connect('a'*64)
        with patch.object(other,'image',side_effect=AssertionError('no raw captures')):
            self.assertEqual(self.detail(other,match['id']+'/1/gear'),(200,{}))
            self.assertEqual(self.detail(other,match['id']+'/2/gear'),(200,match['groups'][2]['review']['gear']))
        self.assertEqual(len(other.match(match['id'])['groups']),3)

    def test_archived_racks_require_a_unique_round_and_a_matching_capture(self):
        import lineup_review
        self.v.connect('a'*64)
        match=self.sample()
        first=match['groups'][0]
        match['groups']=[dict(first,index=i) for i in (1,1,2,3,4,5,6,7,8)]
        row=dict(stage='3-1',gear=dict(capture=1,holders=[dict(team=1,x=.44,y=.25,items=[dict(id='bow')])]))
        rows={'1':dict(row,index=1), '2':dict(row,index=5), '3':dict(row,index=3,stage='3-2'),
              '4':dict(row,index=4,gear=dict(row['gear'],capture=2)), '5':dict(row,index=5),
              '6':dict(row,index=6,gear=dict(row['gear'],capture=True)),
              '7':dict(gear=row['gear']), '8':dict(gear={'holders':row['gear']['holders']}),
              '9':dict(row,index=9)}
        units=dict(evidenceKey=recognition_key(match),lineupRevision=lineup_review.REVISION,groups=rows)
        with patch.object(ca,'samples',return_value=[]):
            self.rec._archive_review(match,units)
        other=self.restart()
        other.vault.connect('a'*64)
        with patch('unit_evidence.cached',side_effect=AssertionError('no new recognition')):
            restored=other.unit_review(match['id'])
        # A repeated OCR label with a distinct frame index remains usable.
        # Legacy rows with no duplicate identity fields are still readable.
        self.assertEqual(restored['groups'],{k:rows[k] for k in ('5','7','8')})
        self.assertEqual(len(other.match(match['id'])['groups']),9)
        self.assertEqual(ca.decode(self.db[match['id']][1],match['id'])['boards']['groups'],rows)

    def test_restored_alternate_requires_the_original_opening_and_an_unbroken_view(self):
        import lineup_review
        self.v.connect('a'*64)
        match=self.sample()
        first=match['groups'][0]
        slots=['opening','both-bars','opening-alt']
        carrier=dict(team=1,x=.48,y=.21,unitId='A',items=[
            dict(id='DA_ThiefsGloves',similarity=.96),dict(id='rod',recovered=True),dict(id='bow',fromResult=True)])
        rows={}
        match['groups']=[]
        for i in range(1,10):
            views=[dict(number=n,view='내 실제 교전') for n in (1,2,3)]
            report=dict(first['review'],perspectives=views)
            group=dict(first,index=i,review=report,frames=slots,reviewFrames=slots,
                       frameTimes=dict(zip(slots,[1,2,3])))
            gear=dict(capture=3,holders=[carrier],points=[dict(team=1,x=.48,y=.21)])
            row=dict(index=i,stage=first['stage'],gear=gear,recoveredFrom=1)
            if i==2: views[1]['view']='정찰'
            if i==3: group['viewBreaks']=[1.5]
            if i==4: row['recoveredFrom']=2
            if i==5: row['recoveredFrom']=True
            if i==6: group['frameTimes']['opening-alt']=7
            if i==7: group['viewBreaks']=[4]
            if i==8: group['frameTimes']={}
            if i==9: gear['capture']=1
            rows[str(i)]=row
            match['groups'].append(group)
        units=dict(evidenceKey=recognition_key(match),lineupRevision=lineup_review.REVISION,groups=rows)
        previews=[[i,1,'fixture',0] for i in range(1,10)]
        with patch.object(ca,'samples',return_value=previews):
            self.rec._archive_review(match,units)
        other=self.restart()
        other.vault.connect('a'*64)
        restored=other.unit_review(match['id'])
        safe=[1,7,8]
        self.assertEqual(list(restored['groups']),[str(i) for i in safe])
        for i in safe:
            self.assertEqual(restored['groups'][str(i)],rows[str(i)])
        reopened=other.match(match['id'])
        self.assertEqual(len(reopened['groups']),9)
        self.assertEqual([p[0] for p in reopened['samples']],safe)
        self.assertEqual(ca.decode(self.db[match['id']][1],match['id'])['boards']['groups'],rows)
        with patch('unit_evidence.verified_opening',return_value=True):
            self.assertEqual([p[2] for p in ca.crop_plan(match,units,lambda:False)],safe)

    def test_invalid_alternate_metadata_is_local_to_its_own_portrait(self):
        first=dict(index=1,review=['invalid'])
        second=dict(index=2,review={})
        m=dict(groups=[first,second])
        boards={'1':dict(recoveredFrom=1,gear=dict(capture=2)),'2':dict(gear=dict(capture=1))}
        self.assertEqual(ca._portrait_indices(m,dict(groups=boards)),{2})
        self.assertEqual(ca._portrait_indices(m,dict(groups=['invalid'])),set())
        for bad in (None,dict(index=True),dict(index=1),dict(stage='3-2')):
            self.assertEqual(ca._portrait_indices(m,dict(groups={'2':bad})),set())

    def test_archived_gear_rejects_boolean_or_changed_frame_without_probing_live_data(self):
        self.v.connect('a'*64)
        match=self.sample()
        first=match['groups'][0]
        match['groups']=[dict(first,index=i,review=dict(first['review'],gear=dict(
            capture=n,holders=[dict(team=1,x=.41,y=.2)]))) for i,n in enumerate((True,2),1)]
        self.rec._archive_review(match)
        other=self.restart()
        other.vault.connect('a'*64)
        with patch('app.catalog_for',side_effect=AssertionError('no current catalog')), \
                patch.object(other,'image',side_effect=AssertionError('no raw captures')):
            for n in (1,2):
                self.assertEqual(self.detail(other,match['id']+f'/{n}/gear'),(200,{}))

    def legacy_jump_packet(self):
        import lineup_review
        self.v.connect('a'*64)
        match=self.sample()
        stages=['2-6','4-1',None,'3-1','3-2','3-3','3-5','3-6','3-7','4-1','4-2']
        groups=match['groups']=[]
        for i,stage in enumerate(stages,1):
            review=dict(analysisProvider='cloud',state=dict(stage=stage),verdict='승리',
                        factors=[dict(captureNumber=1)],perspectives=[dict(number=1,view='내 실제 교전')])
            groups.append(dict(index=i,stage=stage,frames=['opening','last'],reviewFrames=['opening'],
                               frameTimes={'opening':1,'last':10},review=review if stage else None))
        groups[1].update(frames=['first','last'],reviewFrames=['first','last'])
        groups[1]['review'].update(verdict='판단 보류',factors=[],
                                   perspectives=[dict(number=i,view='판별 불가') for i in (1,2)])
        rows={str(g['index']):dict(index=g['index'],stage=g['stage'],gear=dict(capture=1,holders=[]))
              for g in groups if g['index'] in (1,4,5,6,7,8,10,11)}
        current=recognition_key(match)
        with patch('recordings.isolated_jump',return_value=None), patch.object(ca,'samples',return_value=[]):
            prior=recognition_key(match)
            units=dict(evidenceKey=prior,lineupRevision=lineup_review.REVISION,groups=rows)
            self.rec._archive_review(match,units)
        self.assertNotEqual(prior,current)
        return match,units,current

    def test_legacy_isolated_jump_keeps_only_independent_verified_boards(self):
        match,units,current=self.legacy_jump_packet()
        ident,groups=match['id'],match['groups']
        prior,rows=units['evidenceKey'],units['groups']
        meta,raw=self.db[ident]
        def reopen():
            other=self.restart()
            other.vault.connect('a'*64)
            return other.unit_review(ident)
        legacy=reopen()
        self.assertEqual(set(legacy.get('groups',{})),set(rows)-{'10'})
        self.assertEqual(legacy['evidenceKey'],current)
        self.assertEqual(ca.decode(raw,ident)['boards']['evidenceKey'],prior)
        # Never use the migration to bless rows without an independently
        # checkable identity, or to expose a board from the ambiguous stage.
        broken={'1':dict(rows['1'],stage='4-2'),'4':dict(rows['4'],gear={'holders':[]}),
                '5':dict(gear=rows['5']['gear']),'10':rows['10']}
        self.db[ident]=(meta,ca.encode(match,dict(units,groups=broken),None,[]))
        self.assertEqual(reopen(),{})
        self.db[ident]=(meta,ca.encode(match,dict(units,evidenceKey=current),None,[]))
        self.assertEqual(reopen()['groups'],rows)
        # Same stage and capture number, but a different selected frame.
        groups[3]['reviewFrames']=['last']
        self.db[ident]=(meta,ca.encode(match,units,None,[]))
        self.assertFalse(reopen().get('groups'))

    def test_blank_intermission_does_not_drop_unrelated_boards_on_legacy_retry(self):
        from recordings import verified_jump_detail
        match,units,_=self.legacy_jump_packet()
        match.update(status='complete',archived=True)
        blank=match['groups'][8]
        self.assertNotIn(str(blank['index']),units['groups'])
        blank['review']=dict(viewBlocked=True,factors=[],perspectives=[],
                             boards={t:dict(coverage='미확인',units=[]) for t in ('own','opponent')})
        def valid(samples=()):
            with patch('recordings.isolated_jump',return_value=None):
                original=recognition_key(match)
            return verified_jump_detail(match,dict(units,evidenceKey=original),original,samples)
        self.assertTrue(valid())
        blank['review']['boards']['own'].update(captureNumber=0,source='원본에서 배치를 확인하세요.')
        self.assertTrue(valid())
        with patch.dict(blank['review']['boards']['own'],captureNumber=1):
            self.assertFalse(valid())
        self.assertFalse(valid([[blank['index'],1,'sample']]))
        for change in [dict(perspectives=[dict(number=1,view='정찰')]),dict(gear={'capture':1}),
                       dict(boards={'own':{'units':[{}]}}),dict(factors=[dict(captureNumber=1)])]:
            with patch.dict(blank['review'],change):
                self.assertFalse(valid())

    def test_legacy_detail_scope_matches_only_verified_authorized_archive(self):
        match,units,current=self.legacy_jump_packet()
        ident=match['id']
        rec=self.restart()
        v=rec.vault
        v.connect('a'*64)
        row=v.rows[ident]
        scope=v.snapshot()['viewSession']
        original=units['evidenceKey']
        status,body=self.detail(rec,ident)
        self.assertEqual((status,body['evidenceKey']),(200,current))
        self.assertEqual(body.get('legacyEvidence'),
                         dict(evidenceKey=original,viewSession=scope,expires=row['expires']))
        self.assertNotIn('legacyEvidence',rec.match(ident))
        self.assertNotIn(scope,str(v.cached))
        self.assertNotIn(scope,str(v.rows))
        v.cached=None
        v.transport=Mock(side_effect=TimeoutError())
        status,error=self.detail(rec,ident)
        self.assertEqual((status,error['viewSession']),(503,scope))
        self.assertEqual(error.get('archiveEntry'),dict(id=ident,started=match['started'],
                                                       expires=row['expires'],evidenceKey=original))
        self.assertNotIn(scope,str(v.transport.call_args_list))
        with patch.dict(row,expires=time.time()-1):
            self.assertEqual(self.detail(rec,ident)[0],404)
        with patch.dict(row,hasBoards=False):
            self.assertNotIn('archiveEntry',self.detail(rec,ident)[1])
        with patch.dict(row,evidenceKey='1'*64):
            self.assertNotEqual(self.detail(rec,ident)[1]['archiveEntry']['evidenceKey'],original)
        v.transport=self.transport
        v.reset()
        self.assertEqual(self.detail(rec,ident)[0],404)
        v.connect('a'*64)
        self.assertNotEqual(self.detail(rec,ident)[1]['legacyEvidence']['viewSession'],scope)

    def test_rotated_scope_while_loading_a_legacy_board_never_validates_a_retry(self):
        match,_,_=self.legacy_jump_packet()
        rec=self.restart()
        v=rec.vault
        v.connect('a'*64)
        for timeout in (True,False):
            view=v.snapshot()['viewSession']
            def switch(path,*args,**kwargs):
                if path!='/load':
                    return self.transport(path,*args,**kwargs)
                v.reset()
                v.connect('a'*64)
                if timeout:
                    raise TimeoutError()
                return self.db[match['id']][1]
            v.transport=switch
            self.assertEqual(self.detail(rec,match['id'])[0],404)
            self.assertNotEqual(v.snapshot()['viewSession'],view)
            self.assertIsNone(v.cached)

    def test_invalid_legacy_jump_cannot_renew_detail_scope(self):
        match,units,current=self.legacy_jump_packet()
        ident=match['id']
        rec=self.restart()
        v=rec.vault
        v.connect('a'*64)
        row=v.rows[ident]
        for change in [dict(evidenceKey='1'*64),dict(started='other'),dict(boardUnavailable=True),
                       dict(hasBoards=False),dict(archived=False),dict(patch='other'),dict(rounds=3)]:
            with self.subTest(change=change),patch.dict(row,change):
                self.assertNotIn('legacyEvidence',self.detail(rec,ident)[1])
        def rejected(m,u,**changes):
            v.cached=ca.decode(ca.encode(m,u,None,[]),ident)
            v.cached['record'].update(changes)
            v.cached['record']['legacyEvidence']={'evidenceKey':'untrusted'}
            status,body=self.detail(rec,ident)
            self.assertEqual(status,200)
            self.assertNotIn('legacyEvidence',body)
        rejected(match,dict(units,evidenceKey=current))
        rejected(match,dict(units,groups={}))
        rejected(match,dict(units,evidenceKey='2'*64))
        bad=dict(units['groups'])
        bad['4']=dict(bad['4'],gear=dict(capture=2))
        rejected(match,dict(units,groups=bad))
        bad=dict(units['groups'])
        bad['10']=dict(bad['10'],gear=dict(capture=2))
        rejected(match,dict(units,groups=bad))
        rejected(dict(match,partialReview=True),units)
        rejected(match,units,status='recording')
        # Even two separately verified frames cannot be swapped just because
        # the archive's old evidence key predates the isolated-jump check.
        g=match['groups'][3]
        with patch.dict(g,reviewFrames=['opening','last']),patch.dict(g['review'],
                perspectives=[dict(number=i,view='내 실제 교전') for i in (1,2)]):
            with patch('recordings.isolated_jump',return_value=None):
                two_slots=recognition_key(match)
            with patch.dict(row,evidenceKey=two_slots):
                bad=dict(units['groups'])
                bad['4']=dict(bad['4'],gear=dict(capture=2))
                rejected(match,dict(units,groups=bad,evidenceKey=two_slots))
        match['groups'][3]['reviewFrames']=['last']
        rejected(match,units)
        match['groups'][3]['reviewFrames']=['opening']
        match['groups'][3]['review']['perspectives'][0]['view']='정찰'
        with patch('recordings.isolated_jump',return_value=None):
            scout_key=recognition_key(match)
        with patch.dict(row,evidenceKey=scout_key):
            rejected(match,dict(units,evidenceKey=scout_key))

    def test_archived_board_from_an_older_frame_selection_is_never_rebound(self):
        self.v.connect('a'*64)
        match,units=self.completed()
        ident=match['id']
        units['groups']['1']['gear']=dict(capture=1,holders=[dict(team=1,x=.36,y=.2)])
        self.rec._archive_review(match,units)
        # Emulate a previously interrupted update. Same round and ordinal,
        # but ordinal 1 now names a different slot.
        match['groups'][0]['reviewFrames']=['last']
        self.assertNotEqual(recognition_key(match),units['evidenceKey'])
        self.db[ident]=(self.db[ident][0],ca.encode(match,units,None,[]))
        other=self.restart()
        other.vault.connect('a'*64)
        self.assertFalse(other.unit_review(ident).get('groups'))
        self.assertEqual(other.match(ident)['groups'][0]['reviewFrames'],['last'])

    def test_legacy_board_missing_the_scout_guard_cannot_be_migrated(self):
        self.v.connect('a'*64)
        match=self.sample()
        g=match['groups'][0]
        slots=['opening','opening-alt']
        g.update(frames=slots,reviewFrames=slots,frameTimes=dict(zip(slots,(1,2))))
        g['review']['perspectives']=[dict(number=1,view='내 실제 교전'),dict(number=2,view='정찰')]
        with patch('recordings.blocked_followup',return_value=False), patch.object(ca,'samples',return_value=[]):
            prior=recognition_key(match)
            units=dict(evidenceKey=prior,groups={'1':dict(index=1,stage='3-1',gear=dict(capture=1,holders=[]))})
            self.rec._archive_review(match,units)
        self.assertNotEqual(prior,recognition_key(match))
        other=self.restart()
        other.vault.connect('a'*64)
        self.assertEqual(other.match(match['id'])['groups'][0]['stage'],'3-1')
        self.assertEqual(other.unit_review(match['id']),{})

    def test_crop_budget_previews_unresolved_wearers_without_extra_decodes(self):
        self.v.connect('a'*64)
        m=self.sample()
        sample=m['groups'][0]
        units=dict(groups={})
        m['groups']=[]
        for i in range(1,10):
            stage=('3-' if i<=5 else '4-')+'12356'[(i-1)%5]
            m['groups'].append(dict(deepcopy(sample),index=i,stage=stage))
            enemy=dict(team=1,x=.4,y=.21)
            ally=dict(team=0,x=.54,y=.47)
            missing=dict(team=1,x=.55,y=.24)
            gear=dict(capture=1,points=[enemy,ally,missing],
                      holders=[dict(missing,items=[dict(id='x')])])
            if i<7:
                gear['holders'][0]['unitId']='A'
            units['groups'][str(i)]=dict(gear=gear,stage=stage)
        m['groups'][8]['review']['viewBlocked']=True
        with patch('recordings.combat_slot',return_value='first'),patch('unit_evidence.verified_opening',return_value=True):
            before=deepcopy(units)
            plan=ca.crop_plan(m,units,lambda:False)
            self.assertEqual(len(plan),6)
            self.assertEqual(sum(len(p[-1]) for p in plan),12)
            self.assertEqual([p[2] for p in plan],[1,2,3,4,7,8])
            self.assertEqual(plan[-1][-1][0][2],2)
            self.assertEqual(units,before)
            self.assertEqual(ca.crop_plan(m,units,lambda:True),[])
            self.assertEqual(ca.crop_plan(dict(m,recoveredEnd=True),units,lambda:False),[])
            m['groups'][7]['compactShopFrames']=['first']
            self.assertNotIn(8,[p[2] for p in ca.crop_plan(m,units,lambda:False)])

    def test_single_unresolved_opponent_wearer_is_not_outranked_by_known_opponents_and_full_allies(self):
        self.v.connect('a'*64)
        m=self.sample()
        groups,boards=[],{}
        for index,stage in enumerate(('3-1','3-2','3-3','3-5','3-6','4-1','4-2'),1):
            groups.append(dict(m['groups'][0],index=index,stage=stage))
            enemy=dict(team=1,x=.52,y=.22)
            ally=dict(team=0,x=.51,y=.43)
            gear=dict(capture=1,aspect=2,points=[enemy,ally],
                      holders=[dict(enemy,items=[dict(id='bow')]*3,unitId='carry'),
                               dict(ally,items=[dict(id='vest')]*3)])
            if index==7:
                gear.update(points=[enemy],holders=[dict(enemy,items=[dict(id='bow')])])
            boards[str(index)]=dict(stage=stage,index=index,gear=gear)
        with patch('recordings.combat_slot',return_value='opening'),patch('unit_evidence.verified_opening',return_value=True):
            choose=lambda:ca.crop_plan(dict(m,groups=groups),dict(groups=boards),lambda:False)
            plan=choose()
            self.assertEqual([v[2] for v in plan],[1,2,3,4,5,7])
            self.assertEqual(sum(len(v[-1]) for v in plan),11)
            boards['7']['gear']['points'][0]['bannerOverlap']=True
            self.assertEqual([v[2] for v in choose()],[1,2,3,4,5,6])

    def test_expired_and_legacy_records_never_returned(self):
        (self.root/'recordings'/('b'*32)).mkdir(parents=True)
        self.v.connect('a'*64)
        self.assertEqual(list(self.rec.root.iterdir()),[])
        self.assertFalse(isinstance(self.rec.root/('b'*32),Path))
        self.v.rows['b'*32]={'expires':0}
        self.assertIsNone(self.v.load('b'*32))
        self.assertEqual(self.v.history(None,None),([],0))

    def test_do_not_enable_storage_on_missing_terms_or_interrupted_signin(self):
        self.v.transport=Mock()
        with self.assertRaises(ValueError):
            self.v.action({'action':'login','terms':'old','agree':True})
        self.v.transport.assert_not_called()
        with patch('google_login.authenticate',return_value=None):
            self.v.login(False)
        self.assertFalse(self.v.token)
        self.creds.save.assert_not_called()
        self.assertFalse(self.v.permitted())

    def test_expired_session_clears_unsaved_frames_before_next_login(self):
        self.v.connect('a'*64)
        m=self.sample()
        self.assertTrue(self.rec.root.size)
        self.v.fail(ca.StorageError(ca.NO_AUTH))
        self.assertFalse(self.rec.root.size)
        self.v.connect('a'*64)
        self.assertIsNone(self.rec.match(m['id']))

    def test_portrait_key_binds_both_reads_to_one_packet_not_the_review_inputs(self):
        import hashlib
        import json
        import zlib
        self.v.connect('a'*64)
        ident='1'*32
        frames=['opening','opening-alt','opening-late']
        views=[dict(number=n,view='내 실제 교전') for n in (1,2,3)]
        group=dict(index=1,stage='3-2',frames=frames,reviewFrames=frames,
                   frameTimes=dict(zip(frames,[1,2,3])),
                   review=dict(factors=[dict(captureNumber=1)],perspectives=views))
        match=dict(id=ident,started='start',ended='end',patch='19.2',groups=[group])
        key=recognition_key(match)
        self.v.rows[ident]=dict(id=ident,expires=time.time()+60,evidenceKey=key)

        def packet(capture,x,color):
            point=dict(team=1,x=x,y=.2)
            row=dict(index=1,stage='3-2',gear=dict(capture=capture,points=[point]))
            if capture==2:
                row['recoveredFrom']=1
            photo=BytesIO()
            Image.new('RGB',(48,48),color).save(photo,'JPEG')
            sample=[1,1,base64.b64encode(photo.getvalue()).decode('ascii'),0]
            raw=ca.encode(match,dict(groups={'1':row},evidenceKey=key),None,[sample])
            self.assertNotIn(b'portraitKey',zlib.decompress(raw))
            return raw

        a=packet(1,.4,'red')
        b=packet(2,.6,'blue')
        self.v.transport=Mock(return_value=a)
        with patch.object(ca,'hashlib',wraps=hashlib) as hashing:
            status,detail=self.detail(self.rec,ident)
            self.assertEqual(status,200)
            first=self.rec.unit_review(ident)
            self.assertEqual(detail['portraitKey'],hashlib.sha256(a).hexdigest())
            self.assertEqual(first['portraitKey'],detail['portraitKey'])
            self.assertNotIn('portraitKey',self.v.cached['record'])
            self.assertNotIn('portraitKey',self.v.cached['boards'])
            hashing.sha256.assert_called_once_with(a)
        # A second pass changes the source frame but keeps index, ordinal
        # and review evidence. Reading /units first must still use packet B.
        self.v.cached=None
        self.v.transport.return_value=b
        second=self.rec.unit_review(ident)
        self.assertEqual(second['evidenceKey'],detail['evidenceKey'])
        self.assertNotEqual(second['portraitKey'],detail['portraitKey'])
        self.assertEqual(second['portraitKey'],self.detail(self.rec,ident)[1]['portraitKey'])
        self.assertEqual(second['portraitKey'],hashlib.sha256(b).hexdigest())
        forged=ca.decode(b,ident)
        for part in (forged,forged['record'],forged['boards']):
            part['portraitKey']=detail['portraitKey']
        for samples,shown in ((forged['samples'],True),([],False),([[99,1,'ignored',0]],False)):
            raw=zlib.compress(json.dumps(dict(forged,samples=samples)).encode())
            self.v.cached=None
            self.v.transport.return_value=raw
            for response in (self.v.load(ident),self.v.load(ident,boards=True)):
                if shown:
                    self.assertEqual(response['portraitKey'],hashlib.sha256(raw).hexdigest())
                else:
                    self.assertNotIn('portraitKey',response)
