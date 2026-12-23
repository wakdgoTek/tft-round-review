import gzip
import io
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

import catalog
from recordings import write_json
from tft_stats import REGIONS, RiotError, TftStats, get_key
from tier_collection import TierCollector


STATE_KEY = 'collector:sqlite-gzip'
KV_VALUE_LIMIT = 25 * 1024 * 1024
DB_LIMIT = 275 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args):
        raise OSError('Cloudflare KV returned an unexpected redirect.')


class CloudflareKV:
    def __init__(self, account, namespace, token):
        self.url = (f'https://api.cloudflare.com/client/v4/accounts/{quote(account, safe="")}'
                    f'/storage/kv/namespaces/{quote(namespace, safe="")}/values/')
        self.token = token
        self.opener = build_opener(NoRedirect())

    def request(self, key, content=None):
        headers = {'Authorization': f'Bearer {self.token}'}
        if content is not None:
            if len(content) > KV_VALUE_LIMIT:
                raise ValueError(f'KV value for {key} exceeds the free service limit.')
            headers['Content-Type'] = 'application/octet-stream'
        request = Request(self.url + quote(key, safe=''), data=content, headers=headers,
                          method='GET' if content is None else 'PUT')
        try:
            with self.opener.open(request, timeout=60) as response:
                value = response.read(KV_VALUE_LIMIT + 1)
        except HTTPError as error:
            if error.code == 404 and content is None:
                return None
            raise OSError(f'Cloudflare KV returned HTTP {error.code} for {key}.') from None
        if len(value) > KV_VALUE_LIMIT:
            raise ValueError(f'KV response for {key} exceeds the free service limit.')
        return value


def refresh(kv, stats, platforms, key):
    stats.root.mkdir(parents=True, exist_ok=True)
    checkpoint = kv.request(STATE_KEY)
    if checkpoint is not None:
        with gzip.GzipFile(fileobj=io.BytesIO(checkpoint)) as source, (stats.root / 'tier-samples.sqlite3').open('wb') as out:
            total = 0
            while chunk := source.read(1024 * 1024):
                total += len(chunk)
                if total > DB_LIMIT:
                    raise ValueError('Collector checkpoint is too large.')
                out.write(chunk)
    collector = TierCollector(stats)
    try:
        catalog.refresh()
    except (OSError, ValueError, KeyError, LookupError, TypeError, StopIteration):
        print('Catalog refresh unavailable. Using the bundled catalog.')

    snapshots = {}
    for platform in platforms:
        storage_key = f'tiers:{platform}'
        previous = kv.request(storage_key)
        if previous is not None:
            write_json(stats.root / f'tiers-{platform}.json', json.loads(previous))
        try:
            snapshots[storage_key] = {'sampling': True, **collector.sample(platform, key)}
        except RiotError as error:
            print(f'Riot collection failed for {platform} (status {error.status or "upstream"}).')
            if error.status in (401, 403):
                break

    if not snapshots:
        raise RuntimeError('No platforms refreshed. Published snapshots are unchanged.')
    if collector.database.stat().st_size > DB_LIMIT:
        raise ValueError('Collector database is too large.')
    kv.request(STATE_KEY, gzip.compress(collector.database.read_bytes(), compresslevel=1))
    for storage_key, snapshot in snapshots.items():
        kv.request(storage_key, json.dumps(snapshot, ensure_ascii=False, separators=(',', ':')).encode())
        print(f'Published {storage_key} for {len(snapshot["patches"])} patches.')


def main():
    if os.environ.get('TFT_SHARED_TIERS_APPROVED') != '1':
        raise SystemExit('Shared TFT tier collection is inactive.')
    key = get_key(os.environ['TFT_RIOT_PRODUCTION_KEY'])
    platforms = tuple(dict.fromkeys(part.strip() for part in os.environ.get('TFT_TIER_PLATFORMS', 'KR,NA1,EUW1').split(',')))
    if not all(platform in REGIONS for platform in platforms):
        raise SystemExit('TFT_TIER_PLATFORMS contains an unsupported platform.')
    kv = CloudflareKV(os.environ['CLOUDFLARE_ACCOUNT_ID'], os.environ['TFT_META_NAMESPACE_ID'],
                      os.environ['CLOUDFLARE_KV_TOKEN'])
    refresh(kv, TftStats(Path(os.environ['TFT_SERVICE_DATA_DIR'])), platforms, key)


if __name__ == '__main__':
    main()
