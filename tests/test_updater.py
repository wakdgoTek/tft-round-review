import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import updater


class UpdateReleaseTests(unittest.TestCase):
    def setUp(self):
        self.payload = b'example executable'
        self.digest = hashlib.sha256(self.payload).hexdigest()
        self.metadata = {'tag_name': 'v0.10.0', 'draft': False, 'prerelease': False,
                         'assets': [{'name': updater.EXE_NAME, 'state': 'uploaded', 'size': len(self.payload),
                                     'digest': 'sha256:' + self.digest,
                                     'browser_download_url': f'{updater.RELEASE_URL}/download/v0.10.0/{updater.EXE_NAME}'}]}

    def test_only_newer_stable_releases_are_offered(self):
        self.assertEqual(updater.release_candidate(self.metadata, '0.9.0').version, '0.10.0')
        self.assertIsNone(updater.release_candidate(self.metadata, '0.11.0'))
        self.assertIsNone(updater.release_candidate(dict(self.metadata, draft=True), '0.9.0'))
        self.assertIsNone(updater.release_candidate(dict(self.metadata, prerelease=True), '0.9.0'))

    def test_rejects_external_exe_and_missing_digest(self):
        asset = self.metadata['assets'][0]
        original = asset['browser_download_url']
        asset['browser_download_url'] = 'https://example.net/update.exe'
        with self.assertRaises(updater.UpdateError):
            updater.release_candidate(self.metadata, '0.9.0')
        asset['browser_download_url'] = original
        asset['digest'] = None
        with self.assertRaises(updater.UpdateError):
            updater.release_candidate(self.metadata, '0.9.0')

    def test_size_and_digest_are_checked(self):
        release = updater.release_candidate(self.metadata, '0.9.0')
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            for name, payload in [('short', self.payload[:-1]), ('oversized', self.payload + b'!'),
                                  ('same_size_bad_digest', self.payload[:-1] + b'!')]:
                with self.subTest(name=name), patch.object(updater, 'open_github', return_value=io.BytesIO(payload)):
                    with self.assertRaises(updater.UpdateError):
                        updater.download_release(release, output / name, lambda _progress: None)
            with patch.object(updater, 'open_github', return_value=io.BytesIO(self.payload)):
                updater.download_release(release, output / 'valid', lambda _progress: None)
            self.assertEqual((output / 'valid').read_bytes(), self.payload)
