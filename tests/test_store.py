import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

import desktop
import updater


class StoreTests(unittest.TestCase):
    def test_store_does_not_request_github_updates(self):
        with patch.object(updater, 'latest_release') as latest, patch.object(updater, 'stage_update') as stage:
            manager = updater.Updater(Path('app.exe'), '0.38.0', 8746, store=True)
            self.assertFalse(manager.check(install_automatically=True))
            self.assertFalse(manager.check())
            self.assertFalse(manager.install())
            self.assertEqual(manager.snapshot()['phase'], 'store')
            self.assertFalse(manager.snapshot()['autoInstallOnStart'])
            latest.assert_not_called()
            stage.assert_not_called()

    def test_packaged_process_rejects_update_helpers(self):
        with patch.object(desktop, 'packaged_install', return_value=True), patch.object(desktop, 'launch_once') as launch:
            for args in (['--apply-update'], ['--cleanup-update', 'example']):
                with patch.object(sys, 'argv', ['app.exe', *args]):
                    self.assertEqual(desktop.main(), 1)
            launch.assert_not_called()

    @unittest.skipUnless(sys.platform == 'win32', 'Windows identity query')
    def test_only_no_package_uses_exe_updater(self):
        with patch.object(sys, 'frozen', True, create=True), patch.object(
                desktop.ctypes.windll.kernel32, 'GetCurrentPackageFullName') as query:
            for code, expected in [(15700, False), (122, True), (0, True), (5, True)]:
                query.return_value = code
                self.assertEqual(desktop.packaged_install(), expected)

    def test_preview_package(self):
        root = ElementTree.parse(Path(__file__).resolve().parents[1]/'store'/'AppxManifest.xml').getroot()
        self.assertEqual(root.find('{*}Identity').get('Name'), 'HexNote.PackageTest')
        app = root.find('.//{*}Application')
        self.assertEqual(app.get('Executable'), updater.EXE_NAME)
        self.assertEqual(app.get('EntryPoint'), 'Windows.FullTrustApplication')
        self.assertEqual([x.get('Name') for x in root.findall('.//{*}Capability')], ['runFullTrust'])
