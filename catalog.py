import hashlib
import html
import json
import os
import re
import tempfile
import threading
from calendar import month_name
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
BUNDLED = ROOT / 'catalog.json'
LEGACY = ROOT / 'catalog.local.json'
DATA_DIR = Path(os.environ['LOCALAPPDATA']) / 'TftRoundReview' if 'LOCALAPPDATA' in os.environ else Path.home() / '.local' / 'share' / 'tft-round-review'
LOCAL = Path(os.environ.get('TFT_REVIEW_CATALOG_CACHE', DATA_DIR / 'catalog.local.json'))
RIOT = 'https://teamfighttactics.leagueoflegends.com'
PATCH_INDEX = f'{RIOT}/ko-kr/news/tags/patch-notes/'
DDRAGON = 'https://ddragon.leagueoflegends.com'
STATS_HOST = 'https://utils.iesdev.com/static/json/tftTest'
PATCH_PATH = re.compile(r'/ko-kr/news/game-updates/teamfight-tactics-patch-(\d+)-(\d+)(?:-[a-z0-9-]+)?/?')
NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)
# Optional corrections for a specific roster. New seasons work without an entry.
SEASONS = {
    19: {
        'aliases': {'DA_19_Ahri': 'DA_Ahri19', 'DA_Seraphine19_Indie': 'DA_SeraphineIndie19'},
        'variants': {'DA_AkaliKDA19': 'K/DA', 'DA_Akali_TrueDamage19': 'True Damage'},
        'health': dict.fromkeys(('DA_Locke19', 'DA_Shyvana19', 'DA_Sona19', 'DA_Tibbers19'), 1000),
        'examples': [
            ('바루스 물리 조합', ('세트', '릴리아', '케인', '나르', '바루스', '조이'), '바루스', ('무한의 대검', '죽음의 검', '거인 학살자')),
            ('아리 주문력 조합', ('가렌', '레오나', '애니', '룰루', '럭스', '아리'), '아리', ('대천사의 지팡이', '라바돈의 죽음모자', '거인 학살자')),
        ],
    },
}
EFFECTS = {'magicdamage': '마법 피해', 'physicaldamage': '물리 피해', 'truedamage': '고정 피해',
           'scalehealth': '체력 계열', 'tftbonus': '추가 효과', 'healing': '회복', 'shield': '보호막'}
EFFECT_TAG = re.compile(r'<(' + '|'.join(EFFECTS) + r')\b[^>]*>(.*?)</\1>', re.DOTALL | re.IGNORECASE)
NUMBER = re.compile(r'(?<![\w.])-?\d+(?:\.\d+)?(?:\s*/\s*-?\d+(?:\.\d+)?){0,5}%?')
LOCK = threading.Lock()


def load():
    for path in (LOCAL, LEGACY, BUNDLED):
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
    raise RuntimeError('기물 목록 파일을 읽을 수 없습니다.')


def get_url(url):
    request = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'})
    with urlopen(request, timeout=12) as response:
        data = response.read(4 * 1024 * 1024 + 1)
        if len(data) > 4 * 1024 * 1024:
            raise ValueError('데이터 제공처의 응답 용량이 너무 큽니다.')
        return data, response.headers.get('Last-Modified', '')


def parse_page(raw):
    found = NEXT_DATA.search(raw.decode('utf-8'))
    if not found:
        raise ValueError('Riot 패치 노트의 게시 데이터를 읽을 수 없습니다.')
    return json.loads(found[1])['props']['pageProps']['page']


