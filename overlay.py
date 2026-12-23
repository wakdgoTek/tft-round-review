import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk

from app import APP_NAME
from recordings import read_json, write_json


class DeckOverlay:
    def __init__(self, root, service, open_app, data_dir, find_game=None, is_minimized=None):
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
        self.is_minimized = is_minimized or (lambda: self.root.state() == 'iconic')
        self.drag = None

        self.dock = tk.Toplevel(root)
        self.dock.withdraw()
        self.dock.overrideredirect(True)
        self.dock.attributes('-topmost', True)
        self.dock.geometry(f'46x45+{self.position[0]}+{self.position[1]}')
        with Image.open(Path(__file__).with_name('TFT-Round-Review.ico')) as icon:
            self.mark_image = ImageTk.PhotoImage(icon.resize((34, 34), Image.Resampling.LANCZOS), master=self.dock)
        mark = tk.Label(self.dock, image=self.mark_image, bg='#f3e8fc',
                        relief='solid', borderwidth=1, highlightthickness=1, highlightbackground='#8c6aba',
                        cursor='hand2', takefocus=True)
        mark.pack(expand=True, fill='both')
        mark.bind('<ButtonPress-1>', self._drag_start)
        mark.bind('<B1-Motion>', self._drag_move)
        mark.bind('<ButtonRelease-1>', self._drag_end)
        mark.bind('<Return>', lambda _event: self.open_guide())
        self.watcher = threading.Thread(target=self._watch, daemon=True)
        self.watcher.start()
        self.root.after(350, self._sync)

    def settings_button(self, parent):
        return ttk.Checkbutton(parent, text='미니 덱 오버레이', variable=self.enabled, command=self._save)

    def toggle(self):
        self.enabled.set(not self.enabled.get())
        self._save()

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
        visible = self.enabled.get() and (self.playing or self.is_minimized())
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
        window.title(f'{APP_NAME} · 덱 가이드')
        window.attributes('-topmost', True)
        window.attributes('-toolwindow', True)
        window.resizable(False, False)
        x, y = self.position
        window.geometry(f'+{max(0, x - 324)}+{y}')
        window.protocol('WM_DELETE_WINDOW', self._close_guide)
        window.bind('<Escape>', lambda _event: self._close_guide())
        styles = ttk.Style(window)
        styles.configure('Guide.TFrame', background='#fffdfa')
        styles.configure('Guide.TLabel', background='#fffdfa', foreground='#342748')
        window.configure(background='#fffdfa')
        panel = ttk.Frame(window, padding=13, style='Guide.TFrame')
        panel.grid()
        ttk.Label(panel, text='경기 전 덱 가이드', font=('Malgun Gothic', 11, 'bold'), style='Guide.TLabel').grid(sticky='w')
        guides = tuple(self.guides)
        if not guides:
            ttk.Label(panel, text='저장된 덱을 준비하고 있습니다.', style='Guide.TLabel').grid(sticky='w', pady=(8, 0))
            return
        dropdown = ttk.Combobox(panel, state='readonly', width=33,
                                values=[f"{deck['patch']} · {deck['title']}" for deck in guides])
        dropdown.grid(sticky='ew', pady=8)
        dropdown.current(0)
        board = tk.Frame(panel, background='#f1e9fa', padx=7, pady=6)
        board.grid(sticky='ew')
        gear_list = ttk.Label(panel, wraplength=276, justify='left', style='Guide.TLabel')
        gear_list.grid(sticky='w', pady=(7, 0))

        def render(_event=None):
            deck = guides[dropdown.current()]
            for widget in board.winfo_children():
                widget.destroy()
            placements = {(unit['row'], unit['column']): unit for unit in deck['units']}
            for row in range(1, 5):
                tk.Label(board, text=str(row), bg='#f1e9fa', fg='#695580', width=2, font=('Segoe UI', 8)).grid(row=row, column=0)
                for column in range(1, 8):
                    unit = placements.get((row, column))
                    item = bool(unit and unit.get('itemNames'))
                    name = unit['name'][:2] if unit else '·'
                    color = '#f7dfb8' if item else '#d3ecdf' if unit else '#e8dcf6'
                    tk.Label(board, text=name, width=3, height=1, padx=1, pady=2, bg=color, fg='#392b4f',
                             font=('Malgun Gothic', 8, 'bold' if unit else 'normal')).grid(row=row, column=column, padx=1, pady=1)
            equipment = [f"{unit['name']} · {' / '.join(unit['itemNames'])}" for unit in deck['units'] if unit.get('itemNames')]
            gear_list.configure(text='\n'.join(equipment))

        render()
        dropdown.bind('<<ComboboxSelected>>', render)
        ttk.Label(panel, text='연구용 배치 · 1열이 최전열', style='Guide.TLabel').grid(sticky='w', pady=(6, 0))
        if not self.playing:
            ttk.Button(panel, text='앱 열기', command=self.open_app).grid(sticky='e', pady=(6, 0))

    def stop(self):
        self.closed.set()
        self.watcher.join(timeout=1)
