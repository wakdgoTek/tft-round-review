import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

from tft_stats import RiotError, TftStats, aggregate_tiers, match_patch, parse_riot_id


class TftStatsTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.stats = TftStats(Path(self.folder.name))
        self.data, self.roster, self.items = self.stats._data()

    def match(self, identifier, placement, patch='16.24.123.4567', queue=1100):
        return {'metadata': {'match_id': identifier}, 'info': {'queue_id': queue, 'game_version': 'Version ' + patch,
                'game_datetime': 1797950000000, 'game_length': 1870,
                'participants': [{'puuid': 'test_puuid_01', 'placement': placement, 'level': 8,
                                  'gold_left': 3, 'units': [{'character_id': unit, 'tier': 2,
                                    'itemNames': ['DA_Deathblade'] if unit == 'DA_Varus19' else []}
                                    for unit in ('DA_Annie19', 'DA_Lulu19', 'DA_Varus19', 'DA_Sett19')],
                                  'traits': [{'name': 'DA_Encore19', 'num_units': 4, 'tier_current': 2}]}]}}

    def test_history_detail_and_cached_ai_review(self):
        client = self.stats.client = Mock()
        client.get.side_effect = [{'gameName': '테스트', 'tagLine': 'KR1', 'puuid': 'test_puuid_01'}, self.match('KR_123', 2)]
        client.match_ids.return_value = ['KR_123']
        profile = self.stats.history('테스트#KR1', 'KR', 'RGAPI-fixture-key', 20, True)
        record = profile['matches'][0]
        self.assertEqual(record['patch'], self.data['patchAtSync'])
        self.assertEqual(record['placement'], 2)
        self.assertEqual(record['units'][2]['items'], ['DA_Deathblade'])
        self.assertEqual(client.get.call_args_list[0].args[0], 'asia')
        self.assertIn('%ED%85%8C', client.get.call_args_list[0].args[1])
        analyzer = Mock(return_value={'summary': 'sample', 'evidence': [], 'practice': [], 'unknowns': []})
        result = self.stats.match_review(record['reviewRef'], 'fixture-openai-key', analyzer)
        self.assertEqual(result['analysis']['summary'], 'sample')
        context = analyzer.call_args.args[1]
        self.assertNotIn('row', context['final']['units'][0])
        self.assertNotIn('puuid', str(context))
        self.assertEqual(self.stats.match_review(record['reviewRef'], '', analyzer), result)
        self.assertEqual(analyzer.call_count, 1)

    def test_tiers_exclude_nonranked_and_keep_items(self):
        games = [self.match(f'KR_{n}', n) for n in (1, 2, 4, 6)]
        games += [self.match('KR_9', 1, queue=1090)]
        patch = self.data['patchAtSync']
        results = aggregate_tiers(games, self.data, self.roster, self.items)[patch]
        deck = results['decks'][0]
        self.assertEqual((results['matches'], deck['count'], deck['top4'], deck['first']), (4, 4, 75, 25))
        self.assertEqual(deck['units'][2]['items'], ['DA_Deathblade'])
        self.assertEqual(match_patch({'game_version': 'Version 19.1.0'}, self.data), '19.1')

    def test_pin_uses_cached_static_deck(self):
        demo = self.stats.example_decks()
        result = self.stats.pin_deck('KR', demo['patch'], 1, True)
        self.assertEqual(self.stats.overlay_guides()[0]['title'], result['title'])
        with self.assertRaises(RiotError):
            self.stats.pin_deck('KR', demo['patch'], 500, True)
        with self.assertRaises(RiotError):
            parse_riot_id('tag-missing')

    def test_only_self_history_links_unique_local_recording(self):
        timestamp = 1797950000000
        iso = lambda seconds: datetime.fromtimestamp(timestamp / 1000 + seconds, timezone.utc).isoformat()
        record = {'id': 'own-game', 'patch': '19.2', 'started': iso(0), 'ended': iso(1800),
                  'groups': [{'stage': '4-2', 'review': {'verdict': '패배', 'summary': 'example'}}]}
        self.stats.recorder = Mock()
        self.stats.recorder.matches.return_value = [{'id': 'own-game'}]
        self.stats.recorder.match.return_value = record
        game = {'timestamp': timestamp, 'seconds': 1800, 'patch': '19.2', 'own': False}
        self.assertEqual(self.stats._linked_rounds(game), (None, []))
        game['own'] = True
        linked, rounds = self.stats._linked_rounds(game)
        self.assertEqual((linked, len(rounds)), ('own-game', 1))
        self.stats.recorder.matches.return_value.append({'id': 'ambiguous'})
        self.assertEqual(self.stats._linked_rounds(game), (None, []))
