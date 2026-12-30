import argparse
import ctypes
import json
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk
from urllib.error import URLError
from urllib.request import Request, urlopen

import app
import game_window
import windows_instance
import tft_startup
from game_lifecycle import MatchLifecycle
from native_window import allow_close, is_installed, refresh_shell_icon, set_app_identity, show_native_window
from recordings import Recorder
from public_data import create_tft_stats
from overlay import DeckOverlay
from updater import CHECK_INTERVAL_MS, UpdateError, Updater, apply_update, cleanup_stage, load_manifest
from windows_credentials import WindowsCredential


APP_VERSION = (app.ROOT / 'VERSION').read_text(encoding='ascii').strip()


class DesktopServer(app.ThreadingHTTPServer):
    # Windows SO_REUSEADDR can let two servers share a port unpredictably.
    allow_reuse_address = sys.platform != 'win32'


def start_server(port, app_updater=None, recorder=None):
    server = DesktopServer(('127.0.0.1', port), app.ReviewHandler)
    server.app_updater = app_updater
    server.recorder = recorder
    server.tft_stats = create_tft_stats(app.catalog.DATA_DIR, recorder)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f'http://127.0.0.1:{server.server_port}/'


def read_route(url, route):
    with urlopen(url + route, timeout=3) as response:
        return response.read()


def smoke_test():
    paths = app.catalog.LOCAL, app.catalog.LEGACY
    app.catalog.LOCAL = app.catalog.LEGACY = app.catalog.BUNDLED
    server, url = start_server(0)
    try:
        for route, (filename, _content_type) in app.ASSETS.items():
            assert read_route(url, route.lstrip('/')) == (app.ROOT / filename).read_bytes()
        assert json.loads(read_route(url, 'api/config'))['app'] == app.APP_ID
        assert json.loads(read_route(url, 'api/app-update'))['phase'] == 'disabled'
        data = json.loads(read_route(url, 'api/catalog'))
        assert data['complete'] and len(data['units']) >= data['complete']
        import pose_classifier
        metadata = json.loads(pose_classifier.MODEL.read_bytes())
        assert pose_classifier.load(metadata['season'], metadata['version'])
        armory = json.loads(read_route(url, 'api/armory'))
        assert armory['items'] and armory['portraits']
        sample = next(iter(app.bundled_icons().values()))
        icon_data = read_route(url, sample.lstrip('/'))
        assert icon_data.startswith(b'\x89PNG')
        from PIL import Image
        with Image.open(app.ROOT / 'overlay-portraits.png') as portraits:
            assert portraits.info['set'] == str(data['set'])
            assert set(json.loads(portraits.info['roster'])) == {key for key, url in armory['portraits'].items() if url}
            portraits.verify()
        assert json.loads(read_route(url, 'api/recordings')) == {'available': False}
        assert json.loads(read_route(url, 'api/tft/overview?platform=KR'))['examples']['decks']
        if getattr(sys, 'frozen', False):
            # Exercise the bundled image path without a camera or a live match.
            import cv2
            import numpy as np
            icon = cv2.imdecode(np.frombuffer(icon_data, dtype=np.uint8), cv2.IMREAD_COLOR)
            assert icon is not None and cv2.resize(icon, (32, 32)).shape == (32, 32, 3)
            # Capture is lazy so the HUD reader can run on its own.
            from windows_capture import WindowsCapture
            assert callable(WindowsCapture)
            from capture_windows import StageReader
            engine = StageReader()
            engine.close()
        assert json.loads(read_route(url, 'demo.json'))['boards']['own']['units']
        context = json.loads(read_route(url, 'api/experiment/example'))
        example = json.loads(read_route(url, 'experiment-demo.json'))
        assert context['rulesRevision'] and context['armory']['combatRevision'] == example['itemRevision']
        assert context['catalog']['dataRevision'] == example['catalogRevision']
    finally:
        server.shutdown()
        server.server_close()
        app.catalog.LOCAL, app.catalog.LEGACY = paths


def open_browser(url):
    threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()


def update_hold(recorder):
    # A game can already be running before the recorder starts on app launch.
    with recorder.lock:
        if recorder.active or recorder.current_match_id:
            return '경기를 기록하고 있어요. 경기 종료 후 업데이트해 주세요.'
        if recorder.review_busy():
            return '복기를 분석하거나 저장하고 있어요. 완료 후 업데이트해 주세요.'
        if recorder.vault and recorder.vault.busy:
            return '로그인을 마친 뒤 업데이트해 주세요.'
    try:
        hwnd = game_window.find_tft_window()
        if not hwnd:
            return ''
        session = game_window.window_session(hwnd)
        if session:
            log = recorder.root.parent.parent / 'TFT' / 'Saved' / 'Logs' / 'TFT.log'
            lifecycle = MatchLifecycle(log)
            phase, _ = lifecycle.poll(session)
            if phase == 'lobby' and lifecycle.lobby_phase == b'Matchmaking':
                return '매칭 중에는 설치를 미뤄요. 매칭을 취소하거나 경기가 끝난 뒤 다시 시도해 주세요.'
            if phase == 'lobby':
                return ''
            if phase == 'game':
                return 'TFT 경기 중에는 업데이트를 미룹니다. 경기 종료 후 다시 시도해 주세요.'
    except (OSError, ValueError):
        pass
    return 'TFT 상태를 확인할 수 없어 설치를 미뤘어요. 홈 화면이 뜨면 다시 시도해 주세요. 계속되면 TFT를 종료한 뒤 업데이트해 주세요.'


