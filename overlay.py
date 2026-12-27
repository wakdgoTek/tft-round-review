import json
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from app import APP_NAME
from recordings import read_json, write_json


KEY = '#ff00ff'
PANEL = '#191d2a'
WELL = '#131723'
EDGE = '#353a4d'
INK = '#f3f2fa'
MUTED = '#b4b6c9'
ACCENT = '#dfc295'
COST_COLORS = {1: '#b7bdcb', 2: '#83c7aa', 3: '#83b8ef', 4: '#c39ae8', 5: '#edc27b', 7: '#eda999'}
FONT = 'Malgun Gothic'


def crown_image(icon, size):
    # Clip the supplied artwork to the six edges of its prism.
    source = icon.convert('RGBA').resize((256, 256), Image.Resampling.LANCZOS)
    mask = Image.new('L', source.size)
    ImageDraw.Draw(mask).polygon([(128, 46), (198, 86), (198, 166), (128, 207),
                                  (57, 166), (57, 86)], fill=255)
    source.putalpha(mask)
    mark = source.crop(mask.getbbox()).resize((round(size * 142 / 162), size), Image.Resampling.LANCZOS)
    mark.putalpha(mark.getchannel('A').point(lambda alpha: 255 if alpha >= 128 else 0))
    return mark


def guide_button(parent, text, command, label_color=MUTED):
    button = tk.Button(parent, text=text, command=command, fg=label_color, bg=PANEL,
                       activeforeground=INK, activebackground=EDGE, font=(FONT, -14, 'bold'),
                       relief='flat', bd=0, padx=6, pady=2, cursor='hand2', takefocus=True,
                       highlightthickness=1, highlightbackground=PANEL, highlightcolor=ACCENT)
    button.bind('<Enter>', lambda _: button.configure(bg=EDGE))
    button.bind('<Leave>', lambda _: button.configure(bg=PANEL))
    return button


SIGNALS = {
    'idle': ('#c3c9da','TFT 경기 대기'),
    'waiting': ('#b1cffb','첫 화면 대기'),
    'live': ('#40e4bb','기록 중'),
    'off': ('#9fa8bc','자동 기록 꺼짐'),
    'review': ('#b79bff','경기 후 분석 중'),
    'stalled': ('#ffc461','수신 지연 · TFT 창 확인'),
    'reconnecting': ('#ffc461','캡처 재연결 중'),
    'error': ('#ff687d','기록 오류 · 앱에서 확인'),
    'archive': ('#ff687d','저장 오류 · 종료 전 확인'),
}


