import ctypes
from ctypes import wintypes
from pathlib import Path
import threading
import time
import tkinter as tk
from urllib.parse import urlsplit
import webbrowser

from app import APP_NAME
from overlay import DeckOverlay
from updater import CHECK_INTERVAL_MS


APP_USER_MODEL_ID = 'TftRoundReview.Desktop'
SHCNE_UPDATEITEM = 0x00002000
SHCNF_PATHW = 0x0005


def set_app_identity():
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)


def refresh_shell_icon(target):
    ctypes.windll.shell32.SHChangeNotify(SHCNE_UPDATEITEM, SHCNF_PATHW, ctypes.c_wchar_p(str(target)), None)


def is_installed(target):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\TFT-Round-Review') as key:
            directory, _ = winreg.QueryValueEx(key, 'InstallPath')
        return target.parent == Path(directory).resolve()
    except (OSError, TypeError, ValueError):
        return False


def style_title_bar(hwnd):
    # Native caption, hit testing, snap and system buttons remain Windows-owned.
    try:
        set_attr = ctypes.WinDLL('dwmapi').DwmSetWindowAttribute
        set_attr.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        set_attr.restype = ctypes.c_long
        def apply(attribute, number):
            value = wintypes.DWORD(number)
            return set_attr(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
        if apply(20, 1) != 0:
            apply(19, 1)  # earlier Windows 10 builds
        # Windows 11 caption and text colors are COLORREF (BGR).
        apply(35, 0x241311)
        apply(36, 0xFFF6F4)
    except (AttributeError, OSError):
        pass  # Unsupported systems retain their native caption.


def allow_close(recorder, phase, confirm):
    if phase == 'downloading':
        return False
    if not recorder or phase == 'restarting':
        return True
    warning = recorder.close_warning()
    return not warning or confirm(warning + '\n\n그래도 헥스노트를 종료할까요?')


def confirm_exit(hwnd, message):
    prompt = ctypes.WinDLL('user32').MessageBoxW
    prompt.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    prompt.restype = ctypes.c_int
    # Yes/No, warning icon, default to No. Only an explicit Yes exits.
    return prompt(hwnd, message, APP_NAME, 0x04 | 0x30 | 0x100) == 6


def show_native_window(server, url, updater, recorder, data_dir, icon):
    import webview

    focused = threading.Event()
    stopped = threading.Event()
    toggle_overlay = threading.Event()
    unsuccessful = threading.Event()
    hwnd = None
    overlay_thread = None
    user32 = ctypes.WinDLL('user32')
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    origin = urlsplit(url).netloc

    def is_minimized():
        return bool(hwnd and user32.IsIconic(hwnd))

    def monitor_overlay():
        root = tk.Tk()
        root.withdraw()
        def game_ended():
            if hwnd and not stopped.is_set() and not is_minimized():
                user32.ShowWindowAsync(hwnd, 7)  # SW_SHOWMINNOACTIVE, keep the review worker running

        overlay = DeckOverlay(root, server.tft_stats, focused.set, data_dir, on_game_exit=game_ended, recorder=recorder)

        def poll():
            if stopped.is_set():
                overlay.stop()
                root.quit()
                return
            if toggle_overlay.is_set():
                toggle_overlay.clear()
                overlay.toggle()
            root.after(250, poll)

        root.after(250, poll)
        try:
            root.mainloop()
        finally:
            overlay.stop()
            root.destroy()
            del overlay, root

    def monitor_app():
        nonlocal overlay_thread
        next_check = time.monotonic() + CHECK_INTERVAL_MS / 1000
        while not stopped.wait(0.25):
            state = updater.snapshot()
            if hwnd and (unsuccessful.is_set() or state['phase'] == 'restarting'):
                window.destroy()
                return
            if hwnd and recorder and overlay_thread is None and not state['automatic']:
                recorder.start()
                overlay_thread = threading.Thread(target=monitor_overlay, daemon=True)
                overlay_thread.start()
            if hwnd and server.activation and server.activation.poll():
                focused.set()
            if hwnd and focused.is_set():
                focused.clear()
                if is_minimized():
                    user32.ShowWindowAsync(hwnd, 9)
                user32.SetForegroundWindow(hwnd)
            if time.monotonic() >= next_check:
                updater.check()
                next_check = time.monotonic() + CHECK_INTERVAL_MS / 1000

    def navigation_start(_sender, args):
        destination = urlsplit(str(args.Uri))
        if destination.scheme == 'http' and destination.netloc == origin:
            return
        args.Cancel = True
        if destination.scheme == 'https':
            threading.Thread(target=webbrowser.open, args=(str(args.Uri),), daemon=True).start()

    def initialize_control(_sender, args):
        if not args.IsSuccess:
            unsuccessful.set()

    def configure_window():
        nonlocal hwnd
        form = window.native
        form.webview.NavigationStarting += navigation_start
        form.webview.CoreWebView2InitializationCompleted += initialize_control
        hwnd = form.Handle.ToInt64()
        style_title_bar(hwnd)

    def supported_renderer(renderer):
        if renderer == 'edgechromium':
            return True
        unsuccessful.set()
        return False

    def close_control():
        if stopped.is_set():
            return True
        if not unsuccessful.is_set() and not allow_close(
                recorder, updater.snapshot()['phase'], lambda message: confirm_exit(hwnd, message)):
            return False
        stopped.set()
        if hwnd:
            control = window.native.webview
            control.NavigationStarting -= navigation_start
            control.CoreWebView2InitializationCompleted -= initialize_control
            control.Dispose()
        return True

    server.window_actions = {'browser': lambda: threading.Thread(
        target=webbrowser.open, args=(url,), daemon=True).start()}
    if recorder:
        server.window_actions['overlay'] = toggle_overlay.set
    webview.settings['ALLOW_FILE_URLS'] = False
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = False
    quiet = getattr(server, 'game_launch', False)
    window = webview.create_window(APP_NAME, url, width=1240, height=840,
                                   min_size=(640, 480), maximized=not quiet, minimized=quiet,
                                   background_color='#111324', text_select=True)
    window.events.initialized += supported_renderer
    window.events.before_show += configure_window
    window.events.closing += close_control
    server.show_window = focused.set

    try:
        webview.start(monitor_app, gui='edgechromium', private_mode=False, storage_path=str(data_dir / 'webview'), icon=str(icon))
    finally:
        stopped.set()
        server.show_window = None
        server.window_actions = {}
        if overlay_thread:
            overlay_thread.join(timeout=3)
    return not unsuccessful.is_set()
