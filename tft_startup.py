"""Installer-only, opt-in TFT auto-launch. No registry writes on import or read."""
import os
import shutil
import subprocess
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile

RUN = r'Software\Microsoft\Windows\CurrentVersion\Run'
VALUE = 'HexNoteTFT'
HELPER = 'HexNoteWatcher.exe'


class Startup:
    def __init__(self, target, bundle, registry=None, spawn=subprocess.Popen):
        if registry is None:
            import winreg as registry
        self.reg, self.spawn = registry, spawn
        self.source = Path(bundle) / HELPER
        self.helper = Path(target).parent / HELPER
        self.command = f'"{self.helper}"'
        self.lock = threading.Lock()

    def _current(self):
        try:
            with self.reg.OpenKey(self.reg.HKEY_CURRENT_USER, RUN) as key:
                return self.reg.QueryValueEx(key, VALUE)[0]
        except FileNotFoundError:
            return None

    def status(self):
        with self.lock:
            return self._current() == self.command and self.helper.is_file()

    def _install(self):
        if self.helper.is_file() and self.helper.read_bytes() == self.source.read_bytes():
            return
        with NamedTemporaryFile(dir=self.helper.parent, delete=False) as output:
            temp = Path(output.name)
        try:
            shutil.copyfile(self.source, temp)
            os.replace(temp, self.helper)
        finally:
            temp.unlink(missing_ok=True)

    def configure(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('자동 실행 설정을 확인해 주세요.')
        with self.lock:
            old = self._current()
            if old not in (None, self.command):
                raise OSError('Startup entry belongs to a different install')
            if not enabled and old is None:
                return False
            if enabled:
                if len(self.command) > 260:
                    raise OSError('Startup path too long')
                self._install()
            with self.reg.CreateKey(self.reg.HKEY_CURRENT_USER, RUN) as key:
                if not enabled:
                    self.reg.DeleteValue(key, VALUE)
                    return False
                self.reg.SetValueEx(key, VALUE, 0, self.reg.REG_SZ, self.command)
                try:
                    self.spawn([str(self.helper)], cwd=str(self.helper.parent), close_fds=True)
                except OSError:
                    if old is None:
                        self.reg.DeleteValue(key, VALUE)
                    raise
            return True
