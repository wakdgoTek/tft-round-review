from copy import deepcopy
import unittest

from carry_links import Fight
from holder_continuity import complete
from holder_witness import proposals, SUFFIX
from lineup_review import REVISION, archived, markers
from tests.test_holder_continuity import inventory, setup
from tests.test_opening_links import later


def battles(moving=False):
    _, review, roster = setup()
    rows = list(review['groups'].values())
    for i, row in enumerate(rows):
        x = .40 + (.05 if moving and i else 0)
        p = dict(team=1, x=x, y=.10, badge=2)
        q = dict(team=1, x=.60, y=.10)
        first = dict(p, items=inventory('a'))
        second = dict(q, items=inventory('b', 'c'))
        row.update(teams=[[], []], bars=[0, 2], bodyMatches=[])
        row['gear'].update(points=[p, q], holders=[first, second])
        if moving:
            first['items'] = inventory('a', 'd', 'e')
            if not i:
                # This icon is not evidence, even when it differs from
                # the item observed in the two later photographs.
                first['items'][2].update(id='uncertain', recovered=True)
        if i:
            second['items'].append(dict(id='f', similarity=.95))
            for uid, holder, point in [('B', first, p), ('C', second, q)]:
                holder.update(unitId=uid, unitSource='기물 외형 추정')
                row['bodyMatches'].append(dict(point, id=uid, similarity=.8, equipped=True))
    return rows, roster


def votes(rows, roster, paused=lambda: False):
    fights = [Fight.read(row, markers(row, 1)) for row in rows]
    return [(i, s.point['x'], uid, reason) for i, s, uid, reason
            in proposals(rows, fights, roster, paused)]


def delayed(pair=False):
    m, review = later()
    review['lineupRevision'] = 7
    first, last = review['groups'].values()
    point = first['gear']['points'][0]
    first['bodyMatches'].append(dict(point, id='A', similarity=.8, equipped=True))
    last['bodyMatches'][-1].update(similarity=.77)
    for row in (first, last):
        row['gear']['holders'][0]['items'] = inventory('a', 'b') if pair else inventory('a')
    last['gear']['holders'][0]['items'].append(dict(id='hidden', similarity=.74, recovered=True))
    return m, review


def opening_cases():
    yield {}, dict(capture=1, opening=True, similarity=1), True
    for flags in (dict(capture=2), dict(frame='last'), dict(later=True), dict(opening=False),
                  dict(similarity=True), dict(similarity=1.01), dict(similarity='0.9'),
                  dict(similarity=float('nan')), dict(fromResult=True)):
        yield {}, flags, False
    for flags in (dict(manualName=True), dict(manualGear=True), dict(gearConfirmed=True)):
        yield flags, {}, False


