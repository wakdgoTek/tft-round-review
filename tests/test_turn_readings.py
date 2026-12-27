import http.client
import json
import tempfile
import threading
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

import app
import hud_values
import recordings


def fight(index, verdict):
    slots = ['both-bars', 'opening-alt', 'combat-sample']
    views = [dict(number=i, view='내 실제 교전') for i in (1, 2, 3)]
    report = dict(state=dict(gold='미확인'), verdict=verdict, perspectives=views,
                  factors=[dict(captureNumber=1)])
    return dict(index=index, stage=f'3-{index}', frames=slots, reviewFrames=slots,
                frameTimes=dict(zip(slots, (3, 6, 10))), review=report)


class TurnReadings(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.rec = recordings.Recorder(Path(directory.name)/'appdata', lambda: '19.2', None)
        self.key = 'a'*32
        self.folder = self.rec.root / self.key
        self.folder.mkdir(parents=True, exist_ok=True)
        self.groups = [fight(1, '승리'), fight(2, '패배')]
        self.match = dict(id=self.key, started='start', ended='end', patch='19.2', groups=self.groups)
        self.save()
        for g in self.groups:
            for i,slot in enumerate(g['frames']):
                Image.new('RGB', (320, 180), (30+40*i,)*3).save(self.folder/f"{g['index']}-{slot}.jpg")
        self.window = self.enterContext(patch('game_window.find_tft_window', return_value=None))
        self.enterContext(patch('game_window.window_session',return_value='12:900'))

    def save(self):
        self.manifest = self.folder/'match.json'
        self.manifest.write_text(json.dumps(self.match), encoding='utf-8')

    def check(self):
        return self.rec.turn_readings(self.key, 1, lambda: False)

    def test_distinct_sources_and_field_conflicts_never_update_saved_data(self):
        self.groups[0]['review']['state'].update(level='6',health=0)
        self.save()
        before = {p.name:p.read_bytes() for p in self.folder.iterdir()}
        votes = [dict(gold=0,level=8,health=88)]*3 + [dict(gold=12,level=8,health=70),
                 dict(gold=12,level=8,health=64), dict(gold=11,level=8)]
        with patch.object(hud_values,'read',side_effect=votes):
            self.assertEqual([g['values'] for g in self.check()], [dict(gold=0),dict(level=8)])
        self.assertEqual({p.name:p.read_bytes() for p in self.folder.iterdir()}, before)

    def test_reject_stale_alias_scout_gap_and_wrong_pairs_before_decoding(self):
        original = deepcopy(self.groups)
        with patch.object(recordings, 'load_capture') as load:
            for diff in [dict(index=4),dict(stage='3-3'),dict(stage='4-2'),dict(captureGaps=[{}]),
                         dict(viewBreaks=[2]),dict(streakEstimate={'verdict':'승리'}),
                         dict(compactShopFrames=['both-bars']),dict(review=None)]:
                self.match['groups'] = [original[0],dict(original[1],**diff)]
                self.save()
                self.assertIsNone(self.check())
            self.match['groups'] = original + [dict(original[1],index=7)]
            self.save()
            self.assertIsNone(self.check())
            self.match['groups'] = self.groups
            self.groups[0]['review']['perspectives'][1]['view']='정찰'
            self.save()
            self.assertIsNone(self.check())
            load.assert_not_called()

    def test_no_duplicate_or_ambiguous_votes(self):
        self.groups[0]['frameTimes'] = dict(zip(self.groups[0]['frames'], (1, 1.2, 1.7)))
        for i,slot in enumerate(self.groups[1]['frames']):
            Image.new('RGB',(320,180),(90+i,)*3).save(self.folder/f'2-{slot}.jpg',quality=70+i)
        self.save()
        with patch.object(hud_values,'read',return_value=dict(level=7)):
            self.assertEqual([g['values'] for g in self.check()], [{},{}])
        with patch.object(recordings,'compact_shop_button',return_value=True), patch.object(hud_values,'read') as read:
            self.assertEqual([g['values'] for g in self.check()], [{},{}])
            read.assert_not_called()

    def test_two_equal_balances_do_not_override_a_hidden_or_changed_third_reading(self):
        votes=[dict(level=7,gold=25),dict(level=7),dict(level=7,gold=25),
               dict(level=7,gold=35),dict(level=7,gold=35),dict(level=7,gold=33)]
        with patch.object(hud_values,'read',side_effect=votes):
            self.assertEqual([g['values'] for g in self.check()],[dict(level=7),dict(level=7)])

    def test_skip_unavailable_recording_disconnect_game_and_duplicate_work(self):
        with patch.object(recordings, 'load_capture') as load:
            for k,v in [('ended',None),('archived',True),('autoPending',True),('recoveredEnd',True)]:
                with patch.dict(self.match, {k:v}):
                    self.save()
                    self.assertIsNone(self.check())
            self.save()
            self.assertIsNone(self.rec.turn_readings(self.key,1,lambda:True))
            with self.rec._comparison_lock:
                self.assertIsNone(self.check())
            with patch.object(self.rec,'vault',SimpleNamespace(token=None)):
                self.assertIsNone(self.check())
            with patch.object(self.rec,'current_match_id','live'):
                self.assertIsNone(self.check())
            self.window.return_value=123
            self.assertIsNone(self.check())
            self.window.side_effect=OSError()
            self.assertIsNone(self.check())
            load.assert_not_called()

    def test_open_client_is_safe_only_in_confirmed_idle_lobby(self):
        from tests.test_game_lifecycle import transition
        self.window.return_value=123
        log=self.rec.root.parent.parent/'TFT'/'Saved'/'Logs'/'TFT.log'
        log.parent.mkdir(parents=True)
        for phase in ('Matchmaking','InGame','Unknown'):
            log.write_bytes(transition('Client',1,phase))
            self.assertIsNone(self.check())
        log.write_bytes(transition('Client',2,'EndOfGameSummary'))
        self.assertIsNotNone(self.check())
        def during(_):
            with log.open('ab') as f:
                f.write(transition('Client',3,'InGame'))
            return dict(gold=11)
        with patch.object(hud_values,'read',side_effect=during):
            self.assertIsNone(self.check())

    def test_stop_between_two_frames_when_recording_starts(self):
        def interrupt(_):
            self.rec.active=True
            return dict(gold=51)
        with patch.object(hud_values,'read',side_effect=interrupt) as read:
            self.assertIsNone(self.check())
            self.assertEqual(read.call_count,1)

    def test_timeout_or_account_switch_discards_partial_readings(self):
        for reason in ('deadline','logout'):
            clock=[10.]
            vault=SimpleNamespace(token='session')
            def stop(_):
                if reason=='deadline':
                    clock[0]+=3.1
                else:
                    vault.token=None
                return dict(health=46)
            with patch.object(self.rec,'vault',vault), patch.object(recordings.time,'monotonic',side_effect=lambda:clock[0]), \
                    patch.object(hud_values,'read',side_effect=stop) as read:
                self.assertIsNone(self.check())
                self.assertEqual(read.call_count,1)

    def test_loopback_response_is_scoped_uncached_and_image_free(self):
        with app.ThreadingHTTPServer(('127.0.0.1',0),app.ReviewHandler) as server:
            server.recorder=self.rec
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            def get(origin=None):
                conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=4)
                conn.request('GET',f'/api/recordings/{self.key}/1/turn',headers={'Origin':origin} if origin else {})
                response=conn.getresponse()
                body=json.loads(response.read())
                conn.close()
                return response,body
            try:
                with patch.object(hud_values,'read',return_value=dict(gold=25,health=999,level=14)):
                    self.assertEqual(get('https://example.org')[0].status,403)
                    response,body=get()
                    self.assertEqual(response.status,200)
                    self.assertEqual(response.getheader('Cache-Control'),'no-store')
                    self.assertEqual(body,dict(rounds=[dict(index=i,stage=f'3-{i}',verdict=v,values=dict(gold=25))
                                                       for i,v in [(1,'승리'),(2,'패배')]]))
                    self.rec.active=True
                    self.assertEqual(get()[0].status,409)
            finally:
                server.shutdown()
                thread.join(2)
