"""Opt-in, post-game beta diagnostics. No identifiers or arbitrary strings on the wire."""
from collections import Counter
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
FRAME_FIELDS = ('frames','reviewFrames','frameTimes','compactShopFrames','unreadableFrames','captureGaps','viewBreaks')


def after_consent(started, since):
    # Match timestamps are ISO datetimes with microsecond precision. On
    # Windows the same clock tick read via time.time() may be a fraction of
    # a microsecond earlier. An ambiguous boundary is not a new match.
    return bool(since and started and since + 1e-6 < started <= time.time()+1)


def independent_groups(groups, results):
    """Keep both copies for review, but neither may be an independent measurement."""
    # An unreadable label can still reuse a key. A number-only OCR flicker
    # with no board and every view explicitly unknown cannot be a second
    # observation. Do not let it erase the only measured board for a stage.
    indices = Counter(g['index'] for g in groups if type(g.get('index')) is int)
    def unobserved(g):
        index = g.get('index')
        report = g.get('review')
        views = report.get('perspectives') if isinstance(report,dict) else None
        return (type(index) is int and str(index) not in results and index not in results
                and isinstance(views,list) and views and all(
                    isinstance(v,dict) and v.get('view')=='판별 불가' and not v.get('visibleStage')
                    for v in views))
    stages = Counter(g['stage'] for g in groups if isinstance(g.get('stage'),str) and not unobserved(g))
    for g in groups:
        index,stage = g.get('index'),g.get('stage')
        if (type(index) is int and index>0 and indices[index]==1
                and isinstance(stage,str) and stages[stage]==1 and not g.get('reviewFailed')):
            yield g


def _opening(group, row):
    """Use the selected frame, not another perspective from the same round."""
    report = group.get('review')
    if (not isinstance(report,dict) or report.get('viewBlocked') or group.get('captureUnavailable')
            or group.get('error') or not isinstance(row,dict) or row.get('stage')!=group['stage']
            or (row.get('index') is not None and
                (type(row['index']) is not int or row['index']!=group['index']))):
        return False
    gear = row.get('gear')
    views = report.get('perspectives',[])
    if not isinstance(gear,dict) or not isinstance(views,list):
        return False
    state = report.get('state')
    stage = state.get('stage') if isinstance(state,dict) else None
    if re.fullmatch('[1-9]-[1-9]',str(stage)) and stage!=group['stage']:
        return False
    if not views and not any(k in group for k in FRAME_FIELDS) and 'recoveredFrom' not in row:
        return True  # Older summaries had no camera metadata.
    from recordings import combat_slot, valid_opening_link
    number = gear.get('capture')
    breaks = group.get('viewBreaks',[])
    return (type(number) is int and isinstance(breaks,list) and isinstance(group.get('captureGaps',[]),list)
            and all(type(t) in (float,int) and 0 <= t < float('inf') for t in breaks)
            and combat_slot(group,number) is not None and valid_opening_link(group,row))


def opening_point(point, gear):
    """Match HexNoteCore.openingPoint for a marker, appearance, or item row."""
    if not isinstance(point, dict) or point.get('frame') or point.get('later') or point.get('opening') is False:
        return False
    capture = point.get('capture')
    return capture is None or (type(capture) is int and 0 < capture <= 2**53-1 and type(gear.get('capture')) is int
                               and capture == gear['capture'])


def opening_items(holder, gear):
    """Visible slots for the wearer tally and its preview, without editing the saved strip."""
    items = holder.get('items')
    if not isinstance(items, list):
        return []
    seen = []
    for item in items:
        # Legacy summaries can contain plain IDs with no per-icon metadata.
        icon = item if isinstance(item, dict) else {'id': item}
        key = icon.get('id')
        if not ((isinstance(key, str) and key and key.strip() == key)
                or (type(key) is int and 0 < key < 2**53)):
            continue
        if opening_point(icon, gear):
            seen.append(icon)
        else:
            # Losing an off-frame glove cannot make its rolls permanent.
            from gear_evidence import GLOVES
            if key in GLOVES:
                return []
    return seen


def _side(row, team):
    """Mirror MatchSummary.opponentRecord without reconstructing or moving any marker."""
    gear = row['gear']
    aspect = gear.get('aspect')
    counts = row.get('bars')
    if not isinstance(counts,list) or len(counts)<=team:
        return None
    bars = counts[team]
    if (type(bars) is not int or not 1<=bars<=16 or type(aspect) not in (int,float)
            or not 1.25<=aspect<=3.75):
        return None

    def valid(values):
        if not isinstance(values,list):
            return []
        return [p for p in values if isinstance(p,dict) and type(p.get('team')) is int and p['team']==team
                and opening_point(p,gear) and all(type(p.get(k)) in (float,int) and 0<=p[k]<=1 for k in ('x','y'))]

    points = valid(gear.get('points'))
    racks = [h for h in valid(gear.get('holders')) if opening_items(h,gear)]
    if len(points)!=bars or len(racks)>16:
        return None

    def anchor(mark):
        hits = [i for i,p in enumerate(points)
                if abs(mark['x']-p['x'])*aspect<.006 and abs(mark['y']-p['y'])<.006]
        return hits[0] if len(hits)==1 else None

    if any(anchor(p) is None for p in points):
        return None
    names = [set() for _ in points]
    holders = [0]*bars
    linked = set()
    for source,field in ((valid(row.get('bodyMatches')),'id'),(valid(row.get('positionMatches')),'id'),
                         (racks,'unitId')):
        for mark in source:
            i = anchor(mark)
            if i is None:
                continue
            if field=='unitId':
                holders[i]+=1
            uid = mark.get(field)
            if isinstance(uid,str) and uid and uid.strip()==uid:
                names[i].add(uid)
                if field=='unitId':
                    linked.add(i)
    named = {i for i,ids in enumerate(names) if len(ids)==1 and holders[i]<=1}
    return bars,len(named),len(racks),len(named & linked)


def metrics(match, results, storage_error=False):
    groups = match['groups']
    counts = [len(groups), sum(bool(g.get('review')) for g in groups),
              sum(bool(g.get('error') and not g.get('review')) for g in groups),
              sum(bool(g.get('captureGaps')) for g in groups),
              sum(not g.get('stage') for g in groups),
              sum(isinstance(g.get('review'),dict) and bool(g['review'].get('viewBlocked')) for g in groups),
              int(bool(match.get('frameLimit'))), int(bool(storage_error)),
              int(bool(match.get('analysisError')))]
    phases = [[0]*9 for _ in range(3)]
    for g in independent_groups(groups,results):
        if not re.fullmatch(r'[2-8]-[12356]',g['stage']):
            continue
        row = results.get(str(g['index'])) or results.get(g['index'])
        if not _opening(g,row):
            continue
        stage = g['stage'][0]
        part = phases[0 if stage=='2' else 1 if stage in ('3','4') else 2]
        sides = [_side(row,team) for team in (0,1)]
        if not any(sides):
            continue
        part[0] += 1
        for team,values in enumerate(sides):
            for j,n in enumerate(values or ()):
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
            if not after_consent(started,since):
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
