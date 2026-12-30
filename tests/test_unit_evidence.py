import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timezone

import numpy as np
from PIL import Image

import catalog
import unit_evidence as units


class RecognitionTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(catalog.BUNDLED.read_bytes())
        self.roster = {u['id']: u for u in self.data['units']}
        self.match = {'started': '2026-12-20T04:00:00+00:00', 'ended': '2026-12-20T04:35:00+00:00'}
        self.pieces = [dict(championName='DA_Ziggs19', starLevel=2, itemNames=['DA_TitansResolve', 'other']),
                       dict(championName='hidden'), dict(championName='DA_Ahri19', starLevel=1)]
        self.players = [{'boardPieces': self.pieces, 'PUUID': 'private', 'riotIdGameName': 'private'},
                        {'boardPieces': [dict(championName='DA_Gnar19', starLevel=1)]}]

    def test_private_fields_and_unknown_units_are_not_copied(self):
        teams = units.clean_boards(self.players, self.data)
        self.assertEqual([x['id'] for x in teams[0]], ['DA_Ziggs19', 'DA_19_Ahri'])
        self.assertEqual(teams[0][0]['items'], ['DA_TitansResolve'])
        self.assertNotIn('private', json.dumps(teams))

    def test_block_unfinished_game_and_wrong_session(self):
        with tempfile.TemporaryDirectory() as d:
            logs = Path(d)
            for status in ('recording', 'interrupted'):
                with patch.object(units, 'audio_events', side_effect=AssertionError()):
                    self.assertFalse(units.analyze(logs, dict(self.match, status=status), self.data, logs))
            self.assertFalse(units.analyze(logs, dict(self.match, ended=None), self.data, logs))
            file = logs/'TFTEoGStats.json'
            file.write_text(json.dumps({'statsBlock': {'gameLengthSeconds': 2100, 'players':self.players}}))
            end = units.times(self.match)[1]
            os.utime(file, (end, end-5))
            self.assertEqual(len(units.result_boards(logs,self.match,self.data)), 2)
            self.assertFalse(units.result_boards(logs,dict(self.match,recoveredEnd=True),self.data))
            os.utime(file, (end, end+45))
            self.assertFalse(units.result_boards(logs,self.match,self.data))
            file.write_text(json.dumps({'statsBlock': {'gameLengthSeconds': 110, 'players':self.players}}))
            os.utime(file, (end, end))
            self.assertFalse(units.result_boards(logs,self.match,self.data))

    def test_windowed_actor_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            logs=Path(d)
            fields = ('[{}][ 23]TFT: [Client] TFTAudioEventSubsystem: Trigger[Audio.Event.VO.Unit.Spell] '
                      'Actor[TFTCharacter_87654 {{DA_Ziggs19}}] ignored\n')
            (logs/'TFT.log').write_text(''.join(fields.format(stamp) for stamp in
                ['2026.12.20-03.58.00:000','2026.12.20-04.11.01:500','2026.12.20-04.56.00:000']))
            events = units.audio_events(logs, self.match, self.roster)
            self.assertEqual(events,[(datetime(2026,12,20,4,11,1,500000,tzinfo=timezone.utc).timestamp(),
                                      'Spell','87654','DA_Ziggs19')])

    def test_bad_log_line_and_fractional_recording_boundaries(self):
        match = dict(started='2026-12-20T04:00:00.500+00:00',ended='2026-12-20T04:35:00.500+00:00')
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder)/'TFT.log'
            stamps = ('04.00.00:499','04.00.00:500','04.10.70:000','04.10.00:5009',
                      '04.35.00:500','04.35.00:501')
            log.write_text(''.join(
                f'[2026.12.20-{s}][ 23]TFT: [Client] TFTAudioEventSubsystem: '
                'Trigger[Audio.Event.VO.Unit.Spell] Actor[TFTCharacter_1 {DA_Ziggs19}]\n'
                for s in stamps),encoding='ascii')
            os.utime(log,(units.times(match)[1],)*2)
            events = units.audio_events(Path(folder),match,self.roster)
            self.assertEqual(tuple(e[0] for e in events),units.times(match))

    def test_bench_and_later_opponent_spell_are_excluded(self):
        panel = dict(DA_Frontman19=2, DA_Illbeats19=1, DA_OceanSong19=1, DA_Arcanist19=1,
                     DA_GlitterBomb19=1, DA_Swiftstriker19=1)
        events = [(100,'Purchase','111','DA_Illaoi19'), (102,'Purchase','222','DA_Kayn19'),
                  (105,'Purchase','333','DA_Renekton19'), (107,'Purchase','444','DA_Ziggs19'),
                  (113,'Spell','111','DA_Illaoi19'), (116,'Spell','222','DA_Evelynn19'),
                  (121,'Spell','999','DA_Illaoi19'), (151,'Spell','777','DA_Jhin19')]
        own,enemy = units.identify_teams(self.roster,panel,events,110,143,set(),3)
        self.assertEqual({u['id'] for u in own}, {'DA_Renekton19','DA_Illaoi19','DA_Ziggs19'})
        self.assertEqual({u['id'] for u in enemy}, {'DA_Illaoi19','DA_Evelynn19'})
        self.assertEqual(units.identify_teams(self.roster,{},events,110,110,set(),0), [[],[]])

    def test_victory_is_not_an_enemy_cast_or_proof_of_ownership(self):
        roster = {'X': dict(cost=2, traits=['other'])}
        panel = dict(a=1, b=1, c=1)
        for t in (10, 12, 18):
            win = (t, 'UnitCombatVictory', 'one', 'X')
            for events in ([win], [(10, 'Spell', 'one', 'X'), win]):
                self.assertEqual(units.identify_teams(roster,panel,events,10,20,set(),3), [[], []])
                self.assertEqual(units.opponent_casts(events,10,20), set())
        events = [(3, '2Star', 'one', 'X'), (13, 'Spell', 'two', 'X'),
                  (18, 'UnitCombatVictory', 'one', 'X')]
        own, enemy = units.identify_teams(roster,panel,events,10,20,set(),3)
        self.assertEqual(own, [dict(id='X', stars=2, source='승리·보유 기록')])
        self.assertEqual(enemy, [dict(id='X', source='교전 스킬 추정')])
        self.assertEqual(units.opponent_casts(events,10,20), {('two','X')})
        events.insert(1, (11, 'Spell', 'one', 'X'))
        self.assertEqual(units.identify_teams(roster,panel,events,10,20,set(),3)[0][0]['source'],
                         '스킬·보유 기록')
        self.assertEqual(units.opponent_casts(events,10,20), {('two','X')})

    def test_early_cutoff_also_bounds_ownership_events(self):
        roster = {'X': dict(cost=2, traits=['other'])}
        panel = dict(a=1, b=1, c=1)
        for kind in ('Purchase','2Star','3Star','UnitCombatVictory'):
            events = [(10,'Spell','one','X'), (12,kind,'one','X')]
            own, enemy = units.identify_teams(roster,panel,events,10,11,set(),3)
            self.assertEqual(own, [])
            self.assertEqual(enemy, [dict(id='X',source='교전 스킬 추정')])
            self.assertEqual(units.opponent_casts(events,10,11), {('one','X')})
            self.assertEqual(units.opponent_casts(events,10,12), set())

    def test_low_information_and_ambiguous_board(self):
        self.assertEqual(units.trait_panel(Image.new('RGB',(1920,804))),{})
        self.assertEqual(units.read_number(np.zeros((15,11),dtype=np.uint8)),None)
        items=['DA_Deathblade','DA_SpearOfShojin','DA_TitansResolve']
        team=[dict(id='DA_Ziggs19',items=items),dict(id='DA_Gnar19',items=[])]
        holder=dict(team=1,items=[dict(id=k,similarity=.99) for k in items])
        row={'gear':{'holders':[holder]},'teams':[[],team]}
        self.assertIsNone(units.match_board(row,1,[team,team]))
        self.assertEqual(units.match_board(row,1,[team,team],0),1)
        row['teams'][1]=[team[0]]
        self.assertIsNone(units.match_board(row,1,[team]))
        units.bind_equipment(row,1,self.roster,[team[0],team[0]])
        self.assertNotIn('unitId',holder)

    def test_trait_mask_roundtrip(self):
        data,keys,templates=units.library()
        self.assertEqual(data['version'],self.data['dataVersion'])
        self.assertFalse({k for u in self.roster.values() for k in u['traits']}-set(keys))
        board = np.zeros((804,1920),np.uint8)
        source=templates[16][:,keys.index('DA_Illbeats19')].reshape(16,16)
        board[203:219,53:69]=np.clip(100+source*600,0,255)
        self.assertEqual(units.trait_panel(Image.fromarray(board)),{'DA_Illbeats19':1})

    def test_short_camera_switch_stops_spell_window_without_a_saved_frame(self):
        group = dict(frameTimes={'opening':25}, viewBreaks=[10,31.5,42])
        self.assertEqual(units.event_cutoff(group,'opening',100,130),105.5)
        self.assertEqual(units.event_cutoff(group,'opening',100,103),103)
        self.assertEqual(units.event_cutoff({},'opening',100,130),130)
        group.update(captureGaps=[dict(after=29,seconds=10)])
        self.assertEqual(units.event_cutoff(group,'opening',100,130),103)

    def test_hidden_shop_neutral_and_unreviewed_are_not_evidence(self):
        for stage, limited in [('2-4', []),('3-7', []),('2-5',['opening']),('',[])]:
            g = dict(stage=stage,reviewFrames=['opening'],index=1,frames=['opening'],
                     compactShopFrames=limited,review={'analysisProvider':'cloud','factors':[dict(captureNumber=1)]})
            with patch.object(units.Image,'open',side_effect=AssertionError()):
                self.assertIsNone(units.inspect_group(Path('.'),g,self.roster,[],set(),self.data,(1,2)))

    def test_result_not_reused_as_previous_round_and_linked_items(self):
        a, b = ['DA_Gnar19','DA_Ziggs19'], ['DA_Kayn19','DA_Illaoi19']
        first = ['DA_Deathblade','DA_GuinsoosRageblade']
        second = ['DA_TitansResolve','DA_SteraksGage']
        def make_team(names, gear):
            return [dict(id=names[0], items=gear), dict(id=names[1],items=[]), dict(id='DA_Sona19', items=[])]
        def make_holder(side, gear):
            return dict(team=side, items=[dict(id=item,similarity=.98) for item in gear], x=.5,y=.4,back=not side)
        boards = [make_team(a,first), make_team(b,second)]
        early = dict(teams=[[dict(id='DA_Taric19')],[]],gear={'holders':[]},bars=[3,3])
        last = dict(teams=[[dict(id=k) for k in side] for side in [a,b]],bars=[3,3],
                    gear={'holders':[make_holder(0,first),make_holder(1,second)]})
        result=units.reconcile({'1':early,'2':last},boards,self.roster,eligible_last=True)
        self.assertEqual(result,dict(own=boards[0],opponent=boards[1]))
        self.assertEqual(early['teams'],[[dict(id='DA_Taric19')],[]])
        self.assertEqual([h.get('unitId') for h in last['gear']['holders']], [a[0],b[0]])
        self.assertNotIn('DA_Sona19',json.dumps(last))

    def test_cache_pauses_for_new_match_and_excludes_unfinished(self):
        from recordings import Recorder, write_json
        with tempfile.TemporaryDirectory() as folder:
            recorder=Recorder(Path(folder),lambda: '19.2',None)
            identifier='f'*32
            dest=recorder.root/identifier
            dest.mkdir(parents=True)
            record=dict(self.match,id=identifier,patch=self.data['patchAtSync'],
                        groups=[dict(index=1,review=dict(factors=[{'captureNumber':1}]))])
            write_json(dest/'match.json',record)
            recorder.active=True
            with patch.object(units,'result_boards',side_effect=AssertionError()):
                self.assertEqual(units.cached(recorder,identifier,self.data),{})
            recorder.active=False
            stub=dict(groups={},version=self.data['dataVersion'])
            with patch.object(units,'analyze',return_value=stub) as fn:
                self.assertEqual(units.cached(recorder,identifier,self.data)['indices'],[1])
                units.cached(recorder,identifier,self.data)
                self.assertEqual(fn.call_count,1)
            self.assertEqual(json.loads((dest/'match.json').read_bytes()),record)

    def test_final_reconciliation_needs_visible_agreement_and_exact_last_round(self):
        equipment=['DA_Deathblade','DA_InfinityEdge','DA_SpearOfShojin']
        armor=['DA_DragonsClaw','DA_BrambleVest']
        units_a=['DA_Gnar19','DA_Ziggs19','DA_Braum19']
        board=[dict(id=k,items=gear) for k,gear in zip(units_a,[equipment,[],armor])]
        def row(count):
            return dict(teams=[[dict(id=k) for k in units_a[:2]],[]],bars=[count,3],
                        gear={'holders':[dict(team=0,back=False,x=.5,y=.4,
                              items=[dict(id=k,similarity=.94) for k in group]) for group in [equipment,armor]]})
        for last,count,confirmed in [(False,3,False),(True,4,False),(True,3,True)]:
            r=row(count)
            units.reconcile({'2':r},[board],self.roster,eligible_last=last)
            self.assertEqual(r.get('confirmed')==[0],confirmed)

    def test_component_progression_not_completed_item_transfer(self):
        pair=['DA_Deathblade','DA_SteraksGage']
        final=pair+['DA_InfinityEdge']
        self.assertTrue(units.equipment_fits(pair+['DA_Component_BFSword'],final))
        self.assertFalse(units.equipment_fits(pair+['DA_SpearOfShojin'],final))
        self.assertFalse(units.equipment_fits(pair+['DA_Component_ChainVest'],final))
