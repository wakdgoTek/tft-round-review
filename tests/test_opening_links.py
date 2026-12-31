from copy import deepcopy
import unittest

import lineup_review as lr
from tests.test_holder_continuity import inventory, setup


def point(x, y=.1, rank=2):
    return dict(team=1, x=x, y=y, badge=rank)


def cast(k):
    return dict(id=k, source='교전 스킬 추정')


def sample():
    m, b, _ = setup()
    b['lineupRevision'] = 6
    m['groups'].pop()
    del b['groups']['3']
    b['dictionary']['roster']['units'].append(dict(id='D', stats=dict(range=4)))
    for i, row in enumerate(b['groups'].values()):
        p, x, y, z = point(.63), point(.43), point(.5), point(.56)
        peer = dict(x, items=inventory('DA_Component_Vest'), unitId='B', unitSource='기물 외형 추정')
        rack = dict(p, items=inventory('a'))
        row.update(teams=[[], []], bars=[0, 4], bodyMatches=[dict(y, id='C'), dict(z, id='D')])
        if i:
            row['teams'][1] = [cast(k) for k in 'ABC']
            rack.update(unitId='A', unitSource='교전 장비·결과 대조', items=inventory('a', 'b'))
            peer.update(unitSource='교전 장비·결과 대조', items=inventory('DA_Component_Vest', 'c', 'd'))
        row['gear'].update(points=[p, x, y, z], holders=[rack, peer])
    return m, b


def later(weak=False):
    m, b = sample()
    first, last = b['groups'].values()
    source, owner = first['gear']['holders'][0], last['gear']['holders'][0]
    source.update(unitId='A', unitSource='기물 외형 추정')
    del owner['unitSource'], owner['unitId']
    if weak:
        last['gear']['points'][0]['badge'] = 3
        owner.update(items=inventory('a'))
        last['gear']['holders'][1]['items'] = inventory('DA_Component_Vest')
    last['teams'][1] = [dict(id='A', source='배너 후 외형 추정')]
    last['bodyMatches'].append(dict(point(.63), id='A', frame='opening', equipped=False,
                                    similarity=.68 if weak else .91, behindBanner=False))
    return m, b


def result(m, b, key='1'):
    return lr.archived(m, b)['groups'][key]['gear']['holders'][0].get('unitId')


