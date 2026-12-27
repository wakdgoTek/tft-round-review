import base64
from io import BytesIO
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import cloud_archive as ca
from recordings import Recorder, MatchCapture, recognition_key, summarize_match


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

    def sample(self):
        game=MatchCapture(self.rec.root,'19.2')
        for t in (100,103,106):
            game.frame('3-1',t,Image.new('RGB',(640,360),'orange'))
        game.finish(True,True)
        m=self.rec.match(game.id)
        row=m['groups'][0]
        row['review']={'verdict':'승리','summary':'테스트','image':'forbidden','factors':[{'captureNumber':1}]}
        row['reviewFrames']=['first']
        row['apiKey']='forbidden'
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
        self.assertIn(game.id, self.db)
        match = rec.match(game.id)
        rec._archive_review(match, {'groups': {str(i): {'bars': [6, 6]} for i in targets},
                                    'evidenceKey': recognition_key(match)})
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
        packet=v.account_header(m,{'groups':{str(group['index']):row}})
        report=json.loads(base64.b64decode(packet))
        self.assertEqual(report[2],True)
        self.assertEqual(report[3][2][1],[1,2,1,1,1,3,0,0,0])
        self.assertNotIn('secret',str(report))
        v.action(dict(action='participation',terms=ca.ACCOUNT,enable=False))
        self.assertFalse(v.account_code or v.account_header(m,None))
        self.assertTrue(v.study and self.rec.beta.since)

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

    def test_crop_budget_previews_unresolved_wearers_without_extra_decodes(self):
        from copy import deepcopy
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
