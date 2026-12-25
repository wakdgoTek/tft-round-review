import json
import re
import tempfile
import threading
from pathlib import Path

import catalog


BUNDLED = Path(__file__).resolve().with_name('armory.json')
CACHE = catalog.DATA_DIR / 'armory.local.json'
LOCK = threading.Lock()
FILE = re.compile(r'[A-Za-z0-9_.-]+\.png')
KINDS = ('basic', 'normal', 'radiant', 'artifact', 'emblem', 'support', 'spatula', 'consumable', 'misc')


def icon_url(version, folder, name):
    if isinstance(name, str) and FILE.fullmatch(name):
        return f'{catalog.DDRAGON}/cdn/{version}/img/tft-{folder}/{name}'
    return ''


def profiles(set_number, units, identifiers):
    aliases = catalog.SEASONS.get(set_number, {}).get('aliases', {})
    result = {}
    for key in identifiers:
        raw = units.get(key, units.get(aliases.get(key), {}))
        ability = raw.get('ability', {}).get('description', '') or ''
        result[key] = {'role': (raw.get('role') or '').removeprefix('DA_Role_'),
                       'scaling': sorted(set(re.findall(r'%i:scale(AD|AP|Health)%', ability, re.I)))}
    return result


def item_context(raw):
    description = re.sub(r'<br\s*/?>', ' ', raw.get('description') or '', flags=re.I)
    description = re.sub(r'<[^>]+>|%i:[^%]+%', '', description)
    return {'classes': [tag.split('.')[-1] for tag in raw.get('tags', []) if tag.startswith('Item.Equippable.Category.')],
            'recipe': raw.get('buildsFrom', []), 'passive': ' '.join(description.split())[:450]}


def normalize(champions, official_items, item_stats):
    version = champions['version']
    if version != official_items['version'] or len(official_items['data']) < 20:
        raise ValueError('아이템 데이터의 패치 버전을 확인할 수 없습니다.')
    portraits = {identifier: icon_url(version, 'champion', unit.get('image', {}).get('icon'))
                 for identifier, unit in champions['data'].items()}
    name_matches = {}
    for identifier, item in item_stats.items():
        name_matches.setdefault(item['name'], []).append(identifier)
    entries = []
    used_stats = set()
    for identifier, official in official_items['data'].items():
        matches = name_matches.get(official['name'], [])
        stat_id = identifier if identifier in item_stats else matches[0] if len(matches) == 1 else ''
        raw = item_stats.get(stat_id, {})
        if stat_id:
            used_stats.add(stat_id)
        entries.append(item_entry(identifier, official['name'], raw,
                                  icon_url(version, 'item', official.get('image', {}).get('full'))))
    for identifier, raw in item_stats.items():
        if identifier not in used_stats:
            entries.append(item_entry(identifier, raw['name'], raw, ''))
    entries.sort(key=lambda item: (KINDS.index(item['kind']), item['name']))
    return {'version': version, 'portraits': portraits, 'items': entries}


def item_entry(identifier, name, raw, icon):
    kind = raw.get('kind', 'misc')
    if kind not in KINDS:
        kind = 'misc'
    tags = raw.get('tags', [])
    equipable = kind not in ('consumable', 'spatula') and (kind != 'misc' or any(
        tag.startswith('Item.Equippable.Item.Set') for tag in tags))
    return {**item_context(raw), 'id': identifier, 'name': name, 'kind': kind, 'icon': icon, 'equipable': equipable,
            'stats': {key: amount for key, amount in raw.get('stats', {}).items()
                      if type(amount) in (int, float)}}


def valid(data, version, set_number):
    try:
        items, portraits, roles = data['items'], data['portraits'], data['profiles']
        return (data['version'] == version and data['set'] == set_number
                and isinstance(portraits, dict) and bool(portraits) and isinstance(roles, dict)
                and portraits.keys() == roles.keys()
                and all(isinstance(url, str) and url for url in portraits.values())
                and all(isinstance(entry.get('role'), str) and isinstance(entry.get('scaling'), list)
                        for entry in roles.values())
                and isinstance(items, list) and len(items) >= 20
                and len({i['id'] for i in items}) == len(items)
                and any(i['equipable'] and i['stats'] for i in items)
                and all(isinstance(i['id'], str) and i['id'] and isinstance(i['name'], str)
                        and i['kind'] in KINDS and type(i['equipable']) is bool
                        and isinstance(i['stats'], dict) and all(map(catalog.number, i['stats'].values()))
                        for i in items))
    except catalog.BAD_DATA:
        return False


def matches(data, roster):
    return (valid(data, roster['dataVersion'], roster['set'])
            and data['portraits'].keys() == {u['id'] for u in roster['units']})


def combat_revision(data):
    # Active passive rules are pinned to the reviewed item descriptions.
    # Ignore names, image URLs and ordering, but fail closed if a tooltip changes.
    items = {i['id']: [i['kind'], i['equipable'], i['stats'],
                     ' '.join(str(i.get('passive', '')).split()) if i['kind'] in ('normal', 'radiant', 'artifact', 'support') else '']
             for i in data['items']}
    return catalog.signature([data['set'], data['version'], items, data['profiles']])


def load(version, set_number):
    with LOCK:
        if not re.fullmatch(r'\d+\.\d+\.\d+', version) or not 1 <= set_number <= 99:
            raise ValueError('잘못된 세트 또는 버전입니다.')
        cache = CACHE.with_name(f'armory-{set_number}-{version}.json')
        for path in (BUNDLED, cache, CACHE):
            try:
                local = json.loads(path.read_bytes())
                if valid(local, version, set_number):
                    return local
            except catalog.BAD_DATA:
                continue
        try:
            prefix = f'{catalog.DDRAGON}/cdn/{version}/data/ko_KR'
            roster = json.loads(catalog.get_url(f'{prefix}/tft-champion.json')[0])
            official = json.loads(catalog.get_url(f'{prefix}/tft-item.json')[0])
            stats = json.loads(catalog.get_url(f'{catalog.STATS_HOST}/set{set_number}/ko_kr/items')[0])
            if not stats or not roster.get('data'):
                raise ValueError('현재 시즌의 기물·아이템 데이터가 비어 있습니다.')
            normalized = normalize(roster, official, stats)
            normalized['set'] = set_number
            units = json.loads(catalog.get_url(f'{catalog.STATS_HOST}/set{set_number}/ko_kr/units')[0])
            normalized['profiles'] = profiles(set_number, units, normalized['portraits'])
            if not valid(normalized, version, set_number):
                raise ValueError('기물·아이템 도감 버전이 다르거나 일부 데이터가 누락됐습니다.')
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=CACHE.parent, delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(normalized, handle, ensure_ascii=False, separators=(',', ':'))
            try:
                temporary.replace(cache)
            finally:
                temporary.unlink(missing_ok=True)
            return normalized
        except catalog.BAD_DATA:
            return {'version': '', 'set': set_number, 'portraits': {}, 'items': []}