class OpeningLinks(unittest.TestCase):
    def test_rematch_requires_direct_icons_on_both_wearers_and_witnesses(self):
        for stage in ('1', '2'):
            for index in (0, 1):
                for field, flags, valid in (
                    ('icon', dict(capture=1, opening=True), True),
                    ('icon', dict(capture=2), False),
                    ('icon', dict(frame='last'), False),
                    ('icon', dict(later=True), False),
                    ('icon', dict(opening=False), False),
                    ('icon', dict(similarity=True), False),
                    ('icon', dict(similarity=1.02), False),
                    ('holder', dict(manualName=True), False),
                    ('holder', dict(gearConfirmed=True), False),
                    ('holder', dict(manualGear=True), False),
                ):
                    with self.subTest(stage=stage, holder=index, flags=flags):
                        m, b = sample()
                        rack = b['groups'][stage]['gear']['holders'][index]
                        (rack if field == 'holder' else rack['items'][-1]).update(flags)
                        before = deepcopy(b)
                        self.assertEqual(result(m, b), 'A' if valid else None)
                        self.assertEqual(b, before)

    def test_two_copies_are_not_two_distinct_completed_items(self):
        m, b = sample()
        rack, peer = b['groups']['2']['gear']['holders']
        rack['items'] = inventory('a', 'a')
        self.assertIsNone(result(m, b))
        rack['items'] = inventory('a', 'a', 'b')
        self.assertEqual(result(m, b), 'A')
        peer['items'] = inventory('DA_Component_Vest', 'c', 'c')
        self.assertIsNone(result(m, b))

    def test_untrusted_competing_rack_can_still_veto_a_rematch(self):
        m, b = sample()
        gear = b['groups']['2']['gear']
        other = dict(gear['points'][2], items=inventory('a'))
        other['items'][0]['later'] = True
        gear['holders'].append(other)
        self.assertIsNone(result(m, b))
        other['items'][0]['id'] = 'unrelated'
        self.assertEqual(result(m, b), 'A')

    def test_growing_build_retains_saved_and_fresh_owners(self):
        m, b = sample()
        old = deepcopy(b)
        out = lr.archived(m, b)
        self.assertEqual(result(m, b), 'A')
        self.assertEqual(lr.archived(m, dict(b, lineupRevision=3)), out)
        self.assertIs(lr.archived(m, out), out)
        self.assertEqual(b, old)
        self.assertEqual(out['groups']['1']['gear']['holders'][0]['items'], inventory('a'))
        self.assertIn('3-2', out['groups']['1']['gear']['holders'][0]['unitSource'])
        self.assertEqual(out['groups']['2'], b['groups']['2'])
        self.assertIs(lr.enrich(m, b, {}, paused=lambda: True), b)

    def test_one_icon_and_unverified_rematches_do_not_identify_an_owner(self):
        for change in ('scout', 'lost', 'wrong', 'recycled', 'downgrade', 'tie', 'conflict',
                       'source', 'aspect', 'peer', 'moved', 'cast', 'range', 'confirmed',
                       'occupied', 'manual', 'recovered', 'previous', 'random', 'result'):
            with self.subTest(change=change):
                m, b = sample()
                first, last = b['groups'].values()
                g = last['gear']
                rack, peer = g['holders']
                if change == 'scout':
                    m['groups'][1]['review']['viewBlocked'] = True
                elif change == 'lost':
                    m['groups'][1]['captureGaps'] = True
                elif change == 'wrong':
                    first['gear']['points'][0]['suggestions'] = [dict(id='D')]
                elif change == 'recycled':
                    last['teams'][1][0]['source'] = '재대결 스킬·장비 추정'
                elif change == 'downgrade':
                    g['points'][0]['badge'] = 1
                elif change == 'tie':
                    g['holders'].append(dict(g['points'][2], items=inventory('a')))
                elif change == 'conflict':
                    alternate = deepcopy(last)
                    alternate.update(index=3, stage='3-3')
                    alternate['gear']['holders'][0]['unitId'] = 'E'
                    alternate['teams'][1][0] = cast('E')
                    b['dictionary']['roster']['units'].append(dict(id='E', stats=dict(range=4)))
                    b['groups']['3'] = alternate
                    m['groups'].append(dict(m['groups'][1], index=3, stage='3-3'))
                elif change == 'source':
                    rack['unitSource'] = '교전 스킬·장비 추정'
                elif change == 'aspect':
                    g['aspect'] += .2
                elif change == 'peer':
                    peer['items'][0]['similarity'] = .8
                elif change == 'moved':
                    g['points'][0]['x'] = rack['x'] = .67
                elif change == 'cast':
                    last['teams'][1].pop(1)
                elif change == 'range':
                    b['dictionary']['roster']['units'][0]['stats']['range'] = 1
                elif change == 'confirmed':
                    first['confirmed'] = [1]
                elif change == 'occupied':
                    first['bodyMatches'].append(dict(point(.35), id='A', frame='opening'))
                elif change == 'manual':
                    rack['manualGear'] = True
                elif change == 'recovered':
                    rack['items'][0]['recovered'] = True
                elif change == 'previous':
                    last['bodyMatches'][1]['source'] = '3-1 재대결 후열 스킬·장비 대조 추정'
                elif change == 'random':
                    rack['items'][1]['id'] = 'DA_ThiefsGloves'
                else:
                    rack['items'][0]['fromResult'] = True
                self.assertIsNone(result(m, b))

    def test_emblem_needs_an_independent_caster_and_permanent_item(self):
        m, b = sample()
        first, last = b['groups'].values()
        for row in (first, last):
            row['gear']['holders'][0]['items'] = inventory('a', 'x_Emblem')
        first['gear']['holders'][1]['items'] = inventory('c')
        last['gear']['points'][1]['x'] = last['gear']['holders'][1]['x'] = .36
        last['gear']['holders'][0]['items'][0]['similarity'] = .77
        last['teams'][1] = [cast('B'), cast('C')]
        self.assertEqual(result(m, b), 'A')
        moved = first['gear']['holders'][1]
        moved['items'][0]['capture'] = 2
        self.assertIsNone(result(m, b))
        moved['items'][0]['capture'] = 1
        moved['manualGear'] = True
        self.assertIsNone(result(m, b))
        del moved['manualGear']
        self.assertEqual(result(m, b), 'A')
        last['teams'][1].pop()
        self.assertIsNone(result(m, b))
        last['teams'][1].append(cast('C'))
        first['gear']['holders'][1]['items'] = inventory('DA_Component_Vest')
        self.assertIsNone(result(m, b))
        first['gear']['holders'][1]['items'] = inventory('c')
        first['gear']['holders'][0]['items'][1]['similarity'] = .89
        self.assertIsNone(result(m, b))

    def test_mana_needs_two_casting_peers_and_a_named_item_pair(self):
        m, b = sample()
        del b['groups']['2']
        row = b['groups']['1']
        row['teams'][1] = [cast(k) for k in 'ABC']
        g = row['gear']
        p = g['points'][0]
        p['suggestions'] = [dict(id='A', basis='명단·마나')]
        g['holders'][0]['items'] = inventory('a','b')
        g['holders'][1].update(items=inventory('c','d'), unitSource='교전 장비·결과 대조')
        self.assertEqual(result(m, b), 'A')
        g['points'][2]['suggestions'] = deepcopy(p['suggestions'])
        self.assertIsNone(result(m, b))
        del g['points'][2]['suggestions']
        g['holders'][1]['items'][0]['fromResult'] = True
        self.assertIsNone(result(m, b))
        del g['holders'][1]['items'][0]['fromResult']
        row['teams'][1].pop()
        self.assertIsNone(result(m, b))

    def test_later_mark_consumed_once_without_moving_or_copying_the_inventory(self):
        for weak in (True, False):
            m, b = later(weak)
            original = deepcopy(b)
            out = lr.archived(m, b)
            self.assertEqual(result(m, b, '2'), 'A')
            self.assertEqual(b, original)
            row = out['groups']['2']
            marks = [v for v in row['bodyMatches'] if v['id'] == 'A']
            self.assertEqual(len(marks), 2)
            self.assertTrue(all(v['equipped'] for v in marks))
            self.assertEqual(row['gear']['holders'][0]['items'], b['groups']['2']['gear']['holders'][0]['items'])
            self.assertIs(lr.archived(m, out), out)

    def test_no_reuse_of_late_or_ambiguous_pose(self):
        for change in ('shop', 'scout', 'break', 'delay', 'drift', 'duplicate', 'banner',
                       'weak', 'noUpgrade', 'changedPeer', 'unrelated', 'occupied', 'interrupted'):
            with self.subTest(change=change):
                m, b = later(change in ('noUpgrade','changedPeer','unrelated'))
                r, g = b['groups']['2'], m['groups'][1]
                mark = r['bodyMatches'][-1]
                if change == 'shop':
                    g['compactShopFrames'] = ['opening']
                elif change == 'scout':
                    g['review']['perspectives'][1]['view'] = '상대 정찰'
                elif change == 'break':
                    g['viewBreaks'] = [2]
                elif change == 'delay':
                    g['frameTimes']['opening'] += 2
                elif change == 'drift':
                    mark['x'] += .01
                elif change == 'duplicate':
                    r['bodyMatches'].append(dict(mark, x=.45))
                elif change == 'banner':
                    mark['behindBanner'] = True
                elif change == 'weak':
                    mark['similarity'] = .7
                elif change == 'noUpgrade':
                    r['gear']['points'][0]['badge'] = 2
                elif change == 'changedPeer':
                    r['gear']['holders'][1]['items'] = inventory('d')
                elif change == 'unrelated':
                    b['groups']['1']['gear']['holders'][0]['items'] = inventory('x')
                elif change == 'occupied':
                    r['positionMatches'] = [dict(point(.36), id='A')]
                else:
                    g['frames'] = [*g['frames'], 'planning']
                    g['compactShopFrames'] = ['planning']
                    g['frameTimes']['planning'] = 2
                self.assertIsNone(result(m, b, '2'))

    def test_repeated_cast_links_first_item_only_with_two_mana_readings(self):
        m, b = sample()
        first, last = b['groups'].values()
        first['gear']['holders'].pop(0)
        first['teams'][1] = [cast('A'), cast('D')]
        first['positionMatches'] = [dict(point(.63), id='A', source='후열 잔여 칸·스킬 추정')]
        first['gear']['holders'][0]['items'] = inventory('c')
        last['gear']['holders'][0] = dict(point(.63), items=inventory('staff'))
        for row in (first, last):
            row['gear']['points'][0]['suggestions'] = [dict(id='A', basis='명단·마나')]
        self.assertEqual(result(m, b, '2'), 'A')
        saved = deepcopy(b)
        first['gear']['points'][0]['suggestions'].clear()
        self.assertIsNone(result(m, b, '2'))
        first['gear']['points'][0]['suggestions'] = [dict(id='A', basis='명단·마나')]
        first['gear']['holders'][0]['items'] = inventory('x')
        self.assertIsNone(result(m, b, '2'))
        saved['groups']['2']['gear']['points'][1]['suggestions'] = [dict(id='A', basis='명단·마나')]
        self.assertIsNone(result(m, saved, '2'))

    def test_bare_repeated_cast_requires_an_appearance_and_two_shared_items(self):
        m, b = sample()
        first, last = b['groups'].values()
        for row in (first, last):
            row['gear']['holders'].pop(0)
        first['teams'][1] = [cast('A'),cast('C')]
        first['gear']['holders'][0]['items'] = inventory('c', 'd')
        last['bodyMatches'].append(dict(point(.63), id='A', source='교전 명단·국소 외형 추정'))
        self.assertEqual(lr.markers(lr.archived(m,b)['groups']['1'], 1)[0].name, 'A')
        old = deepcopy(b)
        first['gear']['holders'][0]['items'] = inventory('c')
        self.assertIsNone(lr.markers(lr.archived(m,b)['groups']['1'], 1)[0].name)
        old['groups']['2']['bodyMatches'][-1]['source'] = '마나 추정'
        self.assertIsNone(lr.markers(lr.archived(m,old)['groups']['1'], 1)[0].name)
