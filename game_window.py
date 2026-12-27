"""Lightweight TFT window identification, without starting capture or loading OCR."""

import ctypes
from ctypes import wintypes
from pathlib import PureWindowsPath


GAME_EXE = 'tftclient-win64-shipping.exe'


def overlay_probe():
    """Report a visible game, a hidden window (None), or a closed window."""
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.IsWindow.argtypes = user.IsIconic.argtypes = (wintypes.HWND,)
    previous = None

    def read():
        nonlocal previous
        hwnd = find_tft_window()
        if hwnd:
            previous = hwnd
            return None if user.IsIconic(hwnd) else True
        # Minimize, Alt+Tab or a temporary resize need not mean a game exit.
        if previous and user.IsWindow(previous):
            return None
        previous = None
        return False

    return read


def find_tft_window():
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)
    user.IsWindowVisible.argtypes = (wintypes.HWND,)
    user.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    windows = []

    @callback_type
    def inspect(hwnd, _data):
        bounds = wintypes.RECT()
        if not user.IsWindowVisible(hwnd) or not user.GetClientRect(hwnd, ctypes.byref(bounds)):
            return True
        if bounds.right < 640 or bounds.bottom < 360:
            return True
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel.OpenProcess(0x1000, False, pid.value)
        if not process:
            return True
        try:
            name = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(name))
            if kernel.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(size)):
                if PureWindowsPath(name.value).name.lower() == GAME_EXE:
                    windows.append((bounds.right * bounds.bottom, hwnd))
        finally:
            kernel.CloseHandle(process)
        return True

    user.EnumWindows(inspect, 0)
    return max(windows)[1] if windows else None


def window_session(hwnd):
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = kernel.OpenProcess(0x1000, False, pid.value)
    if not process:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(process, *(ctypes.byref(stamp) for stamp in times)):
            return None
        created = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        return f'{pid.value}:{created}'
    finally:
        kernel.CloseHandle(process)
