import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import catalog
import deck_store


def sample():
    return {'season': 19, 'patch': '19.2', 'current': {
        'boards': [[dict(row=1, column=1, id='DA_Sett19', stars=2, items=[])], []],
        'modifiers': [{'augment1': 'DA_TheDrop'}, {}], 'spells': True, 'traits': True}}


class DeckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = patch.object(catalog, 'DATA_DIR', Path(tmp.name))
        folder.start()
        self.addCleanup(folder.stop)

    def call(self, action, season=19, **args):
        return deck_store.request(dict(action=action, season=season, **args))

    def test_atomic_autosave_season_and_conflict(self):
        data = sample()
        self.call('autosave', version=0, data=data)
        with self.assertRaises(deck_store.VersionConflict):
            self.call('autosave', version=0, data=data)
        with patch('deck_store.os.replace', side_effect=OSError), self.assertRaises(ValueError):
            self.call('autosave', version=1, data=data)
        self.assertEqual(self.call('resume')['data'], data)
        self.assertEqual(self.call('resume', season=20), {'version': 0})
        self.assertFalse(self.call('list')['entries'])

    def test_history_and_delete(self):
        key = ''
        for i in range(22):
            data = self.call('save', id=key, name='테스트', version=i, data=sample())
            key = data['id']
        items = self.call('open', id=key)['versions']
        self.assertEqual([x['version'] for x in items], list(range(3, 23)))
        self.assertEqual(len(self.call('list')['entries']), 1)
        with self.assertRaises(ValueError):
            self.call('delete', id=key, version=1)
        self.call('delete', id=key, version=22)
        self.assertFalse(self.call('list')['entries'])

    def test_invalid_record(self):
        for key in ['../draft', 'draft', 'a/b', 0]:
            with self.assertRaises(ValueError):
                self.call('open', id=key)
        data = sample()
        data['current']['boards'][0] *= 2
        with self.assertRaises(ValueError):
            self.call('save', name='bad', version=0, data=data)

    def test_numeric_coaching(self):
        row = dict(wins=2, margin=-20, damage=200, healed=100, time=8, casts=2, blocked=20)
        with patch.object(app.local_ai, 'generate', return_value={'pick': '1', 'metric': 'damage'}) as generate:
            self.assertEqual(app.deck_coach([row, row])['pick'], '1')
            with self.assertRaises(ValueError):
                app.deck_coach([dict(row, title='private'), row])
            self.assertEqual(generate.call_count, 1)
