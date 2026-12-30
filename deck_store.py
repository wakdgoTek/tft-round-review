"""Per-season deck drafts and named snapshots, independent of the local HTTP port."""
import json
import os
import re
import tempfile
import threading
import uuid
from datetime import datetime, timezone

import catalog

LOCK = threading.Lock()
MAX_BYTES = 131072
HISTORY = 20
LIMIT = 120


class VersionConflict(ValueError):
    """Another writer has already changed the selected revision."""


def require(condition):
    if not condition:
        raise ValueError('덱 형식 또는 요청을 확인해 주세요.')


def validate(state):
    require(isinstance(state, dict) and isinstance(state.get('boards'), list) and len(state['boards']) == 2)
    require(isinstance(state.get('modifiers'), list) and len(state['modifiers']) == 2)
    require(all(isinstance(state.get(key), bool) for key in ('traits', 'spells')))
    for team in state['boards']:
        require(isinstance(team, list) and len(team) <= 28)
        cells = set()
        for unit in team:
            require(isinstance(unit, dict))
            for key, low, high in [('row', 1, 4), ('column', 1, 7), ('stars', 0, 4)]:
                require(type(unit.get(key)) is int and low <= unit[key] <= high)
            cells.add((unit['row'], unit['column']))
            items = unit.get('items', [])
            require(isinstance(items, list) and len(items) <= 3)
            require(all(isinstance(x, str) and len(x) <= 120 for x in [unit.get('id', ''), *items]))
        require(len(team) == len(cells))
    for side in state['modifiers']:
        require(isinstance(side, dict) and len(side) <= 64)
        for key, value in side.items():
            require(len(key) <= 60 and (isinstance(value, str) and len(value) <= 140 or
                                        type(value) is int and 0 <= value <= 9999999))


def read(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return None
    except (UnicodeError, ValueError) as error:
        raise ValueError('저장 파일 손상으로 덮어쓰기를 중단했습니다.') from error


def write(path, data):
    body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf8')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = stream.name
    try:
        with open(temp, 'wb') as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def summary(record):
    return {k: record[k] for k in ('id', 'name', 'updated', 'version', 'patch', 'roster')}


def request(payload):
    require(isinstance(payload, dict))
    season = payload.get('season')
    require(type(season) is int and 1 <= season <= 999)
    with LOCK:
        folder = catalog.DATA_DIR / 'decks' / str(season)
        try:
            folder.mkdir(exist_ok=True, parents=True)
            return process(folder, payload)
        except OSError as error:
            raise ValueError('덱 파일을 읽거나 쓸 수 없습니다. 저장 공간과 권한을 확인하세요.') from error


def process(folder, payload):
    action = payload.get('action')
    draft = action in ('resume', 'autosave')
    key = payload.get('id', '')
    require(isinstance(key, str) and (not key or re.fullmatch('[0-9a-f]{32}', key)))
    if action == 'list':
        entries, broken = [], 0
        for path in folder.glob('deck-*.json'):
            try:
                entries.append(summary(read(path)))
            except (ValueError, KeyError, TypeError):
                broken += 1
        return {'entries': sorted(entries, key=lambda e: e['updated'], reverse=True), 'broken': broken}
    require(draft or key or action == 'save')
    uid = key or uuid.uuid4().hex
    path = folder / ('draft.json' if draft else f'deck-{uid}.json')
    record = read(path)
    if action == 'resume':
        return record or {'version': 0}
    if key and not record:
        raise ValueError('보관함에서 덱을 찾지 못했습니다. 다시 열어 주세요.')
    if action == 'open':
        return record
    version = record['version'] if record else 0
    if version != payload.get('version'):
        raise VersionConflict('다른 창에서 수정된 덱입니다. 새 이름으로 보관 후 다시 열어 주세요.')
    if action == 'delete':
        path.unlink()
        return {'deleted': True}
    require(action in ('save', 'autosave'))
    name = payload.get('name', '작업 중')
    require(isinstance(name, str) and 0 < len(name.strip()) <= 48)
    value = payload.get('data')
    require(isinstance(value, dict) and value.get('season') == payload['season'])
    require(isinstance(value.get('patch'), str) and len(value['patch']) <= 32)
    validate(value.get('current'))
    if value.get('base') is not None:
        validate(value['base'])
    if not draft and not record and len(list(folder.glob('deck-*.json'))) >= LIMIT:
        raise ValueError('덱 120개를 보관 중입니다. 사용하지 않는 덱을 정리해 주세요.')
    now = datetime.now(timezone.utc).isoformat()
    entry = dict(version=version + 1, updated=now, data=value)
    if draft:
        write(path, entry)
        return {'version': entry['version']}
    versions = (record['versions'] if record else [])[-(HISTORY - 1):] + [entry]
    roster = [[unit.get('id') for unit in team] for team in value['current']['boards']]
    record = dict(id=uid, name=name.strip(), updated=now, version=version + 1, versions=versions,
                  patch=value['patch'], roster=roster)
    write(path, record)
    return summary(record)
