"""Local-only, versioned experiment notes. Each write replaces one complete record."""
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import uuid

import armory
import catalog

LOCK = threading.RLock()
ROOT = Path(__file__).resolve().parent
MAX_BYTES = 65536
IDENTIFIER = re.compile(r'[0-9a-f]{32}')


@lru_cache(maxsize=1)
def rules_revision():
    digest = hashlib.sha256()
    for name in ('battle.js', 'battle-set19.js', 'battle-items19.js', 'hexnote-core.js', 'experiment-core.js'):
        digest.update((ROOT / name).read_bytes().replace(b'\r\n', b'\n'))
    return digest.hexdigest()[:20]


def context(bundled=False):
    data = catalog.read_snapshot(catalog.BUNDLED) if bundled else catalog.load()
    items = (json.loads(armory.BUNDLED.read_bytes()) if bundled
             else armory.load(data['dataVersion'], data['set']))
    if not armory.matches(items, data):
        raise ValueError('기물과 아이템 버전이 다릅니다.')
    return {'catalog': data, 'armory': {**items, 'combatRevision': armory.combat_revision(items)},
            'rulesRevision': rules_revision()}


def require(condition):
    if not condition:
        raise ValueError('실험 기록의 형식이나 비교 조건을 확인하세요.')


def validate_team(team):
    require(isinstance(team, list) and 1 <= len(team) <= 28)
    positions = set()
    for u in team:
        require(set(u) == {'row', 'column', 'unitId', 'stars', 'itemIds'})
        for key, high in [('row', 4), ('column', 7), ('stars', 4)]:
            require(type(u[key]) is int and 1 <= u[key] <= high)
        positions.add((u['row'], u['column']))
        ids = u['itemIds']
        require(isinstance(ids, list) and len(ids) <= 3)
        for code in [u['unitId'], *ids]:
            require(re.fullmatch(r'[A-Za-z0-9_]{1,100}', code))
    require(len(positions) == len(team))


@lru_cache(maxsize=1)
def repeatable_items():
    return {item['id'] for item in json.loads(armory.BUNDLED.read_bytes())['items']
            if item['kind'] in ('normal', 'radiant') and item.get('equipable')
            and 'ThiefsGloves' not in item['id'] and item['id'] != 'DA_RadiantLuckyItemChest'}


def validate(data, *, creating=False):
    require(set(data) == {'version', 'source', 'teams', 'variant', 'seedSet', 'before', 'after',
                          'carry', 'note', 'settings', 'restrictions'})
    require(data['settings'] == {'spells': True, 'traits': True, 'choices': [{}, {}]})
    version = data['version']
    require(set(version) == {'set', 'patch', 'catalogRevision', 'skillRevision', 'traitRevision',
                             'rulesRevision', 'itemRevision', 'notesRevision', 'dataVersion'})
    require(type(version['set']) is int and all(isinstance(v, str) and 0 < len(v) < 100
            for k, v in version.items() if k != 'set'))
    source = data['source']
    require(set(source) == {'type', 'round', 'ref', 'verdict', 'coverage'})
    require(source['type'] in ('example', 'confirmed') and isinstance(source['coverage'], list)
            and len(source['coverage']) == 2
            and all(isinstance(x, str) and len(x) <= 32 for x in source['coverage']))
    require(all(isinstance(source[k], str) and len(source[k]) <= 80 for k in ('round', 'ref', 'verdict')))
    require(isinstance(data['note'], str) and len(data['note']) <= 240)
    require(isinstance(data['restrictions'], list) and len(data['restrictions']) <= 64
            and all(isinstance(x, str) and len(x) <= 512 for x in data['restrictions']))
    own, enemy = data['teams']
    variant = data['variant']
    changed = variant['own']
    for team in (own, enemy, changed):
        validate_team(team)
        if creating:
            for unit in team:
                ids = unit['itemIds']
                require(len(ids) < 2 or not any('ThiefsGloves' in code for code in ids))
                require(all(ids.count(code) == 1 or code in repeatable_items() for code in ids))
    require(type(data['carry']) is int and 0 <= data['carry'] < len(own))
    require(type(variant['index']) is int and 0 <= variant['index'] < len(own))
    require(len(own) == len(changed) and variant['kind'] in ('manual', 'carry', 'front', 'gear'))
    diff = [i for i, (a, b) in enumerate(zip(own, changed)) if a != b]
    require(variant['index'] in diff and len(diff) <= 2)
    if variant['kind'] == 'gear':
        require(set(variant) == {'own', 'index', 'kind', 'to', 'id'})
        src, dst = variant['index'], variant['to']
        require(type(dst) is int and sorted([src, dst]) == diff)
        expected = [dict(u, itemIds=u['itemIds'][:]) for u in own]
        expected[src]['itemIds'].remove(variant['id'])
        expected[dst]['itemIds'].append(variant['id'])
        require(expected == changed)
    else:
        require(set(variant) == {'own', 'index', 'kind'})
        for a, b in zip(own, changed):
            require(all(a[k] == b[k] for k in ('unitId', 'stars', 'itemIds')))
        if len(diff) == 2:
            i, j = diff
            require(all(own[i][k] == changed[j][k] and own[j][k] == changed[i][k] for k in ('row', 'column')))
    seeds = data['seedSet']
    require(isinstance(seeds, list) and len(set(seeds)) == len(seeds) == 20 and all(type(s) is int for s in seeds))
    for result in (data['before'], data['after']):
        require(set(result) == {'wins', 'outcomes', 'castTrials', 'firstCast', 'survived',
                                'lifetime', 'dealt', 'casts', 'healed'})
        outcomes = result['outcomes']
        require(isinstance(outcomes, list) and len(outcomes) == len(seeds)
                and all(type(x) is int and x in (0, 1, 2) for x in outcomes) and result['wins'] == outcomes.count(0))
        for key, number in result.items():
            if key != 'outcomes' and not (key == 'firstCast' and number is None):
                require(type(number) in (float, int) and math.isfinite(number) and number >= 0)


