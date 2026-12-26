from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from release_version import main, next_version
from store.prepare import plan
from updater import version_number


class ReleaseVersionTests(unittest.TestCase):
    def test_bumps_keep_app_and_store_monotonic(self):
        for level, expected, package in (
            ('patch', '0.78.10', '1.78.10.0'),
            ('minor', '0.79.0', '1.79.0.0'),
            ('major', '1.0.0', '2.0.0.0'),
        ):
            with self.subTest(level=level):
                value = next_version('0.78.9', level)
                self.assertEqual(value, expected)
                self.assertGreater(version_number(value), version_number('0.78.9'))
                self.assertEqual(plan('v' + value, '1.78.9.0', False), ('ready', package))

    def test_preview_is_read_only(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            path = Path(tmp) / 'VERSION'
            path.write_bytes(b'0.78.0\n')
            main(['patch'], path)
            self.assertEqual(path.read_bytes(), b'0.78.0\n')
            main(['patch', '--write'], path)
            self.assertEqual(path.read_bytes(), b'0.78.1\n')

    def test_invalid_or_overflow_rejected(self):
        for current, level in [('v0.78.0', 'minor'), ('0.1.65535', 'patch'),
                               ('65534.2.1', 'major'), ('0.65535.9', 'minor')]:
            with self.assertRaises(ValueError):
                next_version(current, level)
