import argparse
import json
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk
from urllib.error import URLError
from urllib.request import urlopen

import app
from recordings import Recorder
from tft_stats import TftStats
from overlay import DeckOverlay
from updater import CHECK_INTERVAL_MS, UpdateError, Updater, apply_update, cleanup_stage, load_manifest


APP_VERSION = (app.ROOT / 'VERSION').read_text(encoding='ascii').strip()


def start_server(port, app_updater=None, recorder=None):
    server = app.ThreadingHTTPServer(('127.0.0.1', port), app.ReviewHandler)
    server.app_updater = app_updater
    server.recorder = recorder
    server.tft_stats = TftStats(app.catalog.DATA_DIR, recorder)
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
        armory = json.loads(read_route(url, 'api/armory'))
        assert armory['items'] and armory['portraits']
        assert json.loads(read_route(url, 'api/recordings')) == {'available': False}
        assert json.loads(read_route(url, 'api/tft/overview?platform=KR'))['examples']['decks']
        if getattr(sys, 'frozen', False):
            from capture_windows import StageReader
            engine = StageReader()
            engine.close()
        assert json.loads(read_route(url, 'demo.json'))['boards']['own']['units']
    finally:
        server.shutdown()
        server.server_close()
        app.catalog.LOCAL, app.catalog.LEGACY = paths


def open_browser(url):
    threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()


def run_desktop(port, target, previous_error, open_on_launch=True):
    window = tk.Tk()
    window.withdraw()
    updater = Updater(target, APP_VERSION, port, previous_error)
    recorder = Recorder(app.catalog.DATA_DIR, lambda: app.catalog.load()['patchAtSync'], app.analyze_review) if target else None
    try:
        server, url = start_server(port, updater, recorder)
    except OSError:
        url = f'http://127.0.0.1:{port}/'
        try:
            running = json.loads(read_route(url, 'api/config')).get('app') == app.APP_ID
        except (OSError, URLError, ValueError):
            running = False
        if running:
            webbrowser.open(url)
        else:
            messagebox.showerror('TFT 라운드 복기', f'로컬 주소의 {port}번 포트를 다른 프로그램에서 사용 중입니다.', parent=window)
        window.destroy()
        return 0 if running else 1

    updater.port = server.server_port
    if recorder:
        recorder.start()
    overlay = None
    try:
        window.title('TFT 라운드 복기')
        window.resizable(False, False)
        icon_path = app.ROOT / 'TFT-Round-Review.ico'
        if icon_path.exists():
            window.iconbitmap(icon_path)
        panel = ttk.Frame(window, padding=18)
        panel.grid(sticky='nsew')
        ttk.Label(panel, text=f'TFT 라운드 복기 v{APP_VERSION}', font=('Malgun Gothic', 15, 'bold')).grid(columnspan=2, sticky='w')
        ttk.Label(panel, text='이 창을 닫으면 로컬 앱이 종료됩니다.').grid(columnspan=2, sticky='w', pady=(5, 0))
        ttk.Label(panel, text=url).grid(columnspan=2, sticky='w', pady=(3, 12))
        ttk.Button(panel, text='앱 열기', command=lambda: open_browser(url)).grid(row=3, column=0, sticky='w')
        stop_button = ttk.Button(panel, text='종료', command=window.destroy)
        stop_button.grid(row=3, column=1, sticky='e')
        if target:
            overlay = DeckOverlay(window, server.tft_stats, lambda: open_browser(url), app.catalog.DATA_DIR)
        update_text = tk.StringVar(value=previous_error)
        update_button = ttk.Button(panel, text='업데이트 확인', command=updater.check)
        if target:
            ttk.Label(panel, textvariable=update_text, wraplength=320).grid(row=4, columnspan=2, sticky='w', pady=(12, 5))
            update_button.grid(row=5, columnspan=2, sticky='w')
            overlay.settings_button(panel).grid(row=6, columnspan=2, sticky='w', pady=(8, 0))

        def periodic_check():
            updater.check()
            window.after(CHECK_INTERVAL_MS, periodic_check)

        def poll_update():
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

        window.deiconify()
        window.protocol('WM_DELETE_WINDOW', lambda: window.destroy() if updater.snapshot()['phase'] != 'downloading' else None)
        if target:
            window.after(16000 if previous_error else 0, periodic_check)
            window.after(0, poll_update)
        if open_on_launch:
            window.after(250, lambda: open_browser(url))
        window.mainloop()
    finally:
        if overlay:
            overlay.stop()
        if recorder:
            recorder.stop()
        server.shutdown()
        server.server_close()
    return 0


def main():
    parser = argparse.ArgumentParser(description='TFT 라운드 복기')
    parser.add_argument('--port', type=int, default=app.DEFAULT_PORT)
    parser.add_argument('--smoke-test', action='store_true')
    parser.add_argument('--no-browser', action='store_true')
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
    if args.apply_update and target:
        try:
            apply_update(target, APP_VERSION)
        except (OSError, ValueError, KeyError, TypeError, UpdateError) as error:
            message = str(error) if isinstance(error, UpdateError) else '업데이트를 적용하지 못했습니다. 앱을 다시 실행해 주세요.'
            messagebox.showerror('TFT 라운드 복기 업데이트', message)
            return 1
        return 0
    if target and args.cleanup_update and Path(args.cleanup_update).name == args.cleanup_update:
        try:
            stage = target.parent / args.cleanup_update
            if load_manifest(stage)['target'] == target.name:
                threading.Thread(target=cleanup_stage, args=(target, stage.name), daemon=True).start()
        except (OSError, ValueError, KeyError, TypeError, UpdateError):
            pass
    return run_desktop(args.port, target, args.update_error, not args.no_browser)


if __name__ == '__main__':
    raise SystemExit(main())