def packaged_install():
    # Query the running process, not the install path or a user-editable flag.
    if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
        return False
    size = ctypes.c_uint32()
    result = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(size), None)
    # Only APPMODEL_ERROR_NO_PACKAGE authorizes the classic self-updater.
    return result != 15700


def run_desktop(port, target, previous_error, open_on_launch=True, browser_mode=False, activation=None,
                game_launch=False):
    store = packaged_install()
    auto_install = bool(target and not store and is_installed(target))
    updater = Updater(target, APP_VERSION, port, previous_error, browser_mode=browser_mode,
                      auto_install_on_start=auto_install, store=store)
    def review_recording(payload, key):
        local, cloud = payload.get('local', False), payload.get('cloud', False)
        tiers = None if local or cloud else server.tft_stats.tiers('KR')
        return app.analyze_review(payload, key, recorded=True, tiers=tiers, local=local, cloud=cloud,
                                  builtin=payload.get('builtin', False))

    recorder = Recorder(app.catalog.DATA_DIR, lambda: app.catalog.load()['patchAtSync'], review_recording,
                        WindowsCredential(), volatile=True,
                        vault_credentials=WindowsCredential('HexNote.Vault.v1')) if target else None
    if recorder:
        updater.install_hold = lambda: update_hold(recorder)
    try:
        server, url = start_server(port, updater, recorder)
    except OSError:
        if game_launch:
            return 1
        url = f'http://127.0.0.1:{port}/'
        try:
            running = json.loads(read_route(url, 'api/config')).get('app') == app.APP_ID
        except (OSError, URLError, ValueError):
            running = False
        if running:
            try:
                origin = url.rstrip('/')
                request = Request(url + 'api/window', data=b'{}', headers={'Origin': origin, 'Content-Type': 'application/json'})
                with urlopen(request, timeout=3):
                    pass
            except (OSError, URLError):
                if open_on_launch:
                    webbrowser.open(url)
        else:
            window = tk.Tk()
            window.withdraw()
            messagebox.showerror(app.APP_NAME, f'로컬 주소의 {port}번 포트를 다른 프로그램에서 사용 중입니다.', parent=window)
            window.destroy()
        return 0 if running else 1

    server.activation = activation
    server.game_launch = game_launch
    server.startup = tft_startup.Startup(target, app.ROOT) if auto_install else None
    updater.port = server.server_port
    try:
        if target and not store and not previous_error and not game_launch:
            updater.check(install_automatically=auto_install)
        if target and not browser_mode:
            try:
                if show_native_window(server, url, updater, recorder, app.catalog.DATA_DIR, app.ROOT / 'TFT-Round-Review.ico'):
                    return 0
            except (ImportError, OSError):
                pass
        updater.browser_mode = True
        return run_browser_window(server, url, updater, recorder, open_on_launch)
    finally:
        if recorder:
            recorder.stop()
        app.local_ai.stop()
        server.shutdown()
        server.server_close()


