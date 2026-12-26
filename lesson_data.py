"""Anonymous, read-only public index. No round, account or settings leave the PC."""
import json
import threading
import time
from urllib.request import Request, urlopen

URL = 'https://raw.githubusercontent.com/wakdgoTek/tft-round-review/lesson-data/lessons.json'
_lock = threading.Lock()
_checked = 0
_last = None


def current():
    global _checked, _last
    with _lock:
        if _checked > time.monotonic():
            return _last
        try:
            with urlopen(Request(URL, headers={'User-Agent':'HexNote/1'}), timeout=6) as response:
                raw = response.read(128001)
            if len(raw) > 128000:
                raise ValueError()
            value = json.loads(raw, parse_constant=lambda x: None)
            if not (isinstance(value, dict) and value.get('schema') == 1 and
                    isinstance(value.get('decks'), list) and isinstance(value.get('videos'), list)):
                raise ValueError()
            _last = value
            _checked = time.monotonic()+3600
        except (OSError, ValueError, RecursionError):
            _checked = time.monotonic()+300
        return _last
