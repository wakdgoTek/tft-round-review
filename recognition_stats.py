"""Voluntary aggregate diagnostics, independent of cloud coaching."""
import json
import threading
from datetime import datetime
from http.client import HTTPSConnection


def counts(groups):
    totals = [[0]*5 for _ in range(3)]
    for row in groups.values():
        stage = str(row.get('stage', '')).split('-')[0]
        if stage not in ('2', '3', '4', '5', '6', '7', '8'):
            continue
        group = totals[0 if stage == '2' else 1 if stage in ('3', '4') else 2]
        bars = row['bars'][1]
        racks = [h for h in row['gear']['holders'] if h['team'] == 1 and h['items']]
        group[0] += 1
        group[1] += bars
        group[2] += min(bars, len(row['teams'][1]))
        group[3] += len(racks)
        group[4] += sum(bool(r.get('unitId')) for r in racks)
    return totals if any(g[0] for g in totals) else None


def send(data):
    client = HTTPSConnection('hexnote-insights.hexnote.workers.dev', timeout=4)
    try:
        client.request('POST', '/v1/recognition/10', json.dumps(data, separators=(',', ':')),
                       {'Content-Type': 'application/json'})
        return client.getresponse().status == 204
    finally:
        client.close()


def schedule(recorder, identifier, groups=None):
    """Send at most once per completed match and once for the first manual correction."""
    since = recorder.share_since
    if not since or recorder.active or recorder.shutdown.is_set():
        return
    try:
        match = recorder.match(identifier)
        if not match or match['status'] != 'complete' or match.get('autoPending'):
            return
        if datetime.fromisoformat(match['started']).timestamp() <= since:
            return
        folder = recorder.root / identifier
        if groups is None and not (folder/'quality-counted').exists():
            return
        flag = folder / ('quality-edited' if groups is None else 'quality-counted')
        if flag.exists():
            return
        data = ['edited'] if groups is None else counts(groups)
        if not data:
            return
        flag.touch(exist_ok=False)
    except (ValueError, KeyError, TypeError, OSError, IndexError, OverflowError):
        return

    def deliver():
        try:
            if (recorder.share_since == since and not recorder.active
                    and not recorder.shutdown.is_set() and send(data)):
                return
        except Exception:
            pass  # Optional counters must never interrupt capture or report rendering.
        try:
            flag.unlink(missing_ok=True)
        except OSError:
            pass
    threading.Thread(target=deliver, daemon=True).start()
