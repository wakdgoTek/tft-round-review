import json
import logging
import random
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import zip_longest

from recordings import write_json
from tft_stats import PUUID, RiotError, aggregate_samples, normalize_ranked_match, platform_region


RANKS = ('challenger', 'grandmaster', 'master')
RANK_LABELS = '챌린저·그랜드마스터·마스터'
PLAYERS_PER_RANK = 8
GAMES_PER_PLAYER = 8
NEW_GAMES_PER_REFRESH = 100
GAMES_PER_PATCH = 1200
SAMPLE_DAYS = 21
DISPLAY_LIMIT = 60


class TierCollector:
    def __init__(self, stats):
        self.stats = stats
        stats.root.mkdir(parents=True, exist_ok=True)
        self.database = stats.root / 'tier-samples.sqlite3'
        with closing(sqlite3.connect(self.database)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS samples (
                    id TEXT PRIMARY KEY, platform TEXT NOT NULL, played REAL NOT NULL,
                    patch TEXT NOT NULL, boards TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS sample_patch ON samples(platform, patch, played DESC);
            """)

    def candidates(self, platform, key, now):
        region = platform_region(platform)
        players = []
        rng = random.Random(f'{platform}:{int(now // 1800)}')
        for rank in RANKS:
            ladder = self.stats.client.get(platform.lower(), f'/tft/league/v1/{rank}', key, {'queue': 'RANKED_TFT'})
            entries = [entry['puuid'] for entry in ladder.get('entries', [])
                       if isinstance(entry.get('puuid'), str) and PUUID.fullmatch(entry['puuid'])]
            players.extend(rng.sample(entries, min(PLAYERS_PER_RANK, len(entries))))
        with ThreadPoolExecutor(max_workers=4) as pool:
            pages = list(pool.map(lambda player: self.stats.client.match_ids(region, player, key, GAMES_PER_PLAYER), players))
        return list(dict.fromkeys(match_id for row in zip_longest(*pages) for match_id in row
                                  if match_id and match_id.startswith(platform + '_')))

    def sample(self, platform, key, now=None):
        now = time.time() if now is None else now
        region = platform_region(platform)
        candidates = self.candidates(platform, key, now)
        current, roster, items = self.stats._data()
        with closing(sqlite3.connect(self.database)) as db, db:
            known = set()
            if candidates:
                placeholders = ','.join('?' for _ in candidates)
                known = {row[0] for row in db.execute(f'SELECT id FROM samples WHERE id IN ({placeholders})', candidates)}
            pending = [match_id for match_id in candidates if match_id not in known][:NEW_GAMES_PER_REFRESH]

            def fetch(match_id):
                try:
                    return self.stats._match(region, match_id, key)
                except RiotError as error:
                    if error.status == 404:
                        return None
                    raise

            stored = []
            with ThreadPoolExecutor(max_workers=4) as pool:
                for match_id, match in zip(pending, pool.map(fetch, pending)):
                    if not match:
                        continue
                    timestamp = match.get('info', {}).get('game_datetime')
                    played = timestamp / 1000 if type(timestamp) in (int, float) and timestamp > 0 else now
                    patch, boards = normalize_ranked_match(match, current, roster, items) or ('', [])
                    stored.append((match_id, platform, played, patch, json.dumps(boards, ensure_ascii=False, separators=(',', ':'))))
            db.executemany('INSERT OR IGNORE INTO samples VALUES (?, ?, ?, ?, ?)', stored)
            db.execute('DELETE FROM samples WHERE played < ?', (now - SAMPLE_DAYS * 86400,))
            db.execute("""
                DELETE FROM samples WHERE id IN (
                    SELECT id FROM (
                        SELECT id, ROW_NUMBER() OVER (PARTITION BY patch ORDER BY played DESC, id) AS sample_index
                        FROM samples WHERE platform = ?
                    ) WHERE sample_index > ?
                )
            """, (platform, GAMES_PER_PATCH))
            retained = db.execute("SELECT patch, boards FROM samples WHERE platform = ? AND patch <> ''", (platform,))
            patches = aggregate_samples(((patch, json.loads(boards)) for patch, boards in retained), roster, DISPLAY_LIMIT)

        previous = self.stats.tiers(platform)
        for patch, data in patches.items():
            previous['patches'][patch] = {**data, 'ranks': RANK_LABELS}
        recent = sorted(previous['patches'], key=lambda patch: tuple(map(int, patch.split('.'))), reverse=True)[:6]
        result = {'platform': platform, 'updated': now, 'source': 'shared',
                  'patches': {patch: previous['patches'][patch] for patch in recent}}
        write_json(self.stats.root / f'tiers-{platform}.json', result)
        return result


def refresh_periodically(collector, platforms, key, stop, seconds=1800):
    import catalog

    while not stop.is_set():
        try:
            catalog.refresh()
        except (OSError, ValueError, KeyError, LookupError, TypeError, StopIteration):
            logging.warning('The bundled TFT catalog will be used until the data source is available.')
        for platform in platforms:
            if stop.is_set():
                return
            try:
                collector.sample(platform, key)
            except RiotError as error:
                logging.warning('Tier refresh failed for %s (%s). The previous snapshot remains available.',
                                platform, error.status or 'upstream')
                if error.status in (401, 403):
                    break
            except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
                logging.exception('Could not write tier snapshot for %s.', platform)
        stop.wait(seconds)