class HolderWitness(unittest.TestCase):
    def test_opening_icons_on_both_wearers_and_witnesses(self):
        for moving in (False, True):
            for i, k in ((0, 0), (0, 1), (1, 0), (1, 1)):
                for holder, icon, valid in opening_cases():
                    with self.subTest(moving=moving, row=i, slot=k, holder=holder, icon=icon):
                        rows, roster = battles(moving)
                        rack = rows[i]['gear']['holders'][k]
                        rack.update(holder)
                        rack['items'][0].update(icon)
                        before = deepcopy(rows)
                        result = votes(rows if moving else rows[:2], roster)
                        self.assertEqual([v[2] for v in result], ['B', 'C'] if valid else [])
                        self.assertEqual(rows, before)

    def test_delayed_portrait_still_needs_direct_opening_icons(self):
        for pair in (False, True):
            for holder, icon, valid in opening_cases():
                with self.subTest(pair=pair, holder=holder, icon=icon):
                    m, review = delayed(pair)
                    rack = review['groups']['2']['gear']['holders'][0]
                    rack.update(holder)
                    rack['items'][0].update(icon)
                    before = deepcopy(review)
                    out = archived(m, review)
                    self.assertEqual(out['groups']['2']['gear']['holders'][0].get('unitId'),
                                     'A' if valid else None)
                    self.assertEqual(out['lineupRevision'], REVISION)
                    self.assertEqual(review, before)

    def test_only_an_explicitly_recovered_icon_can_be_ignored(self):
        rows, roster = battles(True)
        icons = rows[0]['gear']['holders'][0]['items']
        icons[0].update(similarity=.76)
        icons[1].update(similarity=.90)
        icons[2].update(similarity=.61)
        icons.insert(0, icons.pop())
        self.assertEqual([v[2] for v in votes(rows, roster)], ['B', 'C'])
        for flags in (dict(recovered=False), dict(recovered=False, similarity=float('nan')),
                      dict(fromResult=True)):
            with self.subTest(flags=flags):
                changed = deepcopy(rows)
                changed[0]['gear']['holders'][0]['items'][0].update(flags)
                self.assertFalse(votes(changed, roster))

    def test_direct_portrait_must_match_the_opening_even_when_holder_is_named(self):
        for flags in (dict(capture=2), dict(later=True), dict(opening=False),
                      dict(similarity=True), dict(similarity=1.01), dict(similarity='0.9')):
            with self.subTest(flags=flags):
                rows, roster = battles()
                rows[1]['bodyMatches'][0].update(flags)
                self.assertFalse(votes(rows[:2], roster))

    def test_spell_owner_must_retain_build_with_independent_team(self):
        def pair():
            rows, roster = battles()
            a, b = rows[:2]
            for r in (a,b):
                r['teams'][1] = [dict(id=k, source='교전 스킬 추정') for k in ('A','B')]
                r['gear']['points'].pop(0)
                r['gear']['holders'].pop(0)
                r['gear']['points'].extend([dict(team=1,x=x,y=.21) for x in (.40, .50)])
                r['bars'][1] = 3
                r['bodyMatches'] = []
            a['teams'][1].append(dict(id='C',source='교전 스킬 추정'))
            b['gear']['holders'][0].update(unitSource='교전 장비·결과 대조')
            return [a,b], roster
        rows, roster = pair()
        self.assertEqual([v[2] for v in votes(rows, roster)], ['C'])
        rival = deepcopy(rows[1])
        rival['stage'] = '3-3'
        rack = rival['gear']['holders'][0]
        rack.update(unitId='B')
        rack['items'][0]['capture'] = 2
        self.assertFalse(votes(rows + [rival], roster))
        for case in ('peer','ally','copy','recovered','single','cast','swap','manual'):
            with self.subTest(case=case):
                (x,y), roster = pair()
                anchor = y['gear']['holders'][0]
                if case == 'peer': y['teams'][1].pop()
                if case == 'ally': x['teams'][0].append(dict(id='C'))
                if case == 'copy': anchor.update(unitSource='재대결 장비·배치 추정')
                if case == 'recovered': anchor['items'][0]['recovered'] = True
                if case == 'single': x['gear']['holders'][0]['items'].pop()
                if case == 'cast': x['teams'][1].pop()
                if case == 'swap': anchor['items'][1]['id'] = 'd'
                if case == 'manual': anchor.update(manualGear=True)
                self.assertFalse(votes([x,y],roster))

    def test_delayed_wearer_requires_a_separate_observation_in_another_fight(self):
        for pair in (False, True):
            m, review = delayed(pair)
            before = deepcopy(review)
            updated = archived(m, review)
            self.assertEqual(review, before)
            self.assertEqual(archived(m, dict(review, lineupRevision=3)), updated)
            last = updated['groups']['2']
            slot = last['gear']['holders'][0]
            self.assertEqual(slot['unitId'], 'A')
            self.assertEqual(slot['items'], before['groups']['2']['gear']['holders'][0]['items'])
            self.assertTrue(next(x for x in last['bodyMatches'] if x.get('frame'))['equipped'])
            self.assertIs(archived(m, updated), updated)

    def test_one_visible_item_cannot_bridge_more_than_a_stage(self):
        for stage, pair, expected in [('4-1',False,'A'),('4-2',False,None),('4-2',True,'A')]:
            with self.subTest(stage=stage, pair=pair):
                m, review = delayed(pair)
                m['groups'][1]['stage'] = review['groups']['2']['stage'] = stage
                output = archived(m, review)
                self.assertEqual(output['groups']['2']['gear']['holders'][0].get('unitId'), expected)

    def test_delayed_portrait_capture_must_agree_with_the_followup_frame(self):
        for number, expected in ((2, 'A'), (1, None), (3, None)):
            with self.subTest(number=number):
                m, review = delayed()
                review['groups']['2']['bodyMatches'][-1]['capture'] = number
                result = archived(m, review)
                self.assertEqual(result['groups']['2']['gear']['holders'][0].get('unitId'), expected)

    def test_no_delayed_link_on_scout_duplicate_or_recovered_evidence(self):
        for case in ('scout', 'gap', 'long', 'blur', 'weak', 'moved', 'rank', 'only-recovered',
                     'other-gear', 'missing', 'used', 'competing', 'gloves', 'wrong-source'):
            with self.subTest(case=case):
                m, review = delayed()
                first, last = review['groups'].values()
                group, mark = m['groups'][1], last['bodyMatches'][-1]
                rack = last['gear']['holders'][0]
                if case == 'scout':
                    group['viewBreaks'] = [2]
                elif case == 'gap':
                    group['captureGaps'] = True
                elif case == 'long':
                    group['frameTimes']['opening'] = 4.8
                elif case == 'blur':
                    group['unreadableFrames'] = ['opening']
                elif case == 'weak':
                    mark['similarity'] = .6
                elif case == 'moved':
                    mark['y'] += .015
                elif case == 'rank':
                    last['gear']['points'][0].pop('badge')
                elif case == 'only-recovered':
                    rack['items'][0]['recovered'] = True
                elif case == 'other-gear':
                    first['gear']['holders'][0]['items'] = inventory('hidden')
                elif case == 'missing':
                    first['bodyMatches'].pop()
                elif case == 'used':
                    last['positionMatches'] = [dict(team=1, id='A', x=.3, y=.1)]
                elif case == 'competing':
                    last['gear']['holders'][1]['items'] = inventory('a')
                elif case == 'gloves':
                    rack['items'][1]['id'] = 'DA_ThiefsGloves'
                elif case == 'wrong-source':
                    first['gear']['holders'][0]['unitSource'] = '반복 장비·재대결 추정'
                out = archived(m, review)['groups']['2']
                self.assertNotIn('unitId', out['gear']['holders'][0])

    def test_archive_upgrade_only_adds_missing_identities(self):
        rows, roster = battles(True)
        before = deepcopy(rows)
        self.assertTrue(complete(rows, roster, {}, lambda: False, captures={}, previous=7))
        holders = rows[0]['gear']['holders']
        self.assertEqual([h['unitId'] for h in holders], ['B', 'C'])
        self.assertEqual(rows[1:], before[1:])
        for h, orig in zip(holders, before[0]['gear']['holders']):
            self.assertEqual(h['items'], orig['items'])
            self.assertTrue(h['unitSource'].endswith(SUFFIX))
        after = deepcopy(rows)
        self.assertTrue(complete(rows, roster, {}, lambda: False, captures={}, previous=7))
        self.assertEqual(rows, after)

    def test_two_disjoint_builds_and_independent_opening_portraits(self):
        rows, roster = battles()
        old = deepcopy(rows)
        self.assertEqual(votes(rows[:2], roster), [
            (0, .4, 'B', '3-2' + SUFFIX), (0, .6, 'C', '3-2' + SUFFIX)])
        self.assertEqual(votes(rows, roster, lambda: True), [])
        self.assertEqual(rows, old)
        self.assertEqual(votes(rows[:1], roster), [])

    def test_no_replacement_of_known_wearer(self):
        rows, roster = battles()
        first, last = rows[:2]
        first['gear']['holders'][0] = deepcopy(last['gear']['holders'][0])
        first['bodyMatches'] = [deepcopy(last['bodyMatches'][0])]
        self.assertEqual(votes(rows[:2], roster), [(0, .6, 'C', '3-2' + SUFFIX)])
        first['gear']['holders'][0]['unitSource'] = '다른 교전' + SUFFIX
        self.assertEqual(votes(rows[:2], roster), [])

    def test_contradictory_rematches_do_not_break_ties(self):
        rows, roster = battles()
        rows[2]['bodyMatches'][1]['id'] = 'A'
        rows[2]['gear']['holders'][1]['unitId'] = 'A'
        self.assertEqual(votes(rows, roster), [])
        rows[2]['gear']['holders'][1]['items'][0]['capture'] = 2
        self.assertEqual(votes(rows, roster), [])
        del rows[2]['gear']['holders'][1]['items'][0]['capture']
        rows[2]['bodyMatches'][1]['capture'] = 2
        self.assertEqual(votes(rows, roster), [])

    def test_ignore_unreliable_inventories_or_nonindependent_names(self):
        for case in ('manual', 'gloves', 'recovered', 'result', 'component', 'weak',
                     'rank', 'lost', 'badge', 'recycled', 'stale', 'delayed', 'occupied',
                     'conflict', 'tie', 'crowded', 'role', 'missing', 'aspect', 'overlap',
                     'duplicate', 'unlinked', 'low-score', 'manual-peer', 'orphan', 'confirmed',
                     'no-bars', 'repeated-cast'):
            with self.subTest(case=case):
                rows, roster = battles()
                a, b = rows[:2]
                source = a['gear']['holders'][0]
                target = b['gear']['holders'][1]
                if case == 'manual':
                    source.update(manualGear=True)
                elif case == 'gloves':
                    target['items'][2]['id'] = 'DA_ThiefsGloves'
                elif case == 'recovered':
                    source['items'][0]['recovered'] = True
                elif case == 'result':
                    target['items'][1]['fromResult'] = True
                elif case == 'component':
                    target['items'][2]['id'] = 'DA_Component_Vest'
                elif case == 'weak':
                    source['items'][0]['similarity'] = .81
                elif case == 'rank':
                    a['gear']['points'][0]['badge'] = 3
                elif case == 'lost':
                    b['bars'][1] += 1
                elif case == 'badge':
                    a['gear']['points'][0].pop('badge')
                elif case == 'recycled':
                    target['unitSource'] = '반복 장비·재대결 추정'
                elif case == 'stale':
                    b['stage'] = '5-2'
                elif case == 'delayed':
                    b['bodyMatches'][0]['frame'] = 'opening-alt'
                elif case == 'occupied':
                    a['bodyMatches'].append(dict(team=1, x=.5, y=.1, id='C', frame='opening'))
                elif case == 'conflict':
                    a['gear']['points'][1]['suggestions'] = [dict(id='A')]
                elif case in ('tie', 'crowded'):
                    point = dict(team=1, x=.5 if case == 'tie' else .405, y=.1)
                    b['gear']['points'].append(point)
                    b['bars'][1] += 1
                    if case == 'tie':
                        b['gear']['holders'].append(dict(point, items=inventory('a')))
                elif case == 'role':
                    roster['B']['stats']['range'] = 1
                elif case == 'missing':
                    b['bodyMatches'].pop()
                elif case == 'aspect':
                    b['gear']['aspect'] += .2
                elif case == 'overlap':
                    target['items'][2]['id'] = 'a'
                elif case == 'duplicate':
                    a['gear']['holders'][1]['items'] = inventory('b', 'b')
                elif case == 'unlinked':
                    b['bodyMatches'][0]['x'] = .5
                elif case == 'low-score':
                    b['bodyMatches'][0]['similarity'] = .4
                elif case == 'manual-peer':
                    target['manualGear'] = True
                elif case == 'orphan':
                    b['gear']['holders'].append(dict(team=1, x=.5, y=.2, items=inventory('a')))
                elif case == 'confirmed':
                    a.update(confirmed=[1], teams=[[], [dict(id='C')]])
                elif case == 'no-bars':
                    del b['bars']
                elif case == 'repeated-cast':
                    a['teams'][1].extend([dict(id='C'), dict(id='C')])
                self.assertEqual(votes(rows[:2], roster), [])

    def test_lateral_move_requires_both_named_builds_twice(self):
        rows, roster = battles(True)
        self.assertEqual(votes(rows[:2], roster), [])
        self.assertEqual(votes(rows, roster), [
            (0, .4, 'B', '3-2·3-3' + SUFFIX), (0, .6, 'C', '3-2·3-3' + SUFFIX)])
        for case in ('changed', 'reconstructed', 'moved', 'weak', 'gloves', 'ambiguous', 'tie'):
            with self.subTest(case=case):
                altered = deepcopy(rows)
                first = altered[0]['gear']['holders'][0]
                if case == 'changed':
                    altered[2]['gear']['holders'][0]['items'][2]['id'] = 'g'
                elif case == 'reconstructed':
                    first['items'][0].update(recovered=True)
                elif case == 'moved':
                    for row in altered[1:]:
                        row['bodyMatches'][1]['x'] = .55
                        row['gear']['points'][1]['x'] = row['gear']['holders'][1]['x'] = .55
                elif case == 'weak':
                    first['items'][0]['similarity'] = .5
                elif case == 'gloves':
                    first['items'][2]['id'] = 'DA_ThiefsGloves'
                elif case == 'ambiguous':
                    altered[2]['bodyMatches'][1].update(id='B')
                elif case == 'tie':
                    row = altered[0]
                    point = dict(team=1, x=.5, y=.1)
                    row['bars'][1] += 1
                    row['gear']['points'].append(point)
                    other = inventory('a', 'd')
                    other[0].update(recovered=True)
                    row['gear']['holders'].append(dict(point, items=other))
                self.assertEqual(votes(altered, roster), [])
