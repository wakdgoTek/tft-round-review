"""One desktop per Windows user session. No persistent lock file or listener."""

import ctypes
import hashlib
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path


def signal_name(root, purpose):
    identity = os.path.normcase(str(Path(root).resolve()))
    key = hashlib.sha256(identity.encode('utf-8')).hexdigest()[:32]
    return f'Local\\HexNote-{key}-{purpose}'


class Signal:
    """An auto-reset event also acts as a lease until its last handle closes."""

    def __init__(self, name):
        api = self.api = ctypes.WinDLL('kernel32', use_last_error=True)
        api.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
        api.CreateEventW.restype = wintypes.HANDLE
        api.SetEvent.argtypes = (wintypes.HANDLE,)
        api.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        api.WaitForSingleObject.restype = wintypes.DWORD
        api.CloseHandle.argtypes = (wintypes.HANDLE,)
        ctypes.set_last_error(0)
        self.handle = api.CreateEventW(None, False, False, name)
        error = ctypes.get_last_error()
        if not self.handle:
            raise ctypes.WinError(error)
        self.existing = error == 183  # ERROR_ALREADY_EXISTS

    def send(self):
        if not self.api.SetEvent(self.handle):
            raise ctypes.WinError(ctypes.get_last_error())

    def poll(self, milliseconds=0):
        result = self.api.WaitForSingleObject(self.handle, milliseconds)
        if result == 258:  # WAIT_TIMEOUT
            return False
        if result != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        return True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.api.CloseHandle(self.handle)


def launch_helper(stage, spawn, check_idle, timeout=30):
    # Keep the desktop open until the extracted helper holds its own lease.
    # A helper that starts late cannot apply a cancelled or timed-out update.
    with Signal(signal_name(stage, 'ready')) as ready, Signal(signal_name(stage, 'commit')) as commit:
        if ready.existing or commit.existing:
            raise OSError('Update handshake already exists')
        child = spawn()
        deadline = time.monotonic() + timeout
        while not ready.poll(100):
            if child.poll() is not None or time.monotonic() >= deadline:
                raise OSError('Update helper did not start')
        try:
            check_idle()
        except Exception:
            # Tell the waiting child to exit before the caller removes staging files.
            with Signal(signal_name(stage, 'cancel')) as cancel:
                cancel.send()
                commit.send()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            raise
        commit.send()


def helper_authorized(stage):
    with Signal(signal_name(stage, 'ready')) as ready, Signal(signal_name(stage, 'commit')) as commit:
        if not ready.existing or not commit.existing:
            return False
        with Signal(signal_name(stage, 'cancel')) as cancel:
            ready.send()
            return commit.poll(35_000) and not cancel.poll()
