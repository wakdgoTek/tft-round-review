import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import app
import armory
import catalog
from recordings import analysis_error


class SeasonTransitionTests(unittest.TestCase):
    def test_switch_requires_matching_armory_and_preserves_previous_catalog(self):
        old = json.loads(catalog.BUNDLED.read_bytes())
        next_set = old['set'] + 1
        patch_label = f'{next_set}.1'
        notes = dict(old['notes'], patch=patch_label)
        units = [dict(unit, cost=unit['cost'] + 1) for unit in old['units']]
        updated = dict(old, set=next_set, dataVersion='17.1.1', patchAtSync=patch_label,
                       notes=notes, units=units, dataRevision=catalog.signature(units))
        listing = {'blades': [{'items': [{'action': {'payload': {'url':
            f'/ko-kr/news/game-updates/teamfight-tactics-patch-{next_set}-1/'}}}]}]}
        portraits = {unit['id']: 'example.png' for unit in updated['units']}
        responses = [{'version': '', 'items': [], 'portraits': {}},
                     dict(json.loads(armory.BUNDLED.read_bytes()), version='17.1.1', set=next_set, portraits=portraits)]

        with tempfile.TemporaryDirectory() as folder:
            with (
                patch.object(catalog, 'LOCAL', Path(folder) / 'catalog.local.json'),
                patch.object(catalog, 'get_url', return_value=(b'{"v":"17.1.1"}', '')),
                patch.object(catalog, 'parse_page', return_value=listing),
                patch.object(catalog, 'notes_from', return_value=notes),
                patch.object(catalog, 'normalize', return_value=updated),
                patch.object(armory, 'load', side_effect=responses),
            ):
                catalog.save(old)
                self.assertEqual(catalog.refresh(True)['set'], old['set'])
                self.assertEqual(catalog.refresh(True)['set'], next_set)
                self.assertEqual(catalog.load()['set'], next_set)
                archived = app.catalog_for({'details': {'patch': old['patchAtSync']}})
                self.assertEqual(archived['dataRevision'], old['dataRevision'])

    def test_analysis_limit_messages(self):
        for code, expected in [('rate_limit_exceeded', '분당'), ('insufficient_quota', '소진')]:
            body = io.BytesIO(json.dumps({'error': {'code': code}}).encode())
            error = HTTPError('https://example.invalid', 429, '', {}, body)
            self.assertIn(expected, analysis_error(error))
