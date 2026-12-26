"""Opt-in, post-game beta diagnostics. No identifiers or arbitrary strings on the wire."""
from datetime import datetime
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
import threading
import time

HOST = 'hexnote-insights.hexnote.workers.dev'
VERSION = Path(__file__).with_name('VERSION')
EVENTS = ('capture', 'storage', 'interrupted', 'edit', 'no_frames', 'analysis')


def metrics(match, results, storage_error=False):
    groups = match['groups']
    counts = [len(groups), sum(bool(g.get('review')) for g in groups),
              sum(bool(g.get('error') and not g.get('review')) for g in groups),
              sum(bool(g.get('captureGaps')) for g in groups),
              sum(not g.get('stage') for g in groups),
              sum(bool((g.get('review') or {}).get('viewBlocked')) for g in groups),
              int(bool(match.get('frameLimit'))), int(bool(storage_error)),
              int(bool(match.get('analysisError')))]
    phases = [[0]*9 for _ in range(3)]
    for g in groups:
        stage = str(g.get('stage','')).split('-')[0]
        if stage not in ('2','3','4','5','6','7','8') or (g.get('review') or {}).get('viewBlocked'):
            continue
        row = results.get(str(g['index'])) or results.get(g['index'])
        if not row or row.get('stage') != g['stage']:
            continue
        part = phases[0 if stage=='2' else 1 if stage in ('3','4') else 2]
        part[0] += 1
        gear = row['gear']
        for team in (0,1):
            bars = min(16, max(0, int(row['bars'][team])))
            racks = [h for h in gear.get('holders',[]) if h['team']==team and h.get('items')][:16]
            linked = sum(bool(h.get('unitId')) for h in racks)
            marks = [m for key in ('positionMatches','bodyMatches') for m in row.get(key,())
                     if m['team']==team and m.get('id') and not m.get('frame')]
            marks += [h for h in racks if h.get('unitId') and not h.get('frame')]
            # A skill without a location is not a recognized square. Count a marker once.
            identified = 0
            for point in gear.get('points',()):
                if point['team']!=team:
                    continue
                names = {m.get('unitId') or m.get('id') for m in marks
                         if abs(m['x']-point['x'])*gear['aspect']<.006 and abs(m['y']-point['y'])<.006}
                identified += len(names)==1
            for j,n in enumerate((bars,min(bars,identified),len(racks),linked)):
                part[1+team*4+j] += n
    return [counts,phases]


def send(body):
    conn = HTTPSConnection(HOST, timeout=4)
    try:
        conn.request('POST','/v1/beta',body,{'Content-Type':'application/json','X-HexNote-Consent':'beta-1'})
        return conn.getresponse().status
    finally:
        conn.close()


class Beta:
    def __init__(self, since=0):
        self.since = since
        self.notice = ''
        self.recent = {}
        self.lock = threading.Lock()

    def reset(self,since):
        with self.lock:
            if since != self.since:
                self.notice = ''
                self.recent.clear()
                self.since = since

    def schedule(self, rec, identifier=None, results=None, *, event=None, started=None):
        # A failure here must never prevent a review or stall capture.
        since = self.since
        if not since or rec.active or rec.shutdown.is_set():
            return
        try:
            if identifier:
                match = rec.match(identifier)
                if not match or match.get('archived') or match['status']!='complete' or (not event and match.get('autoPending')):
                    return
                started = datetime.fromisoformat(match['started']).timestamp()
            if not started or started<=since or started>time.time()+1:
                return
            version = VERSION.read_text(encoding='ascii').strip()
            if not re.fullmatch(r'\d{1,3}\.\d{1,3}\.\d{1,3}',version):
                return
            if event:
                payload = [version, EVENTS.index(event)+1]
            else:
                payload = [version,*metrics(match,results or {},rec.archive and rec.archive.problem)]
            body = json.dumps(payload,separators=(',',':')).encode('ascii')
            if len(body)>512:
                return
            with self.lock:
                if since != self.since:
                    return
                if identifier:
                    folder = rec.root / identifier
                    flag = folder / 'beta-counted-v1'
                    if event=='analysis':
                        flag = folder / 'beta-analysis-v1'
                    elif event=='edit':
                        if not flag.exists():
                            return
                        flag = folder / 'beta-edited-v1'
                    flag.touch(exist_ok=False)
                else:
                    now = time.monotonic()
                    if now-self.recent.get(event,-1e9)<900:
                        return
                    self.recent[event] = now
            def deliver():
                if self.since!=since or rec.active or rec.shutdown.is_set():
                    return
                try:
                    code = send(body)
                except Exception:
                    code = 0
                with self.lock:
                    if self.since==since:
                        self.notice = ('최근 베타 통계 전송 완료' if code==204 else
                                       '전송 한도 도달 · 이번 통계는 건너뛰었어요.' if code==429 else
                                       '통계 전송 실패 · 복기는 계속 사용할 수 있어요.')
            threading.Thread(target=deliver,daemon=True,name='beta-counts').start()
        except Exception:
            return
