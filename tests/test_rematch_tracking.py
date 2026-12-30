"""Cross-fight tracking must never become a transitive roster copy."""
import unittest

import body_vision
import unit_evidence as ue


def fight(index, uid=None, *, known=True, x=.5, star=2, items=('a', 'b')):
    holder = dict(team=1, x=x, y=.22, badge=star,
                  items=[dict(id=k, similarity=.95) for k in items])
    if uid:
        holder.update(unitId=uid, unitSource=body_vision.SOURCE)
    entries = [dict(id=uid or 'A', source='교전 스킬 추정')] if known else []
    return dict(gear=dict(holders=[holder], capture=1, aspect=2), teams=[[], entries],
                index=index, bars=[4, 4], stage=f'3-{index}', _casts={(10, 'A')})


def first(row):
    return row['gear']['holders'][0]


def run(rows, boards=None):
    links = ue.track_pairs(rows, boards or [None]*len(rows))
    ue.track_opponents(dict(enumerate(rows)), links, lambda: False)


class RematchTracking(unittest.TestCase):
    def test_one_stage_or_two_same_name_casters_cannot_be_an_independent_vote(self):
        for case in ('same', 'two_copies', 'duplicate_source'):
            source, target = fight(1,'A'), fight(2)
            rows = [source, target]
            if case == 'same':
                target['stage'] = source['stage']
            elif case == 'two_copies':
                source['_casts'].add((11,'A'))
            else:
                rows.append(fight(1,'A'))
            with self.subTest(case=case):
                self.assertFalse(ue.track_pairs(rows, [None] * len(rows)))
                run(rows)
                self.assertNotIn('unitId', first(target))

    def test_single_item_needs_shared_caster_and_known_name(self):
        for known in (False, True):
            r = fight(2, known=known, items=('a',))
            run([fight(1, 'A', items=('a',)), r])
            self.assertEqual(first(r).get('unitId'), 'A' if known else None)
            if known:
                self.assertEqual(first(r)['witness']['stage'], '3-1')
                self.assertEqual(len(r['teams'][1]), 1)

    def test_later_reference_does_not_copy_position_or_items(self):
        row = fight(1, known=False)
        run([row, fight(2, 'A', items=('a', 'b', 'c'), x=.51)])
        self.assertEqual(first(row)['unitSource'], ue.TRACK_SOURCE)
        self.assertEqual(first(row)['x'], .5)
        self.assertEqual(len(first(row)['items']), 2)
        self.assertEqual(first(row)['witness']['x'], .51)
        self.assertEqual(row['teams'][1][0]['id'], 'A')

    def test_duplicate_gear_and_conflicting_opponents(self):
        row = fight(2)
        run([fight(1, 'A'), row], [0, 1])
        self.assertNotIn('unitId', first(row))
        row['gear']['holders'].append(first(fight(2)))
        run([fight(1, 'A'), row])
        self.assertFalse(any('unitId' in h for h in row['gear']['holders']))

    def test_conflicting_witnesses(self):
        row = fight(2)
        run([fight(1, 'A'), row, fight(3, 'B')])
        self.assertNotIn('unitId', first(row))

    def test_no_chaining_no_impossible_demotion_or_shift(self):
        row, last = fight(2, x=.515), fight(3, x=.53)
        run([fight(1, 'A'), row, last])
        self.assertEqual(first(row)['unitId'], 'A')
        self.assertNotIn('unitId', first(last))
        for other in [fight(2, star=1), fight(2, x=.6), fight(2, items=('c',))]:
            run([fight(1, 'A'), other])
            self.assertNotIn('unitId', first(other))

    def test_no_shared_actor_or_verified_board(self):
        row = fight(1)
        row['_casts'] = {(11, 'A')}
        run([row, fight(2, 'A')])
        self.assertNotIn('unitId', first(row))

    def test_closed_team_and_no_relabel(self):
        for flag in ('confirmed', 'full'):
            row = fight(2, known=False)
            if flag == 'confirmed':
                row['confirmed'] = [1]
            else:
                row['bars'][1] = 0
            run([fight(1, 'A'), row])
            self.assertNotIn('unitId', first(row))
        row = fight(2, 'B')
        run([fight(1, 'A'), row])
        self.assertEqual(first(row)['unitId'], 'B')

    def test_pause(self):
        rows = [fight(1, 'A'), fight(2)]
        self.assertFalse(ue.track_pairs(rows, [None]*2, lambda: True))
        ue.track_opponents(dict(enumerate(rows)), ue.track_pairs(rows, [None]*2), lambda: True)
        self.assertNotIn('unitId', first(rows[1]))


