import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock
from wsgiref.simple_server import WSGIRequestHandler, make_server

from public_data import PublicTftStats
from public_service import create_app
from tft_stats import RiotError, TftStats
from tier_collection import TierCollector


class LocalHandler(WSGIRequestHandler):
    def log_message(self, *_args):
        pass


class PublicServiceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.stats = TftStats(self.root / 'server')
        self.stats.client = Mock()
        self.now = time.time()
        self.key = 'RGAPI-fixture-on-server'
        self.account = 'fixture_player_puuid'
        self.units = ['DA_Annie19', 'DA_Varus19', 'DA_Lulu19', 'DA_Sett19']

    def match(self, identifier, queue=1100, version='Version 16.24.0'):
        return {
            'metadata': {'match_id': identifier, 'participants': [self.account]},
            'info': {
                'game_datetime': int(self.now * 1000), 'game_version': version,
                'game_length': 1700, 'queue_id': queue,
                'participants': [
                    {'puuid': self.account, 'placement': 2, 'level': 8,
                     'units': [{'character_id': unit, 'tier': 2} for unit in self.units],
                     'traits': [{'name': 'DA_Encore19', 'num_units': 4, 'tier_current': 2}]},
                ],
            },
        }

    def test_shared_history_requires_server_approval_and_reuses_search(self):
        self.stats.client.match_ids.return_value = ['KR_1', 'KR_2', 'KR_3']
        fixtures = {'KR_1': self.match('KR_1'), 'KR_2': self.match('KR_2', 0), 'KR_3': self.match('KR_3', 1090)}

        def get(_host, path, key, _params=None):
            self.assertEqual(key, self.key)
            if path.startswith('/riot/account/'):
                return {'gameName': 'Sample', 'tagLine': 'KR1', 'puuid': self.account}
            return fixtures[path.rsplit('/', 1)[1]]

        self.stats.client.get.side_effect = get
        query = {'riotId': 'Sample#KR1', 'platform': 'KR'}
        with create_app(self.stats, self.key).test_client() as client:
            self.assertEqual(client.post('/api/v1/history', json=query).status_code, 503)
        with create_app(self.stats, self.key, True).test_client() as client:
            self.assertEqual(client.post('/api/v1/history', json={**query, 'riotKey': 'wrong'}).status_code, 400)
            response = client.post('/api/v1/history', json=query)
            self.assertEqual(response.status_code, 200)
            games = response.get_json()['matches']
            self.assertEqual([game['id'] for game in games], ['KR_1', 'KR_3'])
            self.assertTrue(all('own' not in game for game in games))
            self.assertNotIn(self.account, response.get_data(as_text=True))
            self.assertEqual(client.post('/api/v1/history', json=query).status_code, 200)
        self.assertEqual(self.stats.client.get.call_count, 4)

    def test_collector_accumulates_distinct_matches_and_keeps_patches(self):
        samples = [f'KR_{i}' for i in range(1, 83)] + ['EUW1_99']
        self.stats.client.get.side_effect = lambda _host, path, _key, _params=None: (
            {'entries': [{'puuid': self.account}]} if '/league/' in path
            else self.match(path.rsplit('/', 1)[1], version='Version 18.16.0' if path.endswith('/KR_83') else 'Version 16.24.0')
        )
        self.stats.client.match_ids.side_effect = lambda *_args: samples.copy()
        collector = TierCollector(self.stats)
        first = collector.sample('KR', self.key, self.now)
        patch = next(iter(first['patches']))
        self.assertEqual(first['patches'][patch]['matches'], 82)
        self.assertEqual(first['patches'][patch]['decks'][0]['count'], 82)
        self.assertNotIn(self.account, json.dumps(first))
        self.assertEqual(self.stats.client.get.call_count, 85)
        samples.append('KR_83')
        second = collector.sample('KR', self.key, self.now + 1800)
        self.assertEqual(second['patches'][patch]['matches'], 82)
        self.assertEqual(second['patches']['18.16']['matches'], 1)
        self.assertEqual(self.stats.client.get.call_count, 89)

    def test_desktop_reads_without_a_key_and_reuses_saved_snapshot_offline(self):
        stats = Mock(wraps=self.stats)
        snapshot = {'platform': 'KR', 'source': 'shared', 'updated': self.now,
                    'patches': {'19.2': {'matches': 83, 'boards': 300, 'decks': []}}}
        stats.tiers.return_value = snapshot
        stats.history.return_value = {'name': 'Sample', 'tag': 'KR1', 'platform': 'KR',
                                      'matches': [{'id': 'KR_7', 'reviewRef': 'a' * 64}]}
        app = create_app(stats, self.key, True, ('KR',))
        server = make_server('127.0.0.1', 0, app, handler_class=LocalHandler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        client = PublicTftStats(self.root / 'desktop', f'http://127.0.0.1:{server.server_port}')
        try:
            game = client.history('Sample#KR1', 'KR', 'local-key-not-sent', 20)['matches'][0]
            self.assertEqual(game['id'], 'KR_7')
            self.assertIs(client.views[game['reviewRef']], game)
            stats.history.assert_called_once_with('Sample#KR1', 'KR', self.key, 20, public_only=True)
            self.assertEqual(client.overview_tiers('KR')['patches'], snapshot['patches'])
        finally:
            server.shutdown()
            server.server_close()
        client.checked.clear()
        self.assertTrue(client.overview_tiers('KR')['stale'])
        self.assertEqual(client.overview_tiers('KR')['patches']['19.2']['matches'], 83)
        with self.assertRaises(RiotError):
            client.sample_tiers('KR', '')
