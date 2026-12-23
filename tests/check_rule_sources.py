"""Read-only release maintenance probe, deliberately not run by offline tests."""
from datetime import datetime, timezone
import sys

import catalog


def main():
    bundled = catalog.read_snapshot(catalog.BUNDLED)
    try:
        current = catalog.fetch_roster(bundled['dataVersion'], bundled['notes'],
                                       datetime.now(timezone.utc).isoformat())
    except catalog.BAD_DATA as exc:
        print(f'원본 대조 실패 · {type(exc).__name__}', file=sys.stderr)
        return 2
    changed = False
    for key in ('dataRevision', 'skillRevision', 'traitRevision'):
        match = current[key] == bundled.get(key)
        changed |= not match
        print(key, current[key], '일치' if match else '검토 필요')
    for entry in catalog.differences(bundled, current):
        print(entry['unit'], entry['field'], entry.get('before', ''), entry.get('after', ''))
    return int(changed)


if __name__ == '__main__':
    raise SystemExit(main())
