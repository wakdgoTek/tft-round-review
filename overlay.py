import threading
import time
import tkinter as tk
from tkinter import ttk

from recordings import read_json, write_json


class DeckOverlay:
    def __init__(self, root, service, open_app, data_dir, find_game=None):
        self.root = root
        self.service = service
        self.open_app = open_app
        self.settings = data_dir / 'overlay.json'
        saved = read_json(self.settings, {})
        self.enabled = tk.BooleanVar(master=root, value=saved.get('enabled', True) is True)
        self.position = (saved.get('x', root.winfo_screenwidth() - 66), saved.get('y', 155))
        if not all(type(value) is int and 0 <= value < 16384 for value in self.position):
            self.position = (root.winfo_screenwidth() - 66, 155)
        self.playing = False
        self.guides = []
        self.guide_window = None
        self.closed = threading.Event()
        self.find_game = find_game
        self.drag = None

        self.dock = tk.Toplevel(root)
        self.dock.withdraw()
        self.dock.overrideredirect(True)
        self.dock.attributes('-topmost', True)
        self.dock.geometry(f'48x44+{self.position[0]}+{self.position[1]}')
        mark = tk.Label(self.dock, text='◈', bg='#262622', fg='#f0c57c', font=('Segoe UI', 21, 'bold'),
                        relief='solid', borderwidth=1, cursor='hand2', takefocus=True)
        mark.pack(expand=True, fill='both')
        mark.bind('<ButtonPress-1>', self._drag_start)
        mark.bind('<B1-Motion>', self._drag_move)
        mark.bind('<ButtonRelease-1>', self._drag_end)
        mark.bind('<Return>', lambda _event: self.open_guide())
        threading.Thread(target=self._watch, daemon=True).start()
        self.root.after(350, self._sync)

    def settings_button(self, parent):
        return ttk.Checkbutton(parent, text='미니 덱 오버레이', variable=self.enabled, command=self._save)

    def _save(self):
        try:
            self.settings.parent.mkdir(parents=True, exist_ok=True)
            write_json(self.settings, {'enabled': self.enabled.get(), 'x': self.position[0], 'y': self.position[1]})
        except OSError:
            pass

    def _watch(self):
        detector = self.find_game
        if detector is None:
            try:
                from capture_windows import find_tft_window
                detector = find_tft_window
            except (ImportError, OSError):
                detector = lambda: None
        last_load = -100.0
        while not self.closed.is_set():
            try:
                self.playing = bool(detector())
                if (not self.playing or not self.guides) and time.monotonic() - last_load >= 8:
                    last_load = time.monotonic()
                    self.guides = self.service.overlay_guides()
            except (OSError, ValueError, KeyError, RuntimeError):
                pass
            self.closed.wait(2)

    def _sync(self):
        if self.closed.is_set():
            return
        visible = self.enabled.get() and (self.playing or self.root.state() == 'iconic')
        if visible and self.dock.state() == 'withdrawn':
            self.dock.deiconify()
        if not visible and self.dock.state() != 'withdrawn':
            self.dock.withdraw()
            self._close_guide()
        self.root.after(400, self._sync)

    def _drag_start(self, event):
        self.drag = event.x_root, event.y_root, *self.position

    def _drag_move(self, event):
        x, y, dock_x, dock_y = self.drag
        delta_x, delta_y = event.x_root - x, event.y_root - y
        if max(abs(delta_x), abs(delta_y)) >= 5:
            self.position = max(0, dock_x + delta_x), max(0, dock_y + delta_y)
            self.dock.geometry(f'+{self.position[0]}+{self.position[1]}')

    def _drag_end(self, event):
        x, y, _, _ = self.drag
        self.drag = None
        if max(abs(event.x_root - x), abs(event.y_root - y)) < 5:
            self.open_guide()
        else:
            self._save()

    def _close_guide(self):
        if self.guide_window is not None:
            self.guide_window.destroy()
            self.guide_window = None

    def open_guide(self):
        if self.guide_window is not None:
            self._close_guide()
            return
        window = tk.Toplevel(self.root)
        self.guide_window = window
        window.title('TFT 덱 가이드')
        window.attributes('-topmost', True)
        window.attributes('-toolwindow', True)
        window.resizable(False, False)
        x, y = self.position
        window.geometry(f'+{max(0, x - 324)}+{y}')
        window.protocol('WM_DELETE_WINDOW', self._close_guide)
        window.bind('<Escape>', lambda _event: self._close_guide())
        panel = ttk.Frame(window, padding=12)
        panel.grid()
        ttk.Label(panel, text='경기 전 덱 가이드', font=('Malgun Gothic', 11, 'bold')).grid(sticky='w')
        guides = tuple(self.guides)
        if not guides:
            ttk.Label(panel, text='저장된 덱을 준비하고 있습니다.').grid(sticky='w', pady=(8, 0))
            return
        dropdown = ttk.Combobox(panel, state='readonly', width=33,
                                values=[f"{deck['patch']} · {deck['title']}" for deck in guides])
        dropdown.grid(sticky='ew', pady=8)
        dropdown.current(0)
        lineup = ttk.Label(panel, width=39, wraplength=292, justify='left')
        lineup.grid(sticky='w')

        def render(_event=None):
            deck = guides[dropdown.current()]
            rows = []
            for number in range(1, 5):
                names = ' · '.join(unit['name'] for unit in deck['units'] if unit['row'] == number)
                if names:
                    rows.append(f'{number}열  {names}')
            gear = [f"{unit['name']}  {' · '.join(unit['itemNames'])}" for unit in deck['units'] if unit.get('itemNames')]
            lineup.configure(text='\n'.join(rows + (['', '아이템', *gear] if gear else [])))

        render()
        dropdown.bind('<<ComboboxSelected>>', render)
        ttk.Label(panel, text='시작 배치는 연구용입니다.').grid(sticky='w', pady=(8, 0))
        if not self.playing:
            ttk.Button(panel, text='앱 열기', command=self.open_app).grid(sticky='e', pady=(6, 0))

    def stop(self):
        self.closed.set()