def opening(index, uid=None, fill=.4, **kwargs):
    row = fight(index, uid, **kwargs)
    h = first(row)
    row['_readings'] = [(h['x'], h['y'], fill)]
    if uid:
        h['unitSource'] = '외형·시작 마나 대조'
    return row


class OpeningRecheck(unittest.TestCase):
    def recheck(self, *rows, mana=40, paused=False):
        roster = {k: dict(stats=dict(range=1, startMana=mana, maxMana=100)) for k in ('A', 'B')}
        links = ue.track_pairs(rows, [None]*len(rows))
        ue.verify_rematches(dict(enumerate(rows)), links, roster, lambda: paused)

    def test_single_anchor_requires_independent_cast_and_matching_gauge(self):
        for known in (False, True):
            row = opening(1, known=known)
            self.recheck(row, opening(2, 'A', fill=.42))
            self.assertEqual(first(row).get('unitId'), 'A' if known else None)
            if known:
                self.assertEqual(first(row)['openingMana'], 40)
                self.assertNotIn('secondWitness', first(row))

    def test_two_rounds_are_attached_without_copying_items_or_raw_events(self):
        row = opening(1, known=False)
        self.recheck(row, opening(2, 'A', items=('a','b','c')), opening(3, 'A'))
        h = first(row)
        self.assertEqual(h['unitId'], 'A')
        self.assertEqual(len(h['items']), 2)
        self.assertEqual([h[k]['stage'] for k in ('witness', 'secondWitness')], ['3-2','3-3'])
        self.assertEqual(h['secondWitness']['sharedItems'], 2)
        self.assertEqual(set(h['witness']), {'index','stage','capture','aspect','x','y','sharedItems'})

    def test_hidden_gauge_needs_two_observations_of_same_actor_and_permanent_pair(self):
        for count in (1, 2):
            row = opening(1, fill=None, items=('a','a','b'))
            witnesses = [opening(i+2, 'A', items=('a','a')) for i in range(count)]
            self.recheck(row, *witnesses)
            self.assertEqual(first(row).get('unitId'), 'A' if count==2 else None)
            self.assertNotIn('openingMana', first(row))
        for pair in (('a',), ('a','b'), ('DA_ThiefsGloves','a','a')):
            row = opening(1, fill=None, items=('a','a','b'))
            self.recheck(row, opening(2, 'A', items=pair), opening(3, 'A', items=('a','a')))
            self.assertNotIn('unitId', first(row))

    def test_no_cast_overlap_no_votes_or_cascading_estimates(self):
        for change in ('repeat', 'tracked', 'otherActor', 'contradict', 'wrongLane', 'wrongMana', 'moved',
                       'demotion', 'full', 'closed', 'ambiguous', 'missing', 'paused'):
            row = opening(1, known=False)
            a, b = opening(2, 'A'), opening(3, 'A')
            if change == 'repeat': b['stage'] = a['stage']
            if change == 'tracked': first(b)['unitSource'] = ue.TRACK_SOURCE
            if change == 'otherActor': b['_casts'] = {(11, 'A')}
            if change == 'contradict': first(b)['unitId'] = 'B'
            if change == 'wrongLane': first(b)['y'] = .08
            if change == 'wrongMana': row['_readings'] = [(.5,.22,.23)]
            if change == 'moved': b = opening(3, 'A', x=.55)
            if change == 'demotion': first(b)['badge'] = 1
            if change == 'full': row['bars'][1] = 0
            if change == 'closed': row['confirmed'] = [1]
            if change == 'ambiguous': row['gear']['holders'].append(first(opening(1, x=.45)))
            if change == 'missing': del row['_readings']
            self.recheck(row, a, b, paused=change == 'paused')
            self.assertNotIn('unitId', first(row), change)

    def test_empty_bar_alone_does_not_support_an_unknown_name(self):
        row = opening(1, fill=0, known=False)
        a, b = opening(2, 'B', fill=0), opening(3, 'B', fill=0)
        self.recheck(row, a, b, mana=0)
        self.assertNotIn('unitId', first(row))
