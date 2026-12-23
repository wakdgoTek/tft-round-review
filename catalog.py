import hashlib
import html
import json
import math
import os
import re
import tempfile
import threading
from calendar import month_name
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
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
        # Alternate abilities not present in Data Dragon's playable roster.
        'forms': ('DA_SeraphineRisingStar19', 'DA_SeraphineSuperstar19',
                  'DA_Sona19_Heartsteel', 'DA_Sona19_IonicSpark', 'DA_Sona19_KDA',
                  'DA_Sona19_Pentakill', 'DA_Sona19_TrueDamage'),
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


def signature(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def rule_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('비어 있는 스킬 또는 특성 설명입니다.')
    return ' '.join(value.split())


def rule_digest(checks):
    # Labels are for explaining the difference. They are not combat inputs.
    return signature({key: row[1] for key, row in checks.items()})


def mechanics(set_number, units, stats, traits):
    """Fingerprint fields lost when the short stat cards are extracted."""
    season = SEASONS.get(set_number, {})
    aliases = season.get('aliases', {})
    skills, thresholds = {}, {}
    ids = {u['id']: u['label'] for u in units}
    ids.update({key: stats[key]['name'] for key in season.get('forms', ())})
    required = {t for u in units for t in u['traits']}
    for key, label in ids.items():
        raw = stats[key] if key in stats else stats[aliases[key]]
        ability = raw['ability']
        calculations = ability['calculations']
        if not isinstance(calculations, dict):
            raise ValueError('스킬 계산식 형식이 달라졌습니다.')
        memberships = sorted((raw.get('origin') or []) + (raw.get('class') or []))
        required.update(memberships)
        skills[key] = [rule_text(label), signature([
            rule_text(ability['description']), calculations,
            ability.get('manaStart'), ability.get('manaCost'), raw.get('role'), memberships])]
    if not required:
        raise ValueError('확인할 특성 데이터가 없습니다.')
    for key in sorted(required):
        trait = traits[key]
        bonuses = []
        for tier in trait['bonuses']:
            start, end = tier['needed'], tier['max']
            if (type(start) is not int or start < 1
                    or (end is not None and (type(end) is not int or end < start))):
                raise ValueError('특성 활성 인원이 올바르지 않습니다.')
            bonuses.append([start, end, rule_text(tier['effect'])])
        if not bonuses:
            raise ValueError('특성 구간 정보가 없습니다.')
        bonuses.sort(key=lambda b: b[0])
        thresholds[key] = [rule_text(trait['name']), signature([
            ' '.join(trait['description'].split()), bonuses])]
    return {'skillChecks': skills, 'skillRevision': rule_digest(skills),
            'traitChecks': thresholds, 'traitRevision': rule_digest(thresholds)}


def validate_mechanics(data):
    # All four fields are absent on legacy offline snapshots.
    if not {'skillChecks', 'traitChecks', 'skillRevision', 'traitRevision'}.intersection(data):
        return
    skills = {u['id'] for u in data['units']}
    skills.update(SEASONS.get(data['set'], {}).get('forms', ()))
    traits = {t for u in data['units'] for t in u['traits']}
    for group, required in [('skill', skills), ('trait', traits)]:
        rows = data.get(group + 'Checks')
        if (not isinstance(rows, dict) or not rows or not required.issubset(rows)
                or not all(isinstance(row, list) and len(row) == 2 and rule_text(row[0])
                           and isinstance(row[1], str) and re.fullmatch(r'[a-f0-9]{16}', row[1])
                           for row in rows.values())
                or rule_digest(rows) != data.get(group + 'Revision')):
            raise ValueError('스킬·특성 비교 정보가 올바르지 않습니다.')


def with_bundled_checks(data):
    # Offline upgrades can use the reviewed package, but never attest an
    # unrecognized local revision or claim a fresh comparison took place.
    if 'skillChecks' in data:
        return data
    shipped = read_snapshot(BUNDLED)
    if ('skillChecks' in shipped and shipped.get('statsPublished')
            and all(data.get(k) == shipped[k] for k in
                    ('set', 'patchAtSync', 'dataVersion', 'dataRevision', 'statsPublished'))):
        data.update({k: shipped[k] for k in ('skillChecks', 'skillRevision', 'traitChecks', 'traitRevision')})
        data['traitsPublished'] = shipped.get('traitsPublished', '')
        data['checksFromBundle'] = True
    return data


def valid_unit(unit):
    stats, ability = unit['stats'], unit['ability']
    return (all(isinstance(unit[k], str) and unit[k].strip() for k in ('id', 'label', 'name'))
            and number(unit['cost']) and unit['cost'] >= 0
            and all(number(stats[k]) and stats[k] >= 0 for k in
                    ('hp', 'ad', 'as', 'range', 'armor', 'mr', 'startMana', 'maxMana'))
            and stats['hp'] > 0 and stats['as'] > 0 and stats['range'] > 0
            and isinstance(ability['name'], str) and bool(ability['name'].strip())
            and isinstance(unit['traits'], list) and all(isinstance(t, str) for t in unit['traits'])
            and isinstance(ability['effects'], list)
            and all(isinstance(e['label'], str) and type(e['percent']) is bool
                    and isinstance(e['values'], list) and e['values'] and all(map(number, e['values']))
                    for e in ability['effects']))


def validate(data):
    units = data['units']
    if (not isinstance(units, list) or not units or data['complete'] != len(units)
            or len({u['id'] for u in units}) != len(units) or not all(map(valid_unit, units))
            or data['dataRevision'] != signature(units)):
        raise ValueError('기물 수치 또는 버전 식별값이 일치하지 않습니다.')
    if (not re.fullmatch(r'\d+\.\d+\.\d+', data['dataVersion'])
            or not re.fullmatch(r'\d+\.\d+', data['patchAtSync'])
            or int(data['patchAtSync'].split('.')[0]) != data['set']
            or datetime.fromisoformat(data['checked']).tzinfo is None
            or datetime.fromisoformat(data['synced']).tzinfo is None
            or not isinstance(data.get('traitsPublished', ''), str)
            or not isinstance(data['changes'], list)
            or not isinstance(data.get('appliedRevisions', []), list)
            or not all(isinstance(value, str) and value.strip() for value in data.get('appliedRevisions', []))
            or not all(isinstance(data['notes'][key], list) for key in ('recent', 'revisions'))
            or not all(isinstance(data['notes'][key], str) for key in ('patch', 'revision', 'url'))
            or not all(isinstance(data['sources'][key], str) for key in ('stats', 'roster'))):
        raise ValueError('저장한 패치 정보가 올바르지 않습니다.')
    validate_mechanics(data)


@lru_cache(maxsize=6)
def verified(raw):
    # Cache the validation result, never a mutable catalog shared by requests.
    validate(json.loads(raw))
    return True


def read_snapshot(path):
    raw = path.read_bytes()
    verified(raw)
    return json.loads(raw)


BAD_DATA = (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, IndexError)


def load():
    rejected = False
    for path in (LOCAL, LEGACY, BUNDLED):
        try:
            data = with_bundled_checks(read_snapshot(path))
        except FileNotFoundError:
            continue
        except BAD_DATA:
            rejected = True
            continue
        if rejected:
            data['updateStatus'] = '저장된 기물 목록을 검증하지 못해 정상 사본을 열었습니다. 패치 갱신으로 재시도하세요.'
        return data
    raise RuntimeError('정상적인 기물 목록 파일을 읽을 수 없습니다.')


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


def normalize(roster, stats, notes, modified, checked, traits):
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
    return {'set': set_number, 'patchAtSync': notes['patch'], 'dataVersion': version, 'dataRevision': signature(units),
            **mechanics(set_number, units, stats, traits),
            'statsPublished': modified, 'synced': checked, 'units': units, 'complete': complete,
            'sources': {'roster': f'{DDRAGON}/cdn/{version}/data/ko_KR/tft-champion.json',
                        'stats': f'{STATS_HOST}/set{set_number}/ko_kr/units'},
            'notes': notes, 'appliedRevisions': notes['revisions'], 'checked': checked, 'changes': []}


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
    for group, label in [('skill', '스킬 설명·계수·역할'), ('trait', '특성 구간·효과')]:
        earlier, later = old.get(group + 'Checks'), new.get(group + 'Checks')
        if not earlier or not later:
            continue
        for key in sorted(earlier.keys() | later.keys()):
            action = '추가' if key not in earlier else '제거' if key not in later else '변경'
            if action == '변경' and earlier[key][1] == later[key][1]:
                continue
            diff.append({'unit': (later.get(key) or earlier[key])[0], 'kind': group,
                         'field': f'{label} 원본 {action}'})
    return diff


def feed_behind(modified, prior, published, *, require_date=False):
    """Guard against stale mirrors. A rules-only hotfix requires dated evidence."""
    if not modified:
        return require_date
    try:
        stamp = parsedate_to_datetime(modified)
        return ((prior and stamp < parsedate_to_datetime(prior))
                or stamp < datetime.fromisoformat(published.replace('Z', '+00:00')))
    except (TypeError, ValueError, OverflowError):
        return True


def notes_timestamp(notes):
    try:
        published = datetime.fromisoformat(notes['published'].replace('Z', '+00:00'))
    except ValueError:
        return notes['published']
    dates = [published]
    months = {name.upper(): i for i, name in enumerate(month_name) if i}
    for revision in notes['revisions']:
        parts = revision.upper().split()
        if len(parts) < 2:
            continue
        name, day = parts[:2]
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


def patch_path(label):
    if not re.fullmatch(r'\d{1,2}\.\d{1,2}', label):
        raise ValueError('잘못된 패치 번호입니다.')
    return LOCAL.with_name(f'catalog-patch-{label}.json')


def applied_notes(data):
    if 'appliedNotesRevision' in data:
        return data['appliedNotesRevision'], data.get('appliedRevisions', [])
    if data['notes']['patch'] == data['patchAtSync'] and data['checked'] == data['synced']:
        return data['notes']['revision'], data['notes']['revisions']
    # Older clients replaced the notes on a failed refresh. Recover the last
    # applied notes only when the complete bundled roster is an exact match.
    try:
        shipped = read_snapshot(BUNDLED)
    except BAD_DATA:
        return None, []
    if (all(data[key] == shipped[key] for key in ('patchAtSync', 'dataVersion', 'dataRevision'))
            and shipped['notes']['patch'] == shipped['patchAtSync'] and shipped['checked'] == shipped['synced']):
        return shipped['notes']['revision'], shipped['notes']['revisions']
    return None, []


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


def fetch_roster(version, notes, checked):
    """Read the data sources once. The maintenance check never touches the user cache."""
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise ValueError('Data Dragon 버전 형식이 바뀌었습니다.')
    roster = json.loads(get_url(f'{DDRAGON}/cdn/{version}/data/ko_KR/tft-champion.json')[0])
    set_number = int(notes['patch'].split('.')[0])
    raw, modified = get_url(f'{STATS_HOST}/set{set_number}/ko_kr/units')
    trait_raw, traits_modified = get_url(f'{STATS_HOST}/set{set_number}/ko_kr/traits')
    updated = normalize(roster, json.loads(raw), notes, modified, checked, json.loads(trait_raw))
    validate(updated)
    if updated['dataVersion'] != version or updated['patchAtSync'] != notes['patch']:
        raise ValueError('요청한 버전과 제공처의 데이터가 다릅니다.')
    updated['traitsPublished'] = traits_modified
    return updated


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
        if not re.fullmatch(r'\d{1,2}\.\d{1,2}', notes['patch']):
            raise ValueError('패치 번호를 확인하지 못했습니다.')
        if tuple(map(int, notes['patch'].split('.'))) < tuple(map(int, previous['patchAtSync'].split('.'))):
            return dict(previous, updateStatus='이전 패치 공지가 반환되어 저장된 최신 수치를 유지했습니다.')
        applied, revisions = applied_notes(previous)
        pending = dict(previous, notes=notes, checked=checked, appliedRevisions=revisions,
                       appliedNotesRevision=applied, updateStatus='기물 수치 확인이 끝나지 않아 기존 버전을 유지합니다.')
        try:
            realm = json.loads(get_url(f'{DDRAGON}/realms/kr.json')[0])
            version = realm['v']
            updated = fetch_roster(version, notes, checked)
            set_number = updated['set']
            modified, traits_modified = updated['statsPublished'], updated['traitsPublished']
            if tuple(map(int, version.split('.'))) < tuple(map(int, previous['dataVersion'].split('.'))):
                raise ValueError('제공처의 패치 또는 버전이 이전보다 오래됐습니다.')
            published = notes_timestamp(notes)
            cards_unchanged = updated['dataRevision'] == previous['dataRevision']
            skills_changed = updated['skillRevision'] != previous.get('skillRevision')
            traits_changed = updated['traitRevision'] != previous.get('traitRevision')
            unchanged = cards_unchanged and not (skills_changed or traits_changed)
            # Compare with the last *applied* notes, not the most recent failed check.
            waiting = previous['patchAtSync'] != notes['patch'] or applied != notes['revision']
            # A changed trait can be the entire hotfix. An unchanged unit feed
            # need not be republished. New metadata on a legacy cache alone
            # cannot establish that the hotfix has been applied.
            rules_only = waiting and cards_unchanged
            source_behind = rules_only and not previous.get('skillRevision')
            if skills_changed or not cards_unchanged:
                source_behind = source_behind or feed_behind(
                    modified, previous.get('statsPublished'), published, require_date=rules_only)
            if traits_changed:
                source_behind = source_behind or feed_behind(
                    traits_modified, previous.get('traitsPublished'), published, require_date=rules_only)
            if source_behind or (unchanged and waiting):
                pending['updateStatus'] = '패치 노트가 수치보다 앞서 있어 기존 버전을 유지합니다.'
                save(pending)
                return pending
            if not traits_changed and not traits_modified and previous.get('traitsPublished'):
                updated['traitsPublished'] = previous['traitsPublished']
            updated['appliedNotesRevision'] = notes['revision']
            updated['appliedRevisions'] = notes['revisions']
            import armory
            if not armory.matches(armory.load(version, set_number), updated):
                pending['updateStatus'] = '기물·초상화·아이템 버전이 일치할 때까지 기존 버전을 유지합니다.'
                save(pending)
                return pending
            if previous['patchAtSync'] != updated['patchAtSync']:
                save(previous, patch_path(previous['patchAtSync']))
            if set_number != previous['set']:
                save(previous, archive_path(previous['set']))
            updated['changes'] = previous.get('changes', []) if unchanged else differences(previous, updated)
            updated['updateStatus'] = ('기물·스킬·특성 원본에 변화가 없습니다.' if unchanged else
                                       '기물·스킬·특성 데이터를 갱신했습니다. 변경 내역을 확인하세요.')
        except BAD_DATA:
            pending['updateStatus'] = '기물·스킬·특성 원본을 확인하지 못해 기존 버전을 유지합니다.'
            save(pending)
            return pending
        save(updated)
        return updated
