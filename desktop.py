import argparse
import json
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk
from urllib.error import URLError
from urllib.request import urlopen

import app


def start_server(port):
    server = app.ThreadingHTTPServer(('127.0.0.1', port), app.ReviewHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f'http://127.0.0.1:{server.server_port}/'


def read_route(url, route):
    with urlopen(url + route, timeout=3) as response:
        return response.read()


def smoke_test():
    server, url = start_server(0)
    try:
        for route, (filename, _content_type) in app.ASSETS.items():
            assert read_route(url, route.lstrip('/')) == (app.ROOT / filename).read_bytes()
        assert json.loads(read_route(url, 'api/config'))['app'] == app.APP_ID
        data = json.loads(read_route(url, 'api/catalog'))
        assert data['complete'] and len(data['units']) >= data['complete']
        assert json.loads(read_route(url, 'demo.json'))['boards']['own']['units']
    finally:
        server.shutdown()
        server.server_close()


def open_browser(url):
    threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()


def run_desktop(port):
    window = tk.Tk()
    window.withdraw()
    try:
        server, url = start_server(port)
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

    try:
        window.title('TFT 라운드 복기')
        window.resizable(False, False)
        icon_path = app.ROOT / 'TFT-Round-Review.ico'
        if icon_path.exists():
            window.iconbitmap(icon_path)
        panel = ttk.Frame(window, padding=18)
        panel.grid(sticky='nsew')
        ttk.Label(panel, text='TFT 라운드 복기', font=('Malgun Gothic', 15, 'bold')).grid(columnspan=2, sticky='w')
        ttk.Label(panel, text='이 창을 닫으면 로컬 앱이 종료됩니다.').grid(columnspan=2, sticky='w', pady=(5, 0))
        ttk.Label(panel, text=url).grid(columnspan=2, sticky='w', pady=(3, 12))
        ttk.Button(panel, text='앱 열기', command=lambda: open_browser(url)).grid(row=3, column=0, sticky='w')
        ttk.Button(panel, text='종료', command=window.destroy).grid(row=3, column=1, sticky='e')
        window.deiconify()
        window.after(250, lambda: open_browser(url))
        window.mainloop()
    finally:
        server.shutdown()
        server.server_close()
    return 0


def main():
    parser = argparse.ArgumentParser(description='TFT 라운드 복기')
    parser.add_argument('--port', type=int, default=app.DEFAULT_PORT)
    parser.add_argument('--smoke-test', action='store_true')
    args = parser.parse_args()
    if args.smoke_test:
        smoke_test()
        return 0
    return run_desktop(args.port)


if __name__ == '__main__':
    raise SystemExit(main())
