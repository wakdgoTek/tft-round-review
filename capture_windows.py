import asyncio
import ctypes
import queue
import re
import threading
import time
from ctypes import wintypes
from pathlib import PureWindowsPath

from PIL import Image, ImageOps
from windows_capture import WindowsCapture
from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import Buffer


FRAME_INTERVAL = 1.15
GAME_EXE = 'tftclient-win64-shipping.exe'
STAGE = re.compile(r'(?<!\d)([1-9])\s*[-‐‑–]\s*([1-9])(?!\d)')
COUNTDOWN = re.compile(r'(?<!\d)0\s*([0-9](?:\s*[0-9])?)\s*[\^⌃]')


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


class WindowFrames:
    def __init__(self, hwnd):
        self.queue = queue.Queue(maxsize=1)
        self.ended = threading.Event()
        self.hwnd = hwnd
        self.is_window = ctypes.WinDLL('user32').IsWindow
        self.is_window.argtypes = (wintypes.HWND,)
        self.last_frame = -FRAME_INTERVAL
        capture = WindowsCapture(window_hwnd=hwnd, cursor_capture=False, minimum_update_interval=500)

        @capture.event
        def on_frame_arrived(frame, _control):
            now = time.monotonic()
            if now - self.last_frame < FRAME_INTERVAL or self.queue.full():
                return
            if frame.width < 640 or frame.height < 360:
                return
            self.last_frame = now
            image = Image.frombytes('RGB', (frame.width, frame.height), frame.frame_buffer.tobytes(), 'raw', 'BGRX')
            self.queue.put_nowait((now, image))

        @capture.event
        def on_closed():
            self.ended.set()

        self.capture = capture
        self.control = capture.start_free_threaded()

    def read(self, timeout):
        try:
            return self.queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def closed(self):
        return self.ended.is_set() or self.control.is_finished() or not self.is_window(self.hwnd)

    def close(self):
        if not self.control.is_finished():
            self.control.stop()


def stage_text(value):
    stages = {f'{left}-{right}' for left, right in STAGE.findall(value)}
    return next(iter(stages)) if len(stages) == 1 else None


def countdown_text(value):
    times = {int(''.join(match.split())) for match in COUNTDOWN.findall(value)}
    return next(iter(times)) if len(times) == 1 else None


def round_strip(image):
    # The HUD is centered and scales with viewport height. Its stage-1 strip
    # is shorter. Compose both digit locations into one small OCR request.
    width, height = image.size
    strip = Image.new('L', (625, 54))
    for offset, half_width, left in ((-.164, .021, 8), (-.113, .021, 108),
                                    (.175, .042, 225), (.120, .038, 410)):
        center = width / 2 + height * offset
        part = image.crop((round(center - height * half_width), round(height * .003),
                           round(center + height * half_width), round(height * .031)))
        part = ImageOps.autocontrast(part.convert('L'))
        strip.paste(part.resize((round(100 * half_width / .028), 50),
                                Image.Resampling.BICUBIC), (left, 2))
    return strip


class StageReader:
    def __init__(self):
        try:
            self.engine = OcrEngine.try_create_from_user_profile_languages()
        except OSError:
            self.engine = None
        self.loop = asyncio.new_event_loop()

    async def _read(self, bitmap):
        return (await self.engine.recognize_async(bitmap)).text

    def read(self, image):
        if not self.engine:
            return None, None
        compact = self._region_text(round_strip(image))
        # A small horizontal dash can be returned as a centered dot.
        stage = stage_text(compact.replace('•', '-').replace('·', '-'))
        if stage:
            return stage, countdown_text(compact)
        width, height = image.size
        region = image.crop((int(width * 0.26), 0, int(width * 0.74), int(height * 0.115)))
        text = self._region_text(region)
        # The second pass excludes floating nameplates below the HUD.
        clock_text = text if countdown_text(text) is not None else self._region_text(
            image.crop((int(width * 0.26), 0, int(width * 0.74), int(height * 0.075))))
        return stage_text(text) or stage_text(clock_text), countdown_text(clock_text)

    def _region_text(self, region):
        region = ImageOps.autocontrast(ImageOps.grayscale(region))
        if region.width < 1200:
            region = region.resize((region.width * 2, region.height * 2), Image.Resampling.BICUBIC)
        raw = region.tobytes()
        buffer = Buffer(len(raw))
        buffer.length = len(raw)
        memoryview(buffer).cast('B')[:] = raw
        bitmap = SoftwareBitmap(BitmapPixelFormat.GRAY8, region.width, region.height)
        try:
            bitmap.copy_from_buffer(buffer)
            return self.loop.run_until_complete(self._read(bitmap))
        except (OSError, ValueError, RuntimeError, ImportError):
            return ''
        finally:
            bitmap.close()

    def close(self):
        self.loop.close()
