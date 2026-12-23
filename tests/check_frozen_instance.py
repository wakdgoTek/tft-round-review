"""Run on an isolated Windows build worker after packaging, before publishing."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from windows_instance import Signal, launch_helper, signal_name


class CancelInstall(Exception):
    pass


def check(binary):
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        env = {**os.environ, 'LOCALAPPDATA': name, 'PYINSTALLER_RESET_ENVIRONMENT': '1'}
        with Signal(signal_name(root / 'TftRoundReview', 'desktop')) as owner:
            if owner.existing:
                raise RuntimeError('Expected a new test session')
            subprocess.run([str(binary), '--port', '0', '--no-browser'], timeout=35,
                           check=True, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
            if not owner.poll():
                raise RuntimeError('Duplicate EXE did not notify the first session')

            # Exercise the real one-file bootloader and the cancellation path.
            # Never stage an actual installation or launch a real recorder here.
            stage = Path(tempfile.mkdtemp(prefix='.tft-review-update-', dir=root))
            helper = stage / 'apply.exe'
            shutil.copyfile(binary, helper)
            child = None

            def spawn():
                nonlocal child
                child = subprocess.Popen([str(helper), '--apply-update'], env=env,
                                         creationflags=subprocess.CREATE_NO_WINDOW)
                return child

            def game_started():
                raise CancelInstall()

            try:
                launch_helper(stage, spawn, game_started)
            except CancelInstall:
                if child.wait(timeout=10) != 1:
                    raise RuntimeError('Cancelled helper failed to exit cleanly')
            else:
                raise RuntimeError('An update was committed after cancellation')


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve(strict=True))
