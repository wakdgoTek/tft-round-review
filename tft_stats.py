import hashlib
import json
import os
import re
import threading
import time
from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from itertools import zip_longest
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

import armory
import catalog
from recordings import read_json, write_json


REGIONS = {
    'KR': 'asia', 'JP1': 'asia', 'NA1': 'americas', 'BR1': 'americas', 'LA1': 'americas', 'LA2': 'americas',
    'EUW1': 'europe', 'EUN1': 'europe', 'TR1': 'europe', 'RU': 'europe',
    'OC1': 'sea', 'SG2': 'sea', 'TW2': 'sea', 'VN2': 'sea', 'PH2': 'sea', 'TH2': 'sea',
}
RANKED_QUEUE = 1100
PUBLIC_QUEUES = {1090, RANKED_QUEUE}
MATCH_ID = re.compile(r'[A-Z0-9]+_\d+')
PUUID = re.compile(r'[A-Za-z0-9_-]{8,128}')
PATCH = re.compile(r'\b(\d{1,2})\.(\d{1,2})(?:\.\d+)?\b')
TIER_TTL = 15 * 60


class RiotError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args):
        raise RiotError('Riot API 응답 주소를 확인하지 못했습니다.')


def get_key(value=''):
    if not isinstance(value, str):
        raise RiotError('Riot API 키 형식을 확인해 주세요.')
    key = value.strip() or os.environ.get('RIOT_API_KEY', '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{10,128}', key):
        raise RiotError('Riot 개발자 포털의 API 키를 입력해 주세요.')
    return key


def parse_riot_id(value):
    if not isinstance(value, str):
        raise RiotError('Riot ID를 이름#태그로 입력해 주세요.')
    name, marker, tag = value.strip().rpartition('#')
    if not marker or not name.strip() or not tag.strip() or '#' in name or len(name) > 50 or len(tag) > 16:
        raise RiotError('Riot ID를 이름#태그로 입력해 주세요.')
    return name.strip(), tag.strip()


def platform_region(platform):
    if not isinstance(platform, str) or platform not in REGIONS:
        raise RiotError('전적을 조회할 서버를 선택해 주세요.')
    return REGIONS[platform]


def match_patch(info, current):
    version = info.get('tft_game_version') or info.get('game_version') or ''
    number = PATCH.search(str(version))
    if not number:
        return '패치 미확인'
    value = f'{number[1]}.{number[2]}'
    return current['patchAtSync'] if value == '.'.join(current['dataVersion'].split('.')[:2]) else value


def safe_number(value):
    return value if type(value) in (int, float) else None


class RiotClient:
    def __init__(self):
        self.lock = threading.Lock()
        self.last = 0.0
        self.limited_until = {}
        self.opener = build_opener(NoRedirect())

    def get(self, host, path, key, params=None):
        url = f'https://{host}.api.riotgames.com{path}'
        if params:
            url += '?' + urlencode(params)
        request = Request(url, headers={'X-Riot-Token': key, 'Accept': 'application/json', 'User-Agent': 'TFT-Round-Review'})
        with self.lock:
            if time.monotonic() < self.limited_until.get(host, 0.0):
                raise RiotError('Riot API 호출 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.', 429)
            interval = 0.12 - (time.monotonic() - self.last)
            if interval > 0:
                time.sleep(interval)
            self.last = time.monotonic()
        try:
            with self.opener.open(request, timeout=12) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code in (401, 403):
                raise RiotError('Riot API 키가 만료됐거나 이 요청에 사용할 권한이 없습니다.', error.code) from None
            if error.code == 404:
                raise RiotError('Riot API에서 요청한 계정이나 전적을 찾지 못했습니다.', 404) from None
            if error.code == 429:
                delay = error.headers.get('Retry-After', '')
                with self.lock:
                    self.limited_until[host] = time.monotonic() + (max(1, int(delay)) if delay.isdecimal() else 60)
                raise RiotError('Riot API 호출 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.', 429) from None
            raise RiotError('Riot API가 일시적으로 응답하지 않습니다.', error.code) from None
        except (URLError, TimeoutError, ValueError):
            raise RiotError('Riot API 응답을 읽지 못했습니다.') from None

    def match_ids(self, host, puuid, key, count):
        if not isinstance(puuid, str) or not PUUID.fullmatch(puuid):
            raise RiotError('Riot 계정 식별자를 확인할 수 없습니다.')
        return [match for match in self.get(host, f'/tft/match/v1/matches/by-puuid/{puuid}/ids', key, {'count': count})
                if isinstance(match, str) and MATCH_ID.fullmatch(match)]