def run_browser_window(server, url, updater, recorder, open_on_launch):
    window = tk.Tk()
    window.withdraw()
    server.show_window = lambda: open_browser(url)
    if recorder:
        recorder.start()
    overlay = None
    try:
        window.title(app.APP_NAME)
        window.resizable(False, False)
        icon_path = app.ROOT / 'TFT-Round-Review.ico'
        if icon_path.exists():
            window.iconbitmap(icon_path)
        panel = ttk.Frame(window, padding=18)
        panel.grid(sticky='nsew')
        ttk.Label(panel, text=f'{app.APP_NAME} v{APP_VERSION}', font=('Malgun Gothic', 15, 'bold')).grid(columnspan=2, sticky='w')
        ttk.Label(panel, text='이 창을 닫으면 로컬 앱이 종료됩니다.').grid(columnspan=2, sticky='w', pady=(5, 0))
        ttk.Label(panel, text=url).grid(columnspan=2, sticky='w', pady=(3, 12))
        ttk.Button(panel, text='앱 열기', command=lambda: open_browser(url)).grid(row=3, column=0, sticky='w')
        def request_exit():
            def confirm(message):
                return messagebox.askyesno(app.APP_NAME, message, parent=window, default='no', icon='warning')
            if allow_close(recorder, updater.snapshot()['phase'], confirm):
                window.destroy()

        stop_button = ttk.Button(panel, text='종료', command=request_exit)
        stop_button.grid(row=3, column=1, sticky='e')
        if recorder:
            overlay = DeckOverlay(window, server.tft_stats, lambda: open_browser(url), app.catalog.DATA_DIR, recorder=recorder)
        update_text = tk.StringVar(value=updater.snapshot()['message'])
        update_button = ttk.Button(panel, text='업데이트 확인', command=updater.check)
        if recorder:
            ttk.Label(panel, textvariable=update_text, wraplength=320).grid(row=4, columnspan=2, sticky='w', pady=(12, 5))
            if updater.snapshot()['phase'] != 'store':
                update_button.grid(row=5, columnspan=2, sticky='w')
            overlay.settings_button(panel).grid(row=6, columnspan=2, sticky='w', pady=(8, 0))

        def periodic_check():
            updater.check()
            window.after(CHECK_INTERVAL_MS, periodic_check)

        def poll_update():
            if server.activation and server.activation.poll():
                window.deiconify()
                window.lift()
                open_browser(url)
            state = updater.snapshot()
            phase = state['phase']
            label = state['message']
            if phase == 'downloading':
                label = f"{label} {state['progress']}%"
            if phase == 'restarting':
                window.destroy()
                return
            update_text.set(label)
            stop_button.configure(state='disabled' if phase == 'downloading' else 'normal')
            if phase == 'available':
                update_button.configure(text=f"v{state['latest']} 업데이트", state='normal', command=updater.install)
            else:
                update_button.configure(text='업데이트 확인', state='disabled' if phase in ('checking', 'downloading') else 'normal', command=updater.check)
            window.after(350, poll_update)

        if getattr(server, 'game_launch', False):
            window.iconify()
        else:
            window.deiconify()
        window.protocol('WM_DELETE_WINDOW', request_exit)
        if recorder:
            window.after(CHECK_INTERVAL_MS, periodic_check)
            window.after(0, poll_update)
        if open_on_launch:
            window.after(250, lambda: open_browser(url))
        window.mainloop()
    finally:
        if overlay:
            overlay.stop()
    return 0


def launch_once(target, args):
    game_launch = getattr(args, 'tft_launch', False)
    # Portable and installed copies share recordings and must not start two
    # capture threads, even on distinct ports. Smoke tests skip this path.
    name = windows_instance.signal_name(app.catalog.DATA_DIR, 'desktop')
    deadline = time.monotonic() + (4 if args.cleanup_update else 0)
    while True:
        with windows_instance.Signal(name) as activation:
            if not activation.existing:
                if not packaged_install():
                    set_app_identity()
                return run_desktop(args.port, target, args.update_error, not args.no_browser and not game_launch,
                                   args.browser, activation, game_launch=game_launch)
            if game_launch:
                return 0
            if time.monotonic() >= deadline:
                activation.send()
                return 0
        # The installer helper briefly holds the last lease after spawning us.
        time.sleep(0.08)


def main():
    parser = argparse.ArgumentParser(description=app.APP_NAME)
    parser.add_argument('--port', type=int, default=app.DEFAULT_PORT)
    parser.add_argument('--smoke-test', action='store_true')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--tft-launch', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--browser', action='store_true', help='기본 브라우저에서 열기')
    parser.add_argument('--expected-version', help=argparse.SUPPRESS)
    parser.add_argument('--apply-update', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--cleanup-update', help=argparse.SUPPRESS)
    parser.add_argument('--update-error', default='', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.smoke_test:
        if args.expected_version and args.expected_version != APP_VERSION:
            return 1
        smoke_test()
        return 0
    target = Path(sys.executable).resolve() if getattr(sys, 'frozen', False) else None
    if packaged_install() and (args.apply_update or args.cleanup_update):
        return 1
    if args.apply_update and target:
        try:
            name = windows_instance.signal_name(app.catalog.DATA_DIR, 'desktop')
            with windows_instance.Signal(name) as lease:
                if not lease.existing or not windows_instance.helper_authorized(target.parent):
                    return 1
                apply_update(target, APP_VERSION)
        except (OSError, ValueError, KeyError, TypeError, UpdateError) as error:
            message = str(error) if isinstance(error, UpdateError) else '업데이트를 적용하지 못했습니다. 앱을 다시 실행해 주세요.'
            messagebox.showerror(f'{app.APP_NAME} 업데이트', message)
            return 1
        return 0
    if target and args.cleanup_update and Path(args.cleanup_update).name == args.cleanup_update:
        try:
            stage = target.parent / args.cleanup_update
            if load_manifest(stage)['target'] == target.name:
                refresh_shell_icon(target)
                threading.Thread(target=cleanup_stage, args=(target, stage.name), daemon=True).start()
        except (OSError, ValueError, KeyError, TypeError, UpdateError):
            pass
    if target:
        return launch_once(target, args)
    return run_desktop(args.port, target, args.update_error, not args.no_browser, args.browser)


if __name__ == '__main__':
    raise SystemExit(main())
