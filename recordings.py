import base64
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path


MATCH_ID = re.compile(r'[0-9a-f]{32}')
MAX_GROUPS = 48
FRAME_NAMES = ('first', 'middle', 'last')
RECONNECT_GRACE = 20


def read_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return fallback


def write_json(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    temp.replace(path)


def now_label():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def summarize_match(match):
    groups = match['groups']
    return {'id': match['id'], 'started': match['started'], 'patch': match['patch'], 'rounds': len(groups),
            'captures': sum(len(group['frames']) for group in groups),
            'analyzed': sum(bool(group['review']) for group in groups)}


class MatchCapture:
    def __init__(self, root, patch):
        self.id = uuid.uuid4().hex
        self.directory = root / self.id
        self.directory.mkdir(parents=True)
        self.groups = []
        self.manifest = {'id': self.id, 'started': now_label(), 'ended': None, 'patch': patch, 'groups': self.groups}
        self.group_started = 0.0
        self.last_known = 0.0
        self.candidate = None

    def _group(self, stage, stamp):
        current = self.groups[-1] if self.groups else None
        if not current or current['stage'] != stage or (not stage and stamp - self.group_started >= 42):
            if len(self.groups) >= MAX_GROUPS:
                return None
            current = {'index': len(self.groups) + 1, 'stage': stage, 'frames': [], 'review': None, 'error': ''}
            self.groups.append(current)
            self.group_started = stamp
        return current

    def _save(self, group, name, image):
        index = group['index']
        path = self.directory / f'{index}-{name}.jpg'
        temporary = path.with_suffix('.tmp')
        image.save(temporary, 'JPEG', quality=82)
        temporary.replace(path)
        if name not in group['frames']:
            group['frames'].append(name)
            self.write()

    def frame(self, stage, stamp, image):
        image.thumbnail((1600, 1000))
        current = self.groups[-1]['stage'] if self.groups else None
        if stage and stage != current:
            if not self.candidate or self.candidate[0] != stage or stamp - self.candidate[1] > 8:
                self.candidate = (stage, stamp, image)
                return
            _, first_stamp, first_image = self.candidate
            group = self._group(stage, first_stamp)
            self.last_known = stamp
            if group:
                self._save(group, 'first', first_image)
            self.candidate = None
        else:
            self.candidate = None
            if stage:
                self.last_known = stamp
            if not stage and stamp - self.last_known > 55:
                current = None
            group = self._group(stage or current, stamp)
        if not group:
            return
        if 'first' not in group['frames']:
            self._save(group, 'first', image)
        elif stamp - self.group_started >= 18 and 'middle' not in group['frames']:
            self._save(group, 'middle', image)
        else:
            self._save(group, 'last', image)

    def finish(self, complete):
        self.manifest['ended'] = now_label() if complete else None
        self.write()

    def write(self):
        write_json(self.directory / 'match.json', self.manifest)
        if self.manifest['ended']:
            write_json(self.directory / 'summary.json', summarize_match(self.manifest))


class Recorder:
    def __init__(self, data_dir, get_patch, analyze):
        self.root = Path(data_dir) / 'recordings'
        self.settings = Path(data_dir) / 'recorder.json'
        self.get_patch = get_patch
        self.analyze = analyze
        self.lock = threading.Lock()
        self.shutdown = threading.Event()
        self.wake = threading.Event()
        saved = read_json(self.settings, {})
        self.enabled = saved.get('enabled', False) is True
        self.auto_analyze = saved.get('autoAnalyze', False) is True
        self.key = ''
        self.message = ''
        self.active = False
        self.current_match_id = None
        self.worker = threading.Thread(target=self._run, daemon=True)

    def start(self):
        if self.worker.ident is None:
            self.worker.start()

    def stop(self):
        self.shutdown.set()
        self.wake.set()
        if self.worker.ident is not None:
            self.worker.join(timeout=4)

    def get_key(self):
        return self.key or os.environ.get('OPENAI_API_KEY', '').strip()

    def status(self):
        with self.lock:
            return {'available': True, 'enabled': self.enabled, 'active': self.active, 'autoAnalyze': self.auto_analyze,
                    'keyReady': bool(self.get_key()), 'message': self.message}

    def configure(self, enabled, auto_analyze, key):
        with self.lock:
            self.settings.parent.mkdir(parents=True, exist_ok=True)
            write_json(self.settings, {'enabled': enabled, 'autoAnalyze': auto_analyze})
            self.enabled = enabled
            self.auto_analyze = auto_analyze
            if key:
                self.key = key
            self.message = ''
        self.wake.set()
        return self.status()

    def match(self, identifier):
        if not MATCH_ID.fullmatch(identifier):
            return None
        match = read_json(self.root / identifier / 'match.json', {})
        if not match.get('groups'):
            return None
        if match.get('ended'):
            status = 'complete'
        else:
            with self.lock:
                status = 'recording' if self.current_match_id == identifier else 'interrupted'
        return {**match, 'status': status}

    def matches(self):
        summaries = []
        if self.root.exists():
            for directory in self.root.iterdir():
                if not MATCH_ID.fullmatch(directory.name):
                    continue
                summary = read_json(directory / 'summary.json', {})
                if summary.get('rounds'):
                    summaries.append({**summary, 'status': 'complete'})
                    continue
                match = self.match(directory.name)
                if match:
                    summaries.append({**summarize_match(match), 'status': match['status']})
        return sorted(summaries, key=lambda row: row['started'], reverse=True)[:20]

    def image(self, identifier, group_index, name):
        match = self.match(identifier)
        if not match or name not in FRAME_NAMES:
            return None
        group = next((item for item in match['groups'] if item['index'] == group_index), None)
        if group and name in group['frames']:
            try:
                return (self.root / identifier / f'{group_index}-{name}.jpg').read_bytes()
            except OSError:
                return None
        return None

    def _wait(self, timeout):
        self.wake.wait(timeout)
        self.wake.clear()

    def _run(self):
        backend = None
        ignored = None
        while not self.shutdown.is_set():
            if not self.enabled:
                self._wait(3)
                continue
            try:
                if backend is None:
                    import capture_windows as backend
                hwnd = backend.find_tft_window()
                if hwnd is None:
                    ignored = None
                    self._wait(3)
                    continue
                if hwnd == ignored:
                    self._wait(4)
                    continue
                self._capture(backend, hwnd)
                ignored = hwnd
            except (ImportError, OSError, RuntimeError, ValueError):
                with self.lock:
                    self.active = False
                    self.message = 'TFT 창을 기록하지 못했습니다. 윈도우 화면 캡처 권한과 게임 창 상태를 확인해 주세요.'
                self._wait(8)

    def _capture(self, backend, hwnd):
        source = backend.WindowFrames(hwnd)
        stage_reader = None
        match = None
        complete = False
        try:
            stage_reader = backend.StageReader()
            start = time.monotonic()
            with self.lock:
                self.active = True
                self.message = '' if stage_reader.engine else '윈도우 OCR을 사용하지 못해 시간 구간으로 기록합니다.'
            while self.enabled and not self.shutdown.is_set():
                sample = source.read(timeout=1)
                if sample:
                    stamp, frame = sample
                    band = frame.crop((frame.width // 4, frame.height // 4, frame.width * 3 // 4, frame.height * 3 // 4))
                    if band.getbbox() and stamp - start < 75 * 60:
                        if match is None:
                            match = MatchCapture(self.root, self.get_patch())
                            with self.lock:
                                self.current_match_id = match.id
                        match.frame(stage_reader.read(frame), stamp, frame)
                if source.closed():
                    replacement = self._reopen(backend)
                    if not replacement:
                        complete = self.enabled and not self.shutdown.is_set()
                        break
                    source = replacement
        finally:
            try:
                source.close()
                if stage_reader:
                    stage_reader.close()
                if match and match.groups:
                    match.finish(complete)
            finally:
                with self.lock:
                    self.active = False
                    self.current_match_id = None
        if complete and match and match.groups and self.auto_analyze and self.get_key():
            threading.Thread(target=self._analyze, args=(match, self.get_key()), daemon=True).start()

    def _reopen(self, backend):
        deadline = time.monotonic() + RECONNECT_GRACE
        while self.enabled and not self.shutdown.is_set():
            self._wait(2)
            hwnd = backend.find_tft_window()
            if hwnd:
                return backend.WindowFrames(hwnd)
            if time.monotonic() >= deadline:
                return None
        return None

    def _analyze(self, match, api_key):
        for group in match.groups:
            if self.shutdown.is_set() or not self.auto_analyze:
                return
            if not group['stage']:
                continue
            captures = []
            for name in group['frames']:
                data = self.image(match.id, group['index'], name)
                if data:
                    captures.append({'phase': '미지정', 'data': 'data:image/jpeg;base64,' + base64.b64encode(data).decode('ascii')})
            if not captures:
                continue
            try:
                group['review'] = self.analyze({'captures': captures, 'details': {'stage': group['stage'], 'patch': match.manifest['patch']}}, api_key)
            except (OSError, ValueError, RuntimeError):
                group['error'] = '자동 분석을 완료하지 못했습니다. 캡처를 불러와 다시 시도할 수 있습니다.'
                match.write()
                return
            match.write()