def place_units(units, roster):
    rows = {1: 0, 2: 0, 3: 0, 4: 0}
    columns = (4, 3, 5, 2, 6, 1, 7)
    placed = []
    for unit in units[:28]:
        preferred = 1 if roster.get(unit['id'], {}).get('stats', {}).get('range') == 1 else 4
        row = min((number for number in rows if rows[number] < 7), key=lambda number: abs(number - preferred))
        placed.append({**unit, 'row': row, 'column': columns[rows[row]]})
        rows[row] += 1
    return placed


def name_item(identifier, known):
    if identifier in known or not identifier.startswith('TFT_Item_'):
        return identifier
    tail = identifier.removeprefix('TFT_Item_')
    return next((candidate for candidate in (f'DA_{tail}', f'DA_Component_{tail}') if candidate in known), identifier)


def normalize_player(raw, roster, items):
    units = []
    aliases = {alias: official for season in catalog.SEASONS.values()
               for official, alias in season.get('aliases', {}).items() if official in roster}
    for unit in raw.get('units', []):
        identifier = unit.get('character_id') or unit.get('characterId') or ''
        identifier = aliases.get(identifier, identifier)
        if not identifier:
            continue
        named = roster.get(identifier, {})
        equipped = [name_item(item, items) for item in unit.get('itemNames', unit.get('item_names', []))
                    if isinstance(item, str)][:3]
        stars = unit.get('tier', unit.get('starLevel', 1))
        units.append({'id': identifier, 'name': named.get('label') or unit.get('name') or identifier,
                      'stars': stars if stars in (1, 2, 3, 4) else 1, 'items': equipped,
                      'itemNames': [items.get(item, {}).get('name', item) for item in equipped]})
    traits = [{'id': trait['name'], 'count': trait['num_units'], 'tier': trait.get('tier_current', 0)}
              for trait in raw.get('traits', []) if trait.get('name') and safe_number(trait.get('num_units')) and trait.get('tier_current', 0) > 0]
    return {'placement': safe_number(raw.get('placement')), 'level': safe_number(raw.get('level')),
            'gold': safe_number(raw.get('gold_left')), 'lastRound': safe_number(raw.get('last_round')),
            'damage': safe_number(raw.get('total_damage_to_players')), 'units': place_units(units, roster), 'traits': traits}


def format_history_match(match_id, reference, info, player, current, roster, items, own=False):
    return {**normalize_player(player, roster, items), 'id': match_id,
            'timestamp': safe_number(info.get('game_datetime')), 'seconds': safe_number(info.get('game_length')),
            'patch': match_patch(info, current), 'queue': info.get('queue_id'), 'reviewRef': reference, 'own': own}


def rank_board_key(player):
    if len(player['units']) < 4:
        return None
    traits = sorted(player['traits'], key=lambda value: (-value['count'], -value['tier'], value['id']))
    carries = sorted(player['units'], key=lambda unit: (-len(unit['items']), -unit['stars'], unit['id']))
    return (traits[0]['id'] if traits else '', carries[0]['id'])


def normalize_ranked_match(match, current, roster, items):
    info = match.get('info', {})
    if info.get('queue_id') != RANKED_QUEUE:
        return None
    patch = match_patch(info, current)
    if patch == '패치 미확인':
        return None
    boards = []
    for raw in info.get('participants', []):
        if type(raw.get('placement')) is not int or raw['placement'] not in range(1, 9):
            continue
        player = normalize_player(raw, roster, items)
        boards.append({field: player[field] for field in ('placement', 'units', 'traits')})
    return patch, boards


