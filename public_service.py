import os
import threading
import time
from collections import OrderedDict, deque
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory
from waitress import serve

from tft_stats import REGIONS, RiotError, TftStats, get_key, parse_riot_id, platform_region
from tier_collection import TierCollector, refresh_periodically


SITE = Path(__file__).resolve().parent / 'docs'
HISTORY_TTL = 120
UNCACHED_LIMIT_PER_MINUTE = 15


class PublicHistory:
    def __init__(self, stats, key):
        self.stats = stats
        self.key = key
        self.cache = OrderedDict()
        self.recent = deque()
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(3)

    def search(self, riot_id, platform, count):
        name, tag = parse_riot_id(riot_id)
        platform_region(platform)
        if type(count) is not int or count not in (10, 20):
            raise RiotError('조회 범위를 확인해 주세요.', 400)
        identifier = (platform, name.casefold(), tag.casefold(), count)
        now = time.monotonic()
        with self.lock:
            for cache_key, (valid_until, _) in tuple(self.cache.items()):
                if now >= valid_until:
                    del self.cache[cache_key]
            if identifier in self.cache:
                self.cache.move_to_end(identifier)
                return self.cache[identifier][1]
            while self.recent and self.recent[0] <= now - 60:
                self.recent.popleft()
            if len(self.recent) >= UNCACHED_LIMIT_PER_MINUTE or not self.slots.acquire(blocking=False):
                raise RiotError('검색 요청이 많습니다. 잠시 뒤 다시 시도해 주세요.', 429)
            self.recent.append(now)
        try:
            result = self.stats.history(f'{name}#{tag}', platform, self.key, count, public_only=True)
            for game in result['matches']:
                game.pop('own', None)
            with self.lock:
                self.cache[identifier] = (time.monotonic() + HISTORY_TTL, result)
                if len(self.cache) > 128:
                    self.cache.popitem(last=False)
            return result
        finally:
            self.slots.release()


def create_app(stats, key='', history_enabled=False, platforms=(), verification=''):
    app = Flask(__name__, static_folder=None)
    app.config['MAX_CONTENT_LENGTH'] = 2048
    history = PublicHistory(stats, key) if key and history_enabled else None

    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = ("default-src 'none'; style-src 'self'; img-src 'self'; "
                                                       "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        return response

    @app.get('/')
    def index():
        return send_from_directory(SITE, 'index.html')

    @app.get('/<any(policy.html, site.css, preview.png):page>')
    def page(page):
        return send_from_directory(SITE, page)

    @app.get('/riot.txt')
    def ownership():
        return Response(verification, status=200 if verification else 404, mimetype='text/plain')

    @app.get('/healthz')
    def health():
        return jsonify(ok=True)

    @app.get('/api/v1/status')
    def status():
        return jsonify(history=history is not None, tierPlatforms=platforms)

    @app.get('/api/v1/tiers')
    def tiers():
        platform = request.args.get('platform', 'KR')
        if platform not in REGIONS:
            return jsonify(error='지원하는 서버를 선택해 주세요.'), 400
        data = stats.tiers(platform)
        return jsonify({**data, 'source': 'shared', 'sampling': platform in platforms})

    @app.post('/api/v1/history')
    def search():
        if not history:
            return jsonify(error='공용 전적 검색을 준비 중입니다.'), 503
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) - {'riotId', 'platform', 'count'}:
            return jsonify(error='Riot ID와 서버를 확인해 주세요.'), 400
        try:
            result = history.search(body.get('riotId'), body.get('platform'), body.get('count', 20))
        except RiotError as error:
            if error.status == 429:
                return jsonify(error=str(error)), 429, {'Retry-After': '60'}
            if error.status in (400, 404, None):
                return jsonify(error=str(error)), error.status or 400
            return jsonify(error='지금 Riot 전적을 조회할 수 없습니다. 잠시 뒤 다시 시도해 주세요.'), 503
        response = jsonify(result)
        response.headers['Cache-Control'] = 'no-store'
        return response

    return app


def main():
    data = Path(os.environ.get('TFT_SERVICE_DATA_DIR', './service-data')).resolve()
    stats = TftStats(data)
    raw_key = os.environ.get('TFT_RIOT_PRODUCTION_KEY', '').strip()
    key = get_key(raw_key) if raw_key else ''
    history_enabled = os.environ.get('TFT_PUBLIC_HISTORY_APPROVED') == '1'
    platforms = tuple(dict.fromkeys(os.environ.get('TFT_TIER_PLATFORMS', 'KR,NA1,EUW1').split(',')))
    for platform in platforms:
        platform_region(platform)
    stop = threading.Event()
    if key and os.environ.get('TFT_SHARED_TIERS_APPROVED') == '1':
        interval = max(900, int(os.environ.get('TFT_TIER_REFRESH_SECONDS', '1800')))
        collector = TierCollector(stats)
        threading.Thread(target=refresh_periodically, args=(collector, platforms, key, stop, interval), daemon=True).start()
    else:
        platforms = ()
    app = create_app(stats, key, history_enabled, platforms, os.environ.get('RIOT_SITE_VERIFICATION', ''))
    try:
        serve(app, host='0.0.0.0', port=int(os.environ.get('PORT', '8080')), threads=8,
              channel_timeout=30, max_request_body_size=2048)
    finally:
        stop.set()


if __name__ == '__main__':
    main()