def directory():
    return catalog.DATA_DIR / 'experiments'


def read(path):
    require(path.stat().st_size <= MAX_BYTES)
    record = json.loads(path.read_bytes())
    require(record['schemaVersion'] == 1 and record['experimentId'] == path.stem)
    datetime.fromisoformat(record['createdAt'])
    validate(record['data'])
    return record


def save(path, record):
    raw = json.dumps(record, ensure_ascii=False, allow_nan=False).encode('utf-8')
    require(len(raw) <= MAX_BYTES)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


BAD_NOTE = (TypeError, ValueError, KeyError, IndexError, OverflowError, RecursionError)


UNREADABLE = BAD_NOTE + (OSError,)


def request(payload):
    with LOCK:
        try:
            action = payload['action']
            if action == 'list':
                rows, skipped = [], 0
                for path in directory().glob('*.json'):
                    if not IDENTIFIER.fullmatch(path.stem):
                        continue
                    try:
                        record = read(path)
                        d = record['data']
                        rows.append({'id': path.stem, 'createdAt': record['createdAt'], 'source': d['source'],
                                     'version': d['version'], 'kind': d['variant']['kind'], 'note': d['note'],
                                     'wins': [d['before']['wins'], d['after']['wins']]})
                    except UNREADABLE:
                        skipped += 1
                return {'notes': sorted(rows, key=lambda r: r['createdAt'], reverse=True), 'skipped': skipped}
            if action == 'create':
                data = payload['data']
                validate(data, creating=True)
                identifier = uuid.uuid4().hex
                record = {'schemaVersion': 1, 'experimentId': identifier,
                          'createdAt': datetime.now(timezone.utc).isoformat(), 'data': data}
                save(directory() / (identifier + '.json'), record)
                return record
            identifier = payload['id']
            require(IDENTIFIER.fullmatch(identifier))
            path = directory() / (identifier + '.json')
            if action == 'delete':
                path.unlink(missing_ok=True)
                (directory() / 'backup' / path.name).unlink(missing_ok=True)
                return {'deleted': True}
            record = read(path)
            if action == 'edit':
                record['data']['note'] = payload['note']
                validate(record['data'])
                save(path, record)
            else:
                require(action == 'read')
            return record
        except BAD_NOTE as exc:
            raise ValueError('실험 기록의 형식이나 비교 조건을 확인하세요.') from exc
        except OSError as exc:
            raise ValueError('실험 노트를 읽거나 저장하지 못했습니다. 폴더 권한과 디스크 공간을 확인하세요.') from exc


def backup():
    with LOCK:
        for path in directory().glob('*.json'):
            if IDENTIFIER.fullmatch(path.stem):
                try:
                    save(directory() / 'backup' / path.name, read(path))
                except BAD_NOTE:
                    continue