class DeckOverlay:
    def __init__(self, root, service, open_app, data_dir, find_game=None, on_game_exit=None, recorder=None):
        self.root = root
        self.service = service
        self.recorder = recorder
        self.signal = None
        self.status_label = None
        self.open_app = open_app
        self.settings = data_dir / 'overlay.json'
        saved = read_json(self.settings, {})
        self.enabled = tk.BooleanVar(master=root, value=saved.get('enabled', True) is True)
        self.position = (saved.get('x', root.winfo_screenwidth() - 66), saved.get('y', 155))
        if not all(type(value) is int and 0 <= value < 16384 for value in self.position):
            self.position = (root.winfo_screenwidth() - 66, 155)
        self.playing = False
        self._seen_game = False
        self._missing = 0
        self._exit_pending = threading.Event()
        self.guides = []
        self.guide_key = None
        self.portrait_sheet = None
        self.portrait_slots = {}
        self.portrait_set = None
        self.guide_window = None
        self.closed = threading.Event()
        self.find_game = find_game
        self.on_game_exit = on_game_exit or root.iconify
        self.drag = None

        self.dock = tk.Toplevel(root)
        self.dock.withdraw()
        self.dock.overrideredirect(True)
        self.dock.attributes('-topmost', True)
        self.dock.configure(bg=KEY)
        self.dock.attributes('-transparentcolor', KEY)
        self.dock.geometry(f'40x40+{self.position[0]}+{self.position[1]}')
        with Image.open(Path(__file__).with_name('TFT-Round-Review.ico')) as icon:
            self.mark_image = ImageTk.PhotoImage(crown_image(icon, 36), master=self.dock)
        mark = tk.Label(self.dock, image=self.mark_image, bg=KEY,
                        relief='flat', borderwidth=0, highlightthickness=0,
                        cursor='hand2', takefocus=True)
        mark.pack(expand=True, fill='both')
        self.dot = tk.Canvas(self.dock, bg=KEY, width=12, height=12, highlightthickness=0)
        self.lamp = self.dot.create_oval(1,1,11,11,fill=MUTED,outline=WELL,width=2)
        if recorder:
            self.dot.place(x=27,y=27)
        self.dot.bind('<ButtonPress-1>', self._drag_start)
        self.dot.bind('<B1-Motion>', self._drag_move)
        self.dot.bind('<ButtonRelease-1>', self._drag_end)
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

    def _observe(self, visible):
        # Only the watcher updates the session state. The UI thread consumes
        # one exit notification, so a manually reopened review stays open.
        self.playing = visible is True
        if self.playing:
            self._seen_game = True
            self._exit_pending.clear()
        if visible is not False:
            self._missing = 0
        elif self._seen_game:
            self._missing += 1
            if self._missing >= 2:
                self._seen_game = False
                self.guides = []
                self._exit_pending.set()

    def _watch(self):
        if self.find_game is None:
            try:
                from game_window import overlay_probe
                detector = overlay_probe()
            except (ImportError, OSError):
                return
        else:
            detector = lambda: bool(self.find_game())
        last_load = -100.0
        while not self.closed.is_set():
            try:
                visible = detector()
            except (OSError, ValueError, RuntimeError):
                visible = None
            self._observe(visible)
            try:
                if self.playing and not self.guides and time.monotonic() - last_load >= 8:
                    last_load = time.monotonic()
                    self.guides = self.service.overlay_guides()
            except (OSError, ValueError, KeyError, RuntimeError):
                pass
            # Confirm a vanished handle promptly without polling faster in play.
            self.closed.wait(.4 if self._missing == 1 else 2)

    def _sync(self):
        if self.closed.is_set():
            return
        if self.recorder:
            state = self.recorder.overlay_signal()
            if state in SIGNALS and self.signal != state:
                self.signal = state
                color, label = SIGNALS[state]
                self.dot.itemconfigure(self.lamp, fill=color)
                if self.status_label:
                    self.status_label.configure(text=label,fg=color)
        visible = self.enabled.get() and self.playing
        if visible and self.dock.state() == 'withdrawn':
            self.dock.deiconify()
        if not visible:
            if self.dock.state() != 'withdrawn':
                self.dock.withdraw()
            self.drag = None
            self._close_guide()
        if self._exit_pending.is_set():
            self._exit_pending.clear()
            if not self.playing:
                self.on_game_exit()
        self.root.after(400, self._sync)

    def _drag_start(self, event):
        self.drag = event.x_root, event.y_root, *self.position

    def _drag_move(self, event):
        if self.drag is None:
            return
        x, y, dock_x, dock_y = self.drag
        delta_x, delta_y = event.x_root - x, event.y_root - y
        if max(abs(delta_x), abs(delta_y)) >= 5:
            self.position = max(0, dock_x + delta_x), max(0, dock_y + delta_y)
            self.dock.geometry(f'+{self.position[0]}+{self.position[1]}')

    def _drag_end(self, event):
        if self.drag is None:
            return
        x, y, _, _ = self.drag
        self.drag = None
        if max(abs(event.x_root - x), abs(event.y_root - y)) < 5:
            self.open_guide()
        else:
            if self.guide_window is not None:
                self._position_guide(self.guide_window)
            self._save()

    def _close_guide(self):
        if self.guide_window is not None:
            self.status_label = None
            self.guide_window.destroy()
            self.guide_window = None

    def _portrait(self, unit_id, season, window):
        if self.portrait_sheet is None:
            with Image.open(Path(__file__).with_name('overlay-portraits.png')) as sheet:
                self.portrait_set = sheet.info['set']
                self.portrait_slots = {key: i for i, key in enumerate(json.loads(sheet.info['roster']))}
                self.portrait_sheet = sheet.convert('RGB')
        index = self.portrait_slots.get(unit_id)
        if str(season) != self.portrait_set or index is None:
            return None
        x, y = index % 12 * 40, index // 12 * 40
        tile = self.portrait_sheet.crop((x + 2, y + 3, x + 38, y + 29))
        return ImageTk.PhotoImage(tile, master=window)

    def _position_guide(self, window):
        window.update_idletasks()
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        x, y = self.position
        x = x - width - 8 if x >= width + 8 else x + 48
        x = max(0, min(x, self.root.winfo_screenwidth() - width))
        y = max(0, min(y, self.root.winfo_screenheight() - height))
        window.geometry(f'+{x}+{y}')

    def open_guide(self):
        if self.guide_window is not None:
            self._close_guide()
            return
        if not self.playing or not self.enabled.get() or self.closed.is_set():
            return
        window = tk.Toplevel(self.root)
        self.guide_window = window
        window.withdraw()
        window.title(f'{APP_NAME} · 덱 가이드')
        window.overrideredirect(True)
        window.attributes('-topmost', True)
        window.configure(bg=EDGE, padx=1, pady=1)
        window.bind('<Escape>', lambda _: self._close_guide())
        panel = tk.Frame(window, bg=PANEL, padx=12, pady=9)
        panel.pack()
        header = tk.Frame(panel, bg=PANEL)
        header.pack(fill='x')
        tk.Label(header, image=self.mark_image, bg=PANEL).pack(side='left')
        tk.Label(header, text='덱 가이드', font=(FONT, -15, 'bold'),
                 fg=INK, bg=PANEL, padx=6).pack(side='left')
        guide_button(header, '×', self._close_guide).pack(side='right')
        patch = tk.Label(header, font=('Segoe UI', -12), fg=MUTED, bg=PANEL)
        patch.pack(side='right', padx=4)
        if self.recorder:
            color,label = SIGNALS.get(self.signal, (MUTED,'기록 상태 확인 중'))
            self.status_label = tk.Label(panel,text=label,fg=color,bg=PANEL,anchor='w',
                                         font=(FONT,-12,'bold'))
            self.status_label.pack(fill='x',pady=(3,6))
        guides = tuple(self.guides)
        if not guides:
            tk.Label(panel, text='표시할 덱이 없습니다.', width=27, bg=PANEL, fg=MUTED,
                     font=(FONT, -13), pady=12).pack()
        else:
            self._deck_pages(panel, window, patch, guides)
        if not self.playing:
            guide_button(panel, '헥스노트 열기', self.open_app).pack(anchor='e')
        self._position_guide(window)
        window.deiconify()

    def _deck_pages(self, panel, window, patch, guides):
        page = next((i for i, deck in enumerate(guides)
                     if (deck['patch'], deck['title']) == self.guide_key), 0)
        nav = tk.Frame(panel, bg=PANEL, pady=5)
        nav.pack(fill='x')
        title = tk.Label(nav, fg=INK, bg=PANEL, font=(FONT, -16, 'bold'), anchor='w')
        title.pack(side='left', fill='x', expand=True)
        next_page = guide_button(nav, '›', lambda: move(1))
        next_page.pack(side='right')
        count = tk.Label(nav, bg=PANEL, fg=MUTED, font=('Segoe UI', -12))
        count.pack(side='right')
        prev_page = guide_button(nav, '‹', lambda: move(-1))
        prev_page.pack(side='right')
        board = tk.Canvas(panel, width=348, height=198, bg=WELL, bd=0, highlightthickness=0)
        board.pack()
        detail = tk.Label(panel, font=(FONT, -12), bg=PANEL, fg=INK, justify='left',
                          anchor='w', wraplength=344, pady=6)
        detail.pack(fill='x')
        art = {}

        def move(step):
            nonlocal page
            page = (page + step) % len(guides)
            render()
            self._position_guide(window)

        def describe(unit):
            items = ' · '.join(unit.get('itemNames') or [])
            prefix = f"{unit['name']}  {unit['cost']}코스트" if unit.get('cost') else unit['name']
            detail.configure(text=prefix + ('  |  ' + items if items else ''))

        def render():
            deck = guides[page]
            self.guide_key = deck['patch'], deck['title']
            patch.configure(text='패치 ' + deck['patch'])
            title.configure(text=deck['title'], wraplength=242)
            count.configure(text=f'{page + 1} / {len(guides)}')
            prev_page.configure(state='normal' if len(guides) > 1 else 'disabled')
            next_page.configure(state='normal' if len(guides) > 1 else 'disabled')
            placements = {(unit['row'], unit['column']): unit for unit in deck['units']}
            board.delete('all')
            art.clear()
            board.create_text(9, 9, anchor='w', text='연구 배치  ·  1열 최전방', fill=MUTED, font=(FONT, -10))
            for row in range(1, 5):
                for col in range(1, 8):
                    x = 26 + (col - 1) * 45 + ((row - 1) % 2) * 21
                    y = 44 + (row - 1) * 43
                    unit = placements.get((row, col))
                    cost = unit.get('cost') if unit else None
                    color = COST_COLORS.get(cost, MUTED) if unit else '#303748'
                    tag = f'cell-{row}-{col}'
                    board.create_polygon(x-21, y-12, x, y-22, x+21, y-12, x+21, y+12,
                                         x, y+22, x-21, y+12, fill='#292e40' if unit else '#1a1f2d',
                                         outline=color, tags=tag)
                    if not unit:
                        continue
                    portrait = self._portrait(unit['id'], deck.get('set'), board)
                    if portrait:
                        art[tag] = portrait
                        board.create_image(x, y-3, image=portrait, tags=tag)
                    name = unit['name']
                    board.create_rectangle(x-20, y+4, x+20, y+17, fill='#222637', outline='', tags=tag)
                    label = name if len(name) <= 4 else name[:3] + '…'
                    board.create_text(x, y+10, text=label, fill=INK, font=(FONT, -10, 'bold'), tags=tag)
                    if cost:
                        board.create_rectangle(x+9, y-17, x+20, y-5, fill=color, outline='', tags=tag)
                        board.create_text(x+14, y-11, text=cost, fill=WELL, font=('Segoe UI', -9, 'bold'), tags=tag)
                    board.tag_bind(tag, '<Button-1>', lambda _, selected=unit: describe(selected))
                    board.tag_bind(tag, '<Enter>', lambda _: board.configure(cursor='hand2'))
                    board.tag_bind(tag, '<Leave>', lambda _: board.configure(cursor=''))
            first = next((unit for unit in deck['units'] if unit.get('itemNames')), None)
            if first:
                describe(first)
            else:
                detail.configure(text='기물을 누르면 이름과 장비를 볼 수 있어요.')
        render()
        window.bind('<Left>', lambda _: move(-1))
        window.bind('<Right>', lambda _: move(1))

    def stop(self):
        self.closed.set()
        self.watcher.join(timeout=1)
