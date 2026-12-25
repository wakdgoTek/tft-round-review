import asyncio
import ctypes
import queue
import re
import threading
import time
from ctypes import wintypes

from game_window import find_tft_window, window_session

from PIL import Image, ImageOps
import round_hud

try:
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import Buffer
except (ImportError, OSError, RuntimeError):
    # A missing Windows OCR language or runtime must not disable capture.
    OcrEngine = None


FRAME_INTERVAL = 1.15
STAGE = re.compile(r'(?<!\d)([1-9])\s*[-‐‑–]\s*([1-9])(?!\d)')
COUNTDOWN = re.compile(r'(?<!\d)0\s*([0-9](?:\s*[0-9])?)\s*[\^⌃]')


def frame_rgb(frame):
    # Decode into independent PIL storage while the native frame is valid.
    # Avoid a second full-size BGRA copy unless rows contain padding.
    view = memoryview(frame.frame_buffer)
    if not view.c_contiguous:
        # windows-capture exposes a NumPy H×W×4 view. Copy rows natively,
        # avoiding memoryview.tobytes() walking every strided pixel.
        view = memoryview(frame.frame_buffer.copy())
    raw = view.cast('B')
    return Image.frombytes('RGB', (frame.width, frame.height), raw, 'raw', 'BGRX')


class WindowFrames:
    def __init__(self, hwnd):
        from windows_capture import WindowsCapture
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
            image = frame_rgb(frame)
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
    if len(stages) == 1:
        stage, = stages
        if stage[-1] <= ('4' if stage[0] == '1' else '7'):
            return stage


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
            self.engine = OcrEngine.try_create_from_user_profile_languages() if OcrEngine else None
        except (OSError, RuntimeError, ValueError):
            self.engine = None
        self.loop = asyncio.new_event_loop() if self.engine else None
        self.confirmed = None
        self.confirmations = 0
        self.last_check = 0
        self.last_clock = None

    async def _read(self, bitmap):
        return (await self.engine.recognize_async(bitmap)).text

    def read(self, image):
        label = round_hud.stage_number(image)
        timer = round_hud.countdown(image, label) if label else None
        if not self.engine:
            return label, timer

        # Read both fields afresh. Only skip OS OCR inside an established
        # round, after two independent agreements. Recheck transitions,
        # missing digits, timer jumps, window changes and long gaps.
        now = time.monotonic()
        key = (label, image.size)
        if (label and self.confirmations >= 2 and self.confirmed == key
                and now - self.last_check < 8 and timer is not None
                and self.last_clock is not None and 0 <= self.last_clock - timer <= 3):
            self.last_clock = timer
            return label, timer

        try:
            stage, remaining = self._ocr(image)
        except (OSError, RuntimeError, ValueError, ImportError):
            stage, remaining = None, None
        if stage and stage == label and (remaining is None or remaining == timer):
            consecutive = self.confirmed == key and now - self.last_check < 8
            self.confirmations = min(2, self.confirmations + 1) if consecutive else 1
            self.confirmed = key
        else:
            self.confirmations = 0
            self.confirmed = None
        self.last_check = now
        self.last_clock = timer
        if remaining is None:
            remaining = round_hud.countdown(image, stage) if stage and stage != label else timer
        return stage or label, remaining

    def _ocr(self, image):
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
        if self.loop:
            self.loop.close()
