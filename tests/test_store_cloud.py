import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from store import cloud


class StoreSync(unittest.TestCase):
    def setUp(self):
        self.release = dict(tag_name='v0.66.0', id=10, assets=[dict(id=20,name='app',digest='reference')])
        self.app = dict(id=cloud.PRODUCT, packageIdentityName='HexNote', lastPublishedApplicationSubmission={'id':'1'})
        self.published = dict(id='1', status='Published', pricing={'priceId':'Free'}, targetPublishMode='Immediate',
                              applicationPackages=[dict(version='1.0.0.0', fileStatus='Uploaded', architecture='X64')])
        self.draft = dict(self.published, id='2', status='PendingCommit',
                          fileUploadUrl='https://test.blob.core.windows.net/x?se=2099-01-01T00:00:00Z&sig=test')
        self.pending = dict(self.app,pendingApplicationSubmission={'id':'2'})
        self.staged = cloud.replacement(self.draft,self.published,'HexNote-1.66.0.0-x64.msix')
        self.staged['pricing']['isAdvancedPricingModel'] = True
        for p in [patch.dict(os.environ, STORE_IDENTITY='HexNote'), patch('builtins.print'),
                  patch.object(cloud, 'prepare', return_value={'package':'HexNote-1.66.0.0-x64.msix'}),
                  patch.object(cloud, 'api', return_value=self.release), patch.object(cloud, 'upload')]:
            p.start()
            self.addCleanup(p.stop)

    def test_no_first_publication_or_current_or_newer(self):
        call=Mock(return_value=dict(self.app, lastPublishedApplicationSubmission=None))
        self.assertIn('first',cloud.sync(call,self.release,True))
        for v in ('1.66.0.0','1.67.0.0'):
            self.published['applicationPackages'][0]['version']=v
            call=Mock(side_effect=[self.app,self.published])
            self.assertIn('current',cloud.sync(call,self.release,True))
        cloud.prepare.assert_not_called()

    def test_never_mutate_pending_submission(self):
        pending=dict(self.app,pendingApplicationSubmission={'id':'8'})
        for status in ('PendingCommit','CertificationFailed','CommitFailed','PublishFailed'):
            with self.assertRaises(ValueError):
                cloud.sync(Mock(side_effect=[pending,dict(status=status)]),self.release,True)
        for status in cloud.BUSY:
            self.assertIn('Waiting',cloud.sync(Mock(side_effect=[pending,dict(status=status)]),self.release,True))
        cloud.prepare.assert_not_called()

    def test_check_never_writes(self):
        call=Mock(side_effect=[self.app,self.published])
        self.assertIn('Read-only',cloud.sync(call,self.release,False))
        cloud.upload.assert_not_called()

    def test_check_pending_inspects_without_writing(self):
        pending = dict(self.app,lastPublishedApplicationSubmission=None,pendingApplicationSubmission={'id':'8'})
        call = Mock(side_effect=[pending, dict(status='PreProcessing'), self.published])
        with TemporaryDirectory() as directory, patch.object(cloud, 'request') as network:
            package = Path(directory) / 'test.msix'
            package.write_bytes(b'mock package')
            cloud.prepare.return_value = {'package':str(package)}
            self.assertIn('Waiting', cloud.sync(call, self.release, False))
            network.assert_not_called()
        self.assertEqual([item.args for item in call.call_args_list],
                         [(), ('/submissions/8/status',), ('/submissions/8',)])
        cloud.prepare.assert_called_once_with(self.release, '1.66.0.0')
        cloud.upload.assert_not_called()
        self.assertEqual(self.published['applicationPackages'][0]['fileStatus'], 'Uploaded')

    def test_processing_update_with_two_files_only_reports_status(self):
        call=Mock(side_effect=[self.pending,dict(status='PreProcessing'),dict(self.staged,status='PreProcessing')])
        self.assertIn('PreProcessing',cloud.sync(call,self.release,False))
        self.assertTrue(all(len(c.args)<=1 for c in call.call_args_list))
        cloud.prepare.assert_not_called()
        cloud.upload.assert_not_called()

    def test_read_only_check_can_diagnose_stopped_draft_without_logging_secrets(self):
        pending = dict(self.app,pendingApplicationSubmission={'id':'2'})
        row = dict(self.draft, fileUploadUrl='https://x.blob.core.windows.net/a?sig=private',
                   notesForCertification='private', applicationPackages=[
                       dict(fileStatus='PendingUpload',fileName='private')])
        call = Mock(side_effect=[pending,dict(status='PendingCommit'),self.published,row])
        with patch('builtins.print') as output:
            with self.assertRaises(ValueError):
                cloud.sync(call,self.release,False)
            self.assertNotIn('private',str(output.call_args_list))
        self.assertEqual([c.args for c in call.call_args_list],
                         [(),('/submissions/2/status',),('/submissions/1',),('/submissions/2',)])
        cloud.prepare.assert_not_called()
        cloud.upload.assert_not_called()

    def test_unverified_pricing_stops_before_draft(self):
        self.assertTrue(cloud.free_pricing({'pricing':{'priceId':'Free',
            'marketSpecificPricings':{'KR':'Base','US':'Free','FR':'NotAvailable'}}}))
        for price in (None, {}, {'priceId':'Tier1'}, {'priceId':'Free','marketSpecificPricings':{'KR':'Tier2'}}):
            call = Mock(side_effect=[self.app,dict(self.published,pricing=price)])
            with self.assertRaisesRegex(ValueError,'free pricing'):
                cloud.sync(call, self.release, True)
            self.assertEqual(call.call_count,2)
        cloud.prepare.assert_not_called()

    def test_changed_state_stops_before_draft(self):
        call=Mock(side_effect=[self.app,self.published,dict(self.app,pendingApplicationSubmission={'id':'5'})])
        with self.assertRaises(ValueError):
            cloud.sync(call,self.release,True)
        cloud.upload.assert_not_called()

    def test_commit_after_upload(self):
        call=Mock(side_effect=[self.app,self.published,self.app,self.draft,{},self.pending,self.staged,
                               self.pending,self.staged,{},dict(status='CommitStarted')])
        self.assertIn('CommitStarted',cloud.sync(call,self.release,True))
        self.assertEqual(call.call_args_list[9].args,('/submissions/2/commit','POST'))
        data=call.call_args_list[4].args[2]
        self.assertEqual(data['pricing'],self.published['pricing'])
        self.assertEqual([p['fileStatus'] for p in data['applicationPackages']],['PendingDelete','PendingUpload'])
        cloud.upload.assert_called_once()

    def test_no_commit_if_upload_failed(self):
        cloud.upload.side_effect=RuntimeError('upload error')
        call=Mock(side_effect=[self.app,self.published,self.app,self.draft,{},self.pending,self.staged])
        with self.assertRaises(RuntimeError):
            cloud.sync(call,self.release,True)
        self.assertEqual(call.call_count,7)

    def test_only_boolean_price_table_metadata_may_vary(self):
        for flag in (True,False):
            cloud.validate_settings(dict(self.draft,pricing=dict(priceId='Free',isAdvancedPricingModel=flag)),self.published)
        for changes in [dict(isAdvancedPricingModel='true'),dict(priceId='Tier1'),dict(sales=[1]),
                        dict(marketSpecificPricings={'KR':'NotAvailable'}),dict(marketSpecificPricings=[]),
                        dict(trialPeriod='TrialNeverExpires'),dict(unknown='value')]:
            with self.assertRaises(ValueError):
                cloud.validate_settings(dict(self.draft,pricing=dict(self.published['pricing'],**changes)),self.published)

    def test_pending_verify_cannot_publish(self):
        call=Mock(side_effect=[self.pending,dict(status='PendingCommit'),self.published,self.staged])
        with patch.object(cloud,'rehearse') as rehearsal:
            self.assertIn('inspection',cloud.sync(call,self.release,False))
            rehearsal.assert_called_once_with(self.published,self.release)
        self.assertTrue(all(len(c.args)<=1 for c in call.call_args_list))
        cloud.upload.assert_not_called()

    def test_staged_changes_block_upload(self):
        old,new = self.staged['applicationPackages']
        for change in [dict(status='Certification'),dict(id='3'),dict(listings={'changed':1}),
                       dict(pricing={'priceId':'Tier1'}),dict(targetPublishMode='Manual'),
                       dict(fileUploadUrl='https://x.blob.core.windows.net/x?se=2000-01-01T00:00:00Z&sig=test'),
                       dict(applicationPackages=[old,new,new]),dict(applicationPackages=[old,dict(new,fileName='other')]),
                       dict(applicationPackages=[dict(old,version='2.0.0.0'),new])]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                cloud.finish(Mock(side_effect=[self.pending,dict(self.staged,**change)]),
                             self.release,self.published,'2',Path(new['fileName']),'1.66.0.0')
        cloud.upload.assert_not_called()

    def test_post_upload_drift_never_commits(self):
        call=Mock(side_effect=[self.pending,self.staged,self.pending,dict(self.staged,visibility='Private')])
        with self.assertRaises(ValueError):
            cloud.finish(call,self.release,self.published,'2',Path('HexNote-1.66.0.0-x64.msix'),'1.66.0.0')
        cloud.upload.assert_called_once()
        self.assertTrue(all(len(c.args)<=1 for c in call.call_args_list))

    def test_download_counts_are_ignored_but_replaced_release_file_stops_commit(self):
        asset = self.release['assets'][0]
        cloud.api.side_effect = [dict(self.release,assets=[dict(asset,download_count=3)]),
                                 dict(self.release,assets=[dict(asset,digest='changed')])]
        call=Mock(side_effect=[self.pending,self.staged,self.pending])
        with self.assertRaisesRegex(ValueError,'Release changed'):
            cloud.finish(call,self.release,self.published,'2',Path('HexNote-1.66.0.0-x64.msix'),'1.66.0.0')
        cloud.upload.assert_called_once()
        self.assertTrue(all(len(c.args)<=1 for c in call.call_args_list))

    def test_changed_pending_submission_id_blocks_upload(self):
        call=Mock(return_value=dict(self.app,pendingApplicationSubmission={'id':'999'}))
        with self.assertRaisesRegex(ValueError,'submission changed'):
            cloud.finish(call,self.release,self.published,'2',Path('HexNote-1.66.0.0-x64.msix'),'1.66.0.0')
        cloud.upload.assert_not_called()

    def test_invalid_identity_and_changed_price_blocked(self):
        with self.assertRaises(ValueError):
            cloud.sync(Mock(return_value=dict(self.app,id='unknown')),self.release,True)
        with self.assertRaises(ValueError):
            cloud.replacement(dict(self.draft,pricing={'priceId':'Tier1'}),self.published,'a.msix')
        with self.assertRaises(ValueError):
            cloud.replacement(dict(self.draft,targetPublishMode='Manual'),self.published,'a.msix')

    def test_no_redirected_upload(self):

        with self.assertRaises(ValueError):
            actual_upload('https://untrusted.invalid/?test',None)

    def test_safe_diagnostics(self):
        with patch.object(cloud, 'HTTPSConnection') as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 403
            response.read.return_value = b'{"code":"Forbidden","message":"private"}'
            with self.assertRaisesRegex(RuntimeError, '^Store product HTTP 403 during GET Forbidden$'):
                cloud.request(cloud.ROOT + '?private', stage='Store product')
            response.read.return_value = b'{"code":"private"}'
            with self.assertRaisesRegex(RuntimeError, '^Store product HTTP 403 during GET$'):
                cloud.request(cloud.ROOT, stage='Store product')


actual_upload = cloud.upload
