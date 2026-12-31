"""Voluntary aggregate diagnostics, independent of cloud coaching."""
import json
import threading
from datetime import datetime
from http.client import HTTPSConnection

import beta_stats


def counts(match, groups):
    """Keep the original five-counter format with the shared opening evidence rules."""
    phases = beta_stats.metrics(match, groups)[1]
    return [[p[0], *p[5:9]] for p in phases] if any(p[5] for p in phases) else None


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
        if not beta_stats.after_consent(datetime.fromisoformat(match['started']).timestamp(),since):
            return
        folder = recorder.root / identifier
        if groups is None and not (folder/'quality-counted').exists():
            return
        flag = folder / ('quality-edited' if groups is None else 'quality-counted')
        if flag.exists():
            return
        data = ['edited'] if groups is None else counts(match, groups)
        if not data:
            return
        flag.touch(exist_ok=False)
    except (ValueError, KeyError, TypeError, OSError, IndexError, OverflowError, AttributeError):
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
