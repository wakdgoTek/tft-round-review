import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import catalog
import experiments as store


def note():
    example = json.loads((store.ROOT / 'experiment-demo.json').read_bytes())
    teams = example.pop('teams')
    variant = copy.deepcopy(teams[0])
    variant[4]['column'] = 7
    score = dict(wins=0, outcomes=[1]*20, castTrials=0, firstCast=None, survived=0,
                 lifetime=10, dealt=100, casts=0, healed=0)
    return dict(version=dict(example, rulesRevision=store.rules_revision()),
                teams=teams, variant=dict(own=variant, index=4, kind='carry'),
                before=score, after=score.copy(), note='왼쪽 비교', carry=4,
                settings=dict(spells=True, traits=True, choices=[{}, {}]), restrictions=[],
                seedSet=[12345+i*7919 for i in range(20)],
                source=dict(type='example', round='예시', ref='', verdict='가상', coverage=['예시']*2))


class Experiments(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(catalog, 'DATA_DIR', Path(temp.name)))

    def test_bundled_demo_matches_verified_data(self):
        ctx = store.context(True)
        data = note()
        self.assertEqual(ctx['armory']['combatRevision'], data['version']['itemRevision'])
        self.assertEqual(ctx['catalog']['dataRevision'], data['version']['catalogRevision'])
        self.assertEqual(ctx['catalog']['notes']['revision'], data['version']['notesRevision'])

    def test_duplicate_slots_survive_storage(self):
        for item, count in [('DA_InfinityEdge', 3), ('DA_ThiefsGloves', 2),
                            ('DA_Component_BFSword', 2), ('DA_InfinityEdge', 4)]:
            data = note()
            for team in [data['teams'][0], data['variant']['own']]:
                team[0]['itemIds'] = [item]*count
            create = dict(action='create', data=data)
            if count == 3:
                record = store.request(create)
                self.assertEqual(store.request(dict(action='read', id=record['experimentId'])), record)
            else:
                with self.assertRaises(ValueError):
                    store.request(create)

    def test_disk_roundtrip_backup_edit_delete(self):
        created = store.request(dict(action='create', data=note()))
        key = created['experimentId']
        read = dict(action='read', id=key)
        self.assertEqual(store.request(read), created)
        store.backup()
        backup = store.directory() / 'backup' / (key + '.json')
        self.assertEqual(store.read(backup), created)
        with patch.object(store.os, 'replace', side_effect=OSError):
            with self.assertRaises(ValueError):
                store.request(dict(action='edit', id=key, note='failed'))
        self.assertEqual(store.request(read), created)
        store.request(dict(action='edit', id=key, note='오른쪽 비교'))
        self.assertEqual(store.request(read)['data']['note'], '오른쪽 비교')
        with patch.object(store, 'rules_revision', return_value='next'):
            self.assertEqual(store.request(read)['data']['version'], created['data']['version'])
        store.request(dict(action='delete', id=key))
        self.assertFalse(backup.exists())
        self.assertEqual(store.request(dict(action='list'))['notes'], [])

    def test_damaged_and_future_records_survive(self):
        record = store.request(dict(action='create', data=note()))
        path = store.directory() / ('a'*32 + '.json')
        other = path.with_name('b'*32 + '.json')
        path.write_text('{')
        other.write_text(json.dumps(dict(record, schemaVersion=2, experimentId=other.stem)))
        rows = store.request(dict(action='list'))
        self.assertEqual(rows['skipped'], 2)
        self.assertEqual(len(rows['notes']), 1)
        self.assertTrue(path.exists() and other.exists())
        for key in [path.stem, other.stem, '../catalog', 'a'*31]:
            with self.assertRaises(ValueError):
                store.request(dict(action='read', id=key))

    def test_no_unknown_data_or_nonpaired_edits(self):
        for extra in [dict(apiKey='not-a-key'), dict(note='x'*241), dict(seedSet=[0]*20),
                      dict(carry=-1), dict(teams=[])]:
            with self.assertRaises(ValueError):
                store.request(dict(action='create', data=dict(note(), **extra)))
        data = note()
        data['variant']['own'][0]['stars'] = 3
        with self.assertRaises(ValueError):
            store.request(dict(action='create', data=data))
