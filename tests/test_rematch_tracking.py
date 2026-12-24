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