def notes_from(index, article):
    entries = []
    for blade in parse_page(index)['blades']:
        for item in blade.get('items', []):
            path = item.get('action', {}).get('payload', {}).get('url', '')
            match = PATCH_PATH.fullmatch(path)
            if match:
                entries.append({'patch': f'{match[1]}.{match[2]}', 'title': item['title'],
                                'url': RIOT + path.rstrip('/') + '/', 'published': item.get('publishedAt', '')})
    if not entries:
        raise ValueError('Riot의 최신 패치 노트를 찾을 수 없습니다.')
    result = dict(entries[0])
    relevant = [blade for blade in parse_page(article)['blades'] if 'characters' in blade or 'richText' in blade]
    hotfix = next((blade for blade in relevant if blade.get('fragmentId') == 'MID-PATCH UPDATES'), {})
    result['revisions'] = [change['title'] for char in hotfix.get('characters', []) for change in char.get('changes', [])
                           if re.match(r'(?:JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\s+\d', change.get('title', ''), re.I)]
    result['sections'] = [blade['title'] for blade in relevant if blade.get('title')]
    result['revision'] = hashlib.sha256(json.dumps(relevant, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    result['recent'] = entries[:6]
    return result


def unit_effects(description):
    found = []
    for match in EFFECT_TAG.finditer(description):
        contents = re.sub(r'%i:[^%]*%|<[^>]+>', '', html.unescape(match[2]))
        label = EFFECTS[match[1].lower()]
        following = description[match.end():match.end() + 26]
        if label == '추가 효과' and re.match(r'\s*(?:의\s*)?보호막', following):
            label = '보호막'
        for token in NUMBER.findall(contents):
            item = {'label': label, 'values': [float(value.strip()) for value in token.rstrip('%').split('/')],
                    'percent': token.endswith('%')}
            if item not in found:
                found.append(item)
    return found


def normalize(roster, stats, notes, modified, checked):
    set_number = int(notes['patch'].split('.')[0])
    season = SEASONS.get(set_number, {})
    units = []
    for unit_id, official in roster['data'].items():
        raw = stats.get(unit_id, stats.get(season.get('aliases', {}).get(unit_id, ''), {}))
        defense = raw.get('stats', {}).get('defense', {})
        offense = raw.get('stats', {}).get('offense', {})
        ability = raw.get('ability', {})
        name = official['name']
        variant = season.get('variants', {}).get(unit_id)
        start, maximum = ability.get('manaStart'), ability.get('manaCost')
        stats_row = {'hp': defense.get('health') or season.get('health', {}).get(unit_id), 'ad': offense.get('damage'),
                     'as': offense.get('attackSpeed'), 'range': offense.get('range'), 'armor': defense.get('armor'),
                     'mr': defense.get('magicResist'), 'startMana': start, 'maxMana': maximum}
        units.append({'id': unit_id, 'name': name, 'label': f'{name} ({variant})' if variant else name,
                      'cost': official.get('cost'), 'stats': stats_row,
                      'ability': {'name': ability.get('name') or '', 'effects': unit_effects(ability.get('description') or '')},
                      'traits': [value for value in (raw.get('origin') or []) + (raw.get('class') or []) if isinstance(value, str)]})
    if not units:
        raise ValueError('Riot의 기물 목록이 비어 있습니다.')
    units.sort(key=lambda unit: (unit['cost'] or 99, unit['label']))
    complete = sum(bool(unit['ability']['name'] and all(isinstance(unit['stats'][key], (int, float)) for key in ('hp', 'ad', 'as', 'range', 'armor', 'mr'))) for unit in units)
    version = roster['version']
    signature = hashlib.sha256(json.dumps(units, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    return {'set': set_number, 'patchAtSync': notes['patch'], 'dataVersion': version, 'dataRevision': signature,
            'statsPublished': modified, 'synced': checked, 'units': units, 'complete': complete,
            'sources': {'roster': f'{DDRAGON}/cdn/{version}/data/ko_KR/tft-champion.json',
                        'stats': f'{STATS_HOST}/set{set_number}/ko_kr/units'},
            'notes': notes, 'checked': checked, 'changes': []}


def differences(old, new):
    before = {unit['id']: unit for unit in old['units']}
    after = {unit['id']: unit for unit in new['units']}
    diff = []
    for unit_id, unit in after.items():
        previous = before.get(unit_id)
        if previous is None:
            diff.append({'unit': unit['label'], 'field': '기물 추가'})
            continue
        fields = {'hp': '체력', 'ad': '공격력', 'as': '공격 속도', 'range': '사거리', 'armor': '방어력',
                  'mr': '마법 저항력', 'startMana': '시작 마나', 'maxMana': '최대 마나'}
        for key, label in fields.items():
            left, right = previous['stats'].get(key), unit['stats'].get(key)
            if left != right:
                diff.append({'unit': unit['label'], 'field': label, 'before': left, 'after': right})
        old_ability, ability = previous['ability'], unit['ability']
        if old_ability['name'] != ability['name']:
            diff.append({'unit': unit['label'], 'field': '스킬 이름', 'before': old_ability['name'], 'after': ability['name']})
        old_groups, groups = old_ability['effects'], ability['effects']
        if [item['label'] for item in old_groups] == [item['label'] for item in groups]:
            for left, right in zip(old_groups, groups):
                if left != right:
                    text = lambda item: ' / '.join(f"{value:g}{'%' if item['percent'] else ''}" for value in item['values'])
                    diff.append({'unit': unit['label'], 'field': '스킬 ' + right['label'], 'before': text(left), 'after': text(right)})
        elif old_groups != groups:
            diff.append({'unit': unit['label'], 'field': '스킬 효과 항목 변경'})
        if previous['traits'] != unit['traits'] or previous['cost'] != unit['cost']:
            diff.append({'unit': unit['label'], 'field': '특성 또는 코스트 변경'})
    diff.extend({'unit': unit['label'], 'field': '기물 제거'} for key, unit in before.items() if key not in after)
    return diff


def is_older(left, right):
    try:
        return parsedate_to_datetime(left) < datetime.fromisoformat(right.replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return False


def notes_timestamp(notes):
    try:
        published = datetime.fromisoformat(notes['published'].replace('Z', '+00:00'))
    except ValueError:
        return notes['published']
    dates = [published]
    months = {name.upper(): i for i, name in enumerate(month_name) if i}
    for revision in notes['revisions']:
        name, day = revision.upper().split()[:2]
        change_month = months.get(name)
        change_day = re.match(r'\d+', day)
        if change_month and change_day:
            year = published.year + (published.month == 12 and change_month == 1)
            try:
                dates.append(datetime(year, change_month, int(change_day[0]), tzinfo=timezone.utc))
            except ValueError:
                continue
    return max(dates).isoformat()


def archive_path(set_number):
    return LOCAL.with_name(f'catalog-set-{set_number}.json')


def save(updated, path=None):
    path = LOCAL if path is None else path
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        json.dump(updated, stream, ensure_ascii=False, separators=(',', ':'))
    try:
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def refresh(force=False):
    with LOCK:
        previous = load()
        now = datetime.now(timezone.utc)
        if not force and datetime.fromisoformat(previous['checked']) > now - timedelta(hours=6):
            return previous
        index, _ = get_url(PATCH_INDEX)
        listing = parse_page(index)
        path = next(item['action']['payload']['url'] for blade in listing['blades'] for item in blade.get('items', [])
                    if PATCH_PATH.fullmatch(item.get('action', {}).get('payload', {}).get('url', '')))
        article, _ = get_url(RIOT + path.replace('/ko-kr/', '/en-us/', 1).rstrip('/') + '/')
        notes = notes_from(index, article)
        checked = now.isoformat()
        pending = dict(previous, notes=notes, checked=checked, updateStatus='새 패치 노트를 확인했습니다. 기물 수치 데이터는 기존 버전을 유지합니다.')
        try:
            realm = json.loads(get_url(f'{DDRAGON}/realms/kr.json')[0])
            version = realm['v']
            if not re.fullmatch(r'\d+\.\d+\.\d+', version):
                raise ValueError('Data Dragon 버전 형식이 바뀌었습니다.')
            roster = json.loads(get_url(f'{DDRAGON}/cdn/{version}/data/ko_KR/tft-champion.json')[0])
            set_number = int(notes['patch'].split('.')[0])
            raw, modified = get_url(f'{STATS_HOST}/set{set_number}/ko_kr/units')
            updated = normalize(roster, json.loads(raw), notes, modified, checked)
            source_behind = is_older(modified, notes_timestamp(notes))
            unchanged = updated['dataRevision'] == previous['dataRevision']
            patch_changed = notes['revision'] != previous['notes']['revision']
            if source_behind or updated['complete'] < len(updated['units']):
                save(pending)
                return pending
            if unchanged and (patch_changed or previous['patchAtSync'] != notes['patch'] or '기존 버전을 유지' in previous.get('updateStatus', '')):
                save(pending)
                return pending
            if set_number != previous['set']:
                import armory
                equipment = armory.load(version, set_number)
                if (set_number < previous['set'] or equipment['version'] != version or not equipment['items']
                        or not all(equipment['portraits'].get(unit['id']) for unit in updated['units'])):
                    pending['updateStatus'] = '다음 세트의 기물·아이템 데이터가 준비되면 함께 전환합니다.'
                    save(pending)
                    return pending
                save(previous, archive_path(previous['set']))
            updated['changes'] = previous.get('changes', []) if unchanged else differences(previous, updated)
            updated['updateStatus'] = '기물 데이터가 이미 최신 조회본과 같습니다.' if unchanged else '기물 데이터를 갱신했습니다.'
        except (OSError, ValueError, TypeError, KeyError):
            save(pending)
            return pending
        save(updated)
        return updated
