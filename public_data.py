import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from recordings import read_json, write_json
from tft_stats import MATCH_ID, PUBLIC_QUEUES, RiotError, TftStats, format_history_match, platform_region


DEFAULT_PUBLIC_API_URL = ''
SNAPSHOT_TTL = 90
MAX_RESPONSE = 2 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args):
        raise RiotError('공용 조회 서버 주소를 확인해 주세요.')


class PublicTftStats(TftStats):
    shared = True

    def __init__(self, data_dir, url, recorder=None):
        super().__init__(data_dir, recorder)
        destination = urlsplit(url)
        loopback = destination.scheme == 'http' and destination.hostname == '127.0.0.1'
        if (not (destination.scheme == 'https' or loopback) or not destination.hostname
                or destination.username is not None or destination.query or destination.fragment):
            raise ValueError('TFT_PUBLIC_API_URL must be an HTTPS URL or a loopback test URL.')
        self.base_url = url.rstrip('/')
        self.checked = {}
        self.opener = build_opener(NoRedirect())

    def public_request(self, path, payload=None):
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
        request = Request(self.base_url + '/api/v1/' + path, data=body,
                          headers={'Accept': 'application/json', 'Content-Type': 'application/json',
                                   'User-Agent': 'TFT-Round-Review (+https://wakdgotek.github.io/tft-round-review/)'})
        try:
            with self.opener.open(request, timeout=15) as response:
                content = response.read(MAX_RESPONSE + 1)
            if len(content) > MAX_RESPONSE:
                raise RiotError('공용 서버의 응답이 너무 큽니다.')
            result = json.loads(content)
            if not isinstance(result, dict):
                raise RiotError('공용 서버의 응답 형식을 확인할 수 없습니다.')
            return result
        except HTTPError as error:
            if error.code == 429:
                raise RiotError('검색 요청이 많습니다. 잠시 뒤 다시 시도해 주세요.') from None
            if error.code == 404 and path == 'history':
                raise RiotError('해당 Riot ID의 전적을 찾지 못했습니다.') from None
            raise RiotError('지금은 공용 서버에서 조회할 수 없습니다.') from None
        except (URLError, TimeoutError, ValueError):
            raise RiotError('공용 서버에 연결할 수 없습니다.') from None

    def history(self, riot_id, platform, requested_key, count, own=False):
        platform_region(platform)
        result = self.public_request('history', {'riotId': riot_id, 'platform': platform, 'count': count})
        if result.get('format') == 'completed-tft-v1':
            current, roster, items = self._data()
            try:
                result['matches'] = [
                    format_history_match(game['id'], game['reviewRef'], game['info'], game['player'], current, roster, items)
                    for game in result['matches']
                    if MATCH_ID.fullmatch(game['id']) and re.fullmatch(r'[0-9a-f]{64}', game['reviewRef'])
                    and game['info']['queue_id'] in PUBLIC_QUEUES
                ]
            except (KeyError, TypeError, AttributeError):
                raise RiotError('공용 서버의 전적 형식을 확인할 수 없습니다.') from None
        for game in result['matches']:
            game['own'] = False
        self.remember_matches(result['matches'])
        return result

    def tiers(self, platform):
        platform_region(platform)
        return read_json(self.root / f'shared-tiers-{platform}.json',
                         {'platform': platform, 'updated': None, 'source': 'shared', 'patches': {}})

    def overview_tiers(self, platform):
        return self._snapshot(platform, force=False)

    def sample_tiers(self, platform, requested_key):
        return self._snapshot(platform, force=True)

    def _snapshot(self, platform, force):
        with self.sample_lock:
            cached = self.tiers(platform)
            checked, stale = self.checked.get(platform, (-SNAPSHOT_TTL, False))
            if not force and time.monotonic() - checked < SNAPSHOT_TTL:
                return {**cached, 'stale': True} if stale else cached
            try:
                snapshot = self.public_request('tiers?' + urlencode({'platform': platform}))
            except RiotError:
                if not force:
                    self.checked[platform] = (time.monotonic(), True)
                    return {**cached, 'stale': True}
                raise
            if snapshot.get('platform') != platform or not isinstance(snapshot.get('patches'), dict):
                raise RiotError('공용 티어덱의 서버와 패치 정보를 확인할 수 없습니다.')
            self.root.mkdir(parents=True, exist_ok=True)
            write_json(self.root / f'shared-tiers-{platform}.json', snapshot)
            self.checked[platform] = (time.monotonic(), False)
            return snapshot


def create_tft_stats(data_dir, recorder=None):
    url = os.environ.get('TFT_PUBLIC_API_URL', DEFAULT_PUBLIC_API_URL).strip()
    return PublicTftStats(data_dir, url, recorder) if url else TftStats(data_dir, recorder)
