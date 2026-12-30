from unittest import TestCase
from unittest.mock import patch, Mock
from store import resume_v0806 as recovery, cloud


class Resume(TestCase):
    def setUp(self):
        self.release = dict(id=499747831, tag_name=recovery.TAG, draft=False, prerelease=False,assets=[])
        self.app = dict(id=cloud.PRODUCT,packageIdentityName='hex',lastPublishedApplicationSubmission={'id':'42'},
                        pendingApplicationSubmission={'id':recovery.SUBMISSION})
        self.live = dict(id='42',status='Published',pricing={'priceId':'Free'},targetPublishMode='Immediate',
                         applicationPackages=[dict(version='1.0.0.0',fileStatus='Uploaded',architecture='X64')])
        self.package = 'HexNote-1.80.6.0-x64.msix'
        self.staged = cloud.replacement(dict(self.live,id=recovery.SUBMISSION,status='PendingCommit',
            fileUploadUrl='https://x.blob.core.windows.net/y?se=2099-01-01T00:00:00Z&sig=test'),self.live,self.package)
        self.staged['pricing']['isAdvancedPricingModel'] = True
        for ctx in (patch.dict('os.environ',STORE_IDENTITY='hex'),patch.object(cloud,'api',return_value=self.release),
                    patch.object(recovery,'prepare',return_value=dict(commit=recovery.SHA,package=self.package)),
                    patch.object(cloud,'upload')):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_only_original_commit_can_be_sent(self):
        call=Mock(side_effect=[self.app,self.live,dict(status='PendingCommit'),self.staged,self.app,self.staged,
                               self.app,self.staged,{},dict(status='CommitStarted')])
        self.assertIn('CommitStarted',recovery.resume(call,self.release))
        self.assertEqual([c.args for c in call.call_args_list if len(c.args)>1],
                         [('/submissions/'+recovery.SUBMISSION+'/commit','POST')])
        cloud.upload.assert_called_once()

    def test_other_draft_or_release_or_build_stops(self):
        for app,release in [(dict(self.app,pendingApplicationSubmission={'id':'1'}),self.release),
                            (self.app,dict(self.release,id=3)),(self.app,dict(self.release,prerelease=True))]:
            with self.assertRaises(ValueError):
                recovery.resume(Mock(return_value=app),release)
        recovery.prepare.return_value['commit']='other'
        with self.assertRaises(ValueError):
            recovery.resume(Mock(side_effect=[self.app,self.live,dict(status='PendingCommit'),self.staged]),self.release)
        cloud.upload.assert_not_called()
