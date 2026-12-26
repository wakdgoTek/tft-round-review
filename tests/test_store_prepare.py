from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile
import hashlib

from store.prepare import EXE, WORKFLOW, REPO, eligible, plan, stage, verify


class ReleaseTests(TestCase):
    def test_queue_and_version_order(self):
        self.assertEqual(plan('v0.67.1', '1.0.0.0', True), ('hold', '1.67.1.0'))
        self.assertEqual(plan('v0.67.1', '1.67.0.0', False), ('ready', '1.67.1.0'))
        self.assertEqual(plan('v1.0.0', '1.99.2.0', False), ('ready', '2.0.0.0'))
        for v in ['1.66.0.0', '1.66.1.0', '2.0.0.0']:
            self.assertEqual(plan('v0.66.0', v, False)[0], 'current')

    def test_invalid_versions(self):
        for v in ['v1.2', 'v1.2.0-beta', 'v01.3.1', 'v65535.0.0', 'v1.65536.0', '1.2.3']:
            with self.assertRaises(ValueError):
                plan(v, '0.0.0.0', False)

    def test_only_trusted_successful_build(self):
        run = dict(path=WORKFLOW, event='push', head_branch='feature/round-experiment-p0',
                   head_sha='abc', conclusion='success', head_repository={'full_name': REPO})
        for branch in ['main', 'feature/round-experiment-p0', 'v0.66.0']:
            self.assertTrue(eligible(dict(run, head_branch=branch), 'abc', 'v0.66.0'))
        for k, v in [('path', 'other'), ('event', 'pull_request'), ('head_sha', 'def'),
                     ('head_repository', {'full_name':'another/repo'}), ('head_branch', 'v0.63.0'),
                     ('conclusion', 'failure')]:
            self.assertFalse(eligible({**run, k:v}, 'abc', 'v0.66.0'))

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.package=self.root/'original.msix'
        self.identity=dict(STORE_IDENTITY='test.app', STORE_PUBLISHER='CN=Test', STORE_APP_NAME='Sample',
                           STORE_PUBLISHER_NAME='Example')
        self.digest='sha256:'+hashlib.sha256(b'published').hexdigest()
        with ZipFile(self.package,'w') as z:
            z.writestr('AppxManifest.xml', '''<Package xmlns="urn:example">
                <Identity Name="test.app" Publisher="CN=Test" Version="1.66.0.0" ProcessorArchitecture="x64"/>
                <Properties><DisplayName>Sample</DisplayName><PublisherDisplayName>Example</PublisherDisplayName></Properties>
                <Applications><Application Executable="TFT-Round-Review.exe"/></Applications></Package>''')
            z.writestr(EXE, b'published')

    def test_mismatch_blocks_upload(self):
        for version, identity, digest in [('1.65.0.0', self.identity, self.digest),
                ('1.66.0.0',dict(self.identity,STORE_PUBLISHER='CN=Other'),self.digest),
                ('1.66.0.0',self.identity,'sha256:'+'0'*64)]:
            with self.assertRaises(ValueError):
                verify(self.package, version, identity, digest)

    def test_only_verified_zip_becomes_candidate(self):
        archive=self.root/'artifact.zip'
        name='HexNote-1.66.0.0-x64.msix'
        dest=self.root/'out'
        def run(digest):
            return stage(archive, {'digest':digest}, '1.66.0.0', self.identity, self.digest, dest)
        with ZipFile(archive,'w') as z:
            z.write(self.package,name)
        with self.assertRaises(ValueError):
            run('wrong')
        self.assertFalse(dest.exists())
        candidate=run('sha256:'+hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertEqual(candidate.read_bytes(),self.package.read_bytes())
        with ZipFile(archive,'a') as z:
            z.writestr('../evil.msix',b'')
        with self.assertRaises(ValueError):
            run('sha256:'+hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertEqual(candidate.read_bytes(),self.package.read_bytes())