def aggregate_tiers(matches, current, roster, items):
    samples = (normalize_ranked_match(match, current, roster, items) for match in matches)
    return aggregate_samples((sample for sample in samples if sample), roster)


def aggregate_samples(samples, roster, limit=28):
    groups = defaultdict(lambda: defaultdict(list))
    game_counts = Counter()
    for patch, boards in samples:
        game_counts[patch] += 1
        for player in boards:
            key = rank_board_key(player)
            if key:
                groups[patch][key].append(player)
    patches = {}
    for patch, decks in groups.items():
        total = sum(map(len, decks.values()))
        ranked = []
        for (trait, carry), boards in decks.items():
            boards.sort(key=lambda board: board['placement'])
            count = len(boards)
            average = sum(board['placement'] for board in boards) / count
            score = (average * count + 4.5 * 5) / (count + 5)
            grade = '표본 부족' if count < 3 else 'S' if count >= 5 and score < 4 else 'A' if score < 4.45 else 'B'
            ranked.append({'title': f'{roster.get(carry, {}).get("label", carry)} 덱', 'trait': trait,
                           'id': f'{trait}/{carry}',
                           'tier': grade, 'count': count, 'average': round(average, 2),
                           'top4': round(100 * sum(board['placement'] <= 4 for board in boards) / count, 1),
                           'first': round(100 * sum(board['placement'] == 1 for board in boards) / count, 1),
                           'units': boards[count // 2]['units'], 'score': score})
        ranked.sort(key=lambda deck: (deck['count'] < 3, deck['score'], -deck['count'], deck['title']))
        patches[patch] = {'matches': game_counts[patch], 'boards': total, 'decks': ranked[:limit]}
    return patches


class TftStats:
    shared = False
    def __init__(self, data_dir, recorder=None):
        self.root = data_dir / 'tft-stats'
        self.recorder = recorder
        self.client = RiotClient()
        self.lock = threading.Lock()
        self.sample_lock = threading.Lock()
        self.matches = OrderedDict()
        self.views = OrderedDict()

    def _data(self):
        data = catalog.load()
        equipment = armory.load(data['dataVersion'], data['set'])
        return data, {unit['id']: unit for unit in data['units']}, {item['id']: item for item in equipment['items']}

    def _match(self, region, match_id, key):
        with self.lock:
            cached = self.matches.get(match_id)
        if cached:
            return cached
        result = self.client.get(region, f'/tft/match/v1/matches/{match_id}', key)
        with self.lock:
            self.matches[match_id] = result
            if len(self.matches) > 250:
                self.matches.popitem(last=False)
        return result

    def _fetch(self, region, identifiers, key):
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(lambda match_id: self._match(region, match_id, key), identifiers))

    def history(self, riot_id, platform, requested_key, count, own=False, public_only=False):
        region = platform_region(platform)
        name, tag = parse_riot_id(riot_id)
        key = get_key(requested_key)
        if type(count) is not int or count not in (10, 20):
            raise RiotError('조회 범위를 확인해 주세요.')
        account = self.client.get(region, f'/riot/account/v1/accounts/by-riot-id/{quote(name, safe="")}/{quote(tag, safe="")}', key)
        puuid = account.get('puuid')
        identifiers = self.client.match_ids(region, puuid, key, count)
        current, roster, items = self._data()
        matches = []
        for data in self._fetch(region, identifiers, key):
            info = data.get('info', {})
            if public_only and info.get('queue_id') not in PUBLIC_QUEUES:
                continue
            player = next((raw for raw in info.get('participants', []) if raw.get('puuid') == puuid), None)
            match_id = data.get('metadata', {}).get('match_id', '')
            if not player or not MATCH_ID.fullmatch(match_id):
                continue
            review_key = hashlib.sha256(f'{puuid}/{match_id}'.encode()).hexdigest()
            matches.append(format_history_match(match_id, review_key, info, player, current, roster, items, own))
        if not public_only:
            self.remember_matches(matches)
        return {'name': account.get('gameName') or name, 'tag': account.get('tagLine') or tag, 'platform': platform, 'matches': matches}

    def remember_matches(self, matches):
        with self.lock:
            for details in matches:
                reference = details['reviewRef']
                self.views[reference] = details
                self.views.move_to_end(reference)
                if len(self.views) > 200:
                    self.views.popitem(last=False)

    def _linked_rounds(self, game):
        if not self.recorder or not game.get('own') or not game['timestamp'] or not game['seconds']:
            return None, []
        timestamp = game['timestamp'] / 1000
        matches = []
        for local in self.recorder.matches():
            record = self.recorder.match(local['id'])
            if not record or not record.get('ended') or record['patch'] != game['patch']:
                continue
            start = datetime.fromisoformat(record['started']).timestamp()
            end = datetime.fromisoformat(record['ended']).timestamp()
            duration_matches = abs((end - start) - game['seconds']) <= 140
            start_or_end = min(abs(timestamp - start), abs(timestamp - end), abs(timestamp + game['seconds'] - end)) <= 120
            if duration_matches and start_or_end:
                matches.append(record)
        if len(matches) != 1:
            return None, []
        record = matches[0]
        return record['id'], [dict(stage=group['stage'], verdict=group['review'].get('verdict'), summary=group['review'].get('summary'))
                              for group in record['groups'] if group['review']]

    def match_review(self, reference, ai_key, analyze, *, local=False, cloud=False):
        if not isinstance(reference, str) or not re.fullmatch(r'[a-f0-9]{64}', reference):
            raise RiotError('경기 복기 주소를 확인해 주세요.')
        with self.lock:
            game = self.views.get(reference)
        if not game:
            raise RiotError('전적을 다시 검색하고 경기를 선택해 주세요.')
        linked, rounds = self._linked_rounds(game)
        if cloud:
            return {'linked': linked, 'roundCount': len(rounds), 'analysis': None, 'cloud': True}
        output_path = self.root / (f'local-review-{reference}.json' if local else f'review-{reference}.json')
        cached = read_json(output_path, {})
        if cached.get('linked') == linked and cached.get('roundCount') == len(rounds) and cached.get('analysis'):
            return cached
        result = {'linked': linked, 'roundCount': len(rounds), 'analysis': None}
        if not ai_key and not local:
            return result
        context = {key: value for key, value in game.items() if key not in ('id', 'reviewRef', 'timestamp', 'own')}
        context['units'] = [{key: value for key, value in unit.items() if key not in ('row', 'column')}
                            for unit in context['units']]
        result['analysis'] = analyze(ai_key, {'final': context, 'roundReviews': rounds[:12]})
        with self.lock:
            self.root.mkdir(parents=True, exist_ok=True)
            write_json(output_path, result)
        return result

    def tiers(self, platform):
        platform_region(platform)
        return read_json(self.root / f'tiers-{platform}.json', {'platform': platform, 'updated': None, 'patches': {}})

    def overview_tiers(self, platform):
        return self.tiers(platform)

    def sample_tiers(self, platform, requested_key):
        region = platform_region(platform)
        key = get_key(requested_key)
        with self.sample_lock:
            previous = self.tiers(platform)
            if previous['updated'] and time.time() - previous['updated'] < TIER_TTL:
                return previous
            ladder = self.client.get(platform.lower(), '/tft/league/v1/challenger', key, {'queue': 'RANKED_TFT'})
            members = [entry['puuid'] for entry in sorted(ladder.get('entries', []), key=lambda e: -e.get('leaguePoints', 0))
                       if isinstance(entry.get('puuid'), str) and PUUID.fullmatch(entry['puuid'])][:8]
            if not members:
                raise RiotError('챌린저 래더에서 경기 표본을 찾지 못했습니다.')
            with ThreadPoolExecutor(max_workers=4) as pool:
                pages = list(pool.map(lambda puuid: self.client.match_ids(region, puuid, key, 4), members))
            identifiers = list(dict.fromkeys(identifier for row in zip_longest(*pages) for identifier in row if identifier))
            current, roster, items = self._data()
            patches = aggregate_tiers(self._fetch(region, identifiers[:28], key), current, roster, items)
            if not patches:
                raise RiotError('집계할 랭크 경기 기록이 없습니다.')
            previous['patches'].update(patches)
            previous['updated'] = time.time()
            self.root.mkdir(parents=True, exist_ok=True)
            write_json(self.root / f'tiers-{platform}.json', previous)
            return previous

    def example_decks(self):
        data, roster, items = self._data()
        by_name = {unit['name']: unit for unit in roster.values()}
        by_item = {item['name']: item for item in items.values()}
        choices = catalog.SEASONS.get(data['set'], {}).get('examples', [])
        decks = []
        if not choices:
            fronts = [u['name'] for u in roster.values() if u['stats'].get('range') == 1]
            backs = [u['name'] for u in roster.values() if (u['stats'].get('range') or 0) >= 3]
            names = list(dict.fromkeys(fronts[:3] + backs[:3]))
            choices = [(f"세트 {data['set']} 전열·후열 배치", names, '', ())] if names else []
        for title, names, carry, equipment in choices:
            units = [{'id': by_name[name]['id'], 'name': name, 'stars': 2,
                      'items': [by_item[item]['id'] for item in equipment if item in by_item] if name == carry else [],
                      'itemNames': [item for item in equipment if item in by_item] if name == carry else []}
                     for name in names if name in by_name]
            if units:
                decks.append({'title': title, 'tier': '연구 예시', 'units': place_units(units, roster)})
        return {'patch': data['patchAtSync'], 'decks': decks}

    def pin_deck(self, platform, patch, index, example, expected_deck=None):
        if not isinstance(patch, str) or type(index) is not int or index < 0 or type(example) is not bool:
            raise RiotError('고정할 덱을 다시 선택해 주세요.')
        if example:
            source = self.example_decks()
            decks = source['decks'] if source['patch'] == patch else []
        else:
            decks = self.tiers(platform)['patches'].get(patch, {}).get('decks', [])
        if index >= len(decks):
            raise RiotError('고정할 덱을 다시 선택해 주세요.')
        if expected_deck and decks[index].get('id') != expected_deck:
            raise RiotError('티어덱이 갱신되었습니다. 목록을 새로 고친 뒤 다시 선택해 주세요.')
        pinned = {**decks[index], 'patch': patch}
        with self.lock:
            self.root.mkdir(parents=True, exist_ok=True)
            write_json(self.root / 'overlay-deck.json', pinned)
        return {'title': pinned['title']}

    def overlay_guides(self):
        cached = self.tiers('KR')
        pinned = read_json(self.root / 'overlay-deck.json', None)
        current = catalog.load()
        season = str(current['set'])
        current_patches = [value for value in cached['patches'] if value.split('.')[0] == season]
        if current_patches:
            patch = max(current_patches, key=lambda value: tuple(int(part) for part in value.split('.')))
            guides = cached['patches'][patch]['decks'][:4]
        else:
            examples = self.example_decks()
            patch, guides = examples['patch'], examples['decks']
        results = [{**guide, 'patch': patch} for guide in guides]
        if pinned and pinned.get('patch', '').split('.')[0] == season:
            results = [pinned, *(guide for guide in results if (guide['title'], guide['patch']) != (pinned['title'], pinned['patch']))]
        costs = {unit['id']: unit['cost'] for unit in current['units']}
        return [{**deck, 'set': current['set'], 'units': [
            {**unit, 'cost': costs.get(unit['id'])} for unit in deck['units']]} for deck in results]
