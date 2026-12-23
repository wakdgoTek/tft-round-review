import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import armory
import catalog


class PatchIntegrityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for key in ('LOCAL', 'LEGACY'):
            mock = patch.object(catalog, key, Path(folder.name) / (key + '.json'))
            mock.start()
            self.addCleanup(mock.stop)
        self.data = catalog.read_snapshot(catalog.BUNDLED)
        self.gear = json.loads(armory.BUNDLED.read_bytes())

    def test_invalid_stats_cannot_keep_old_signature_or_pollute_fallback(self):
        damaged = self.data
        original = damaged['units'][0]['stats']['hp']
        damaged['units'][0]['stats']['hp'] += 10
        catalog.save(damaged)
        raw = catalog.LOCAL.read_bytes()
        with self.assertRaises(ValueError):
            catalog.read_snapshot(catalog.LOCAL)
        loaded = catalog.load()
        self.assertEqual(loaded['units'][0]['stats']['hp'], original)
        self.assertIn('정상 사본', loaded['updateStatus'])
        loaded['units'].clear()
        self.assertTrue(catalog.load()['units'])
        self.assertEqual(catalog.LOCAL.read_bytes(), raw)
        damaged['units'][0]['stats']['hp'] = -1
        damaged['dataRevision'] = catalog.signature(damaged['units'])
        with self.assertRaises(ValueError):
            catalog.validate(damaged)

    def test_combat_revision_covers_normal_and_radiant_passives(self):
        for kind in ('normal', 'radiant'):
            gear = self.gear
            item = next(i for i in gear['items'] if i['kind'] == kind)
            before = armory.combat_revision(gear)
            item['passive'] = '  ' + item['passive'] + '  '
            self.assertEqual(armory.combat_revision(gear), before)
            item['passive'] += ' 99%'
            self.assertNotEqual(armory.combat_revision(gear), before)

    def test_armory_revision_ignores_presentation_but_covers_inputs(self):
        gear = self.gear
        script = catalog.BUNDLED.with_name('battle-set19.js').read_text(encoding='utf8')
        expected = re.search(r"const combatRevision = '([a-f0-9]+)'", script)[1]
        self.assertTrue(armory.matches(gear, self.data))
        gear['items'].reverse()
        gear['items'][0]['name'] = '번역 수정'
        self.assertEqual(armory.combat_revision(gear), expected)
        gear['items'][0]['stats']['hp'] = 54321
        self.assertNotEqual(armory.combat_revision(gear), expected)
        gear['items'].append(gear['items'][0])
        self.assertFalse(armory.matches(gear, self.data))
        gear['items'].pop()
        key = next(iter(gear['profiles']))
        del gear['profiles'][key]
        self.assertFalse(armory.matches(gear, self.data))
        del gear['portraits'][key]
        self.assertFalse(armory.matches(gear, self.data))

    def refresh(self, updated, gear):
        path = '/ko-kr/news/game-updates/teamfight-tactics-patch-19-3/'
        index = {'blades': [{'items': [{'action': {'payload': {'url': path}}}]}]}
        realm = json.dumps({'v': updated['dataVersion']}).encode()
        with (
            patch.object(catalog, 'get_url', return_value=(realm, '')),
            patch.object(catalog, 'parse_page', return_value=index),
            patch.object(catalog, 'notes_from', return_value=updated['notes']),
            patch.object(catalog, 'normalize', return_value=updated),
            patch.object(armory, 'load', return_value=gear),
        ):
            return catalog.refresh(True)

    def test_same_set_waits_for_complete_roster_then_preserves_old_patch(self):
        old = self.data
        catalog.save(old)
        archive = catalog.patch_path('19.2')
        updated = catalog.load()
        updated.update(patchAtSync='19.3', dataVersion='16.25.1')
        updated['notes'].update(patch='19.3', revision='other', revisions=[])
        updated['units'][0]['stats']['hp'] += 50
        updated['dataRevision'] = catalog.signature(updated['units'])
        self.assertEqual(self.refresh(updated, self.gear)['patchAtSync'], '19.2')
        self.assertFalse(archive.exists())
        self.assertEqual(self.refresh(updated, dict(self.gear, version='16.25.1'))['patchAtSync'], '19.3')
        self.assertTrue(archive.exists())
        for label in ('19.2', '19.2B'):
            saved = app.catalog_for({'details': {'patch': label}})
            self.assertEqual(saved['dataRevision'], old['dataRevision'])
        self.assertEqual(self.refresh(old, self.gear)['patchAtSync'], '19.3')
        self.assertIsNone(app.catalog_for({'details': {'patch': '19.3b'}}))
        catalog.save(updated, archive)
        self.assertIsNone(app.catalog_for({'details': {'patch': '19.2'}}))

    def test_legacy_failed_check_only_recovers_exact_bundle(self):
        old = self.data
        old['checked'] = '2026-12-23T00:00:00+00:00'
        old['notes'].update(patch='19.3', revision='other', revisions=[])
        expected = catalog.read_snapshot(catalog.BUNDLED)['notes']
        self.assertEqual(catalog.applied_notes(old), (expected['revision'], expected['revisions']))
        old['dataVersion'] = '16.23.1'
        self.assertEqual(catalog.applied_notes(old), (None, []))

    def test_pending_notes_do_not_become_an_applied_hotfix_on_retry(self):
        old = self.data
        old['notes'].update(revision='original', revisions=[])
        old['appliedRevisions'] = []
        old['appliedNotesRevision'] = 'original'
        catalog.save(old)
        newer = catalog.read_snapshot(catalog.BUNDLED)
        for _ in range(2):
            current = self.refresh(newer, self.gear)
            self.assertEqual(current['appliedNotesRevision'], 'original')
            self.assertIsNone(app.catalog_for({'details': {'patch': '19.2b'}}))
