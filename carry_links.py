"""Match opposing item builds across verified openings in one completed game."""
from collections import Counter
from dataclasses import dataclass

from formation_evidence import used_names
from holder_continuity import _completed, _stable
from lineup_review import fits, lane, order


@dataclass
class Fight:
    step: int
    aspect: float
    units: dict
    casts: set
    occupied: set
    slots: list
    items: dict

    @classmethod
    def read(cls, row, line):
        # Only direct casts count. A roster entry obtained from a rematch
        # must not become independent evidence of another rematch.
        casts = {u['id'] for u in row['teams'][1] if u.get('source') == '교전 스킬 추정'}
        count = Counter(s.name for s in line if s.name)
        units = {s.name:s for s in line if s.name and count[s.name] == 1}
        return cls(order(row), row['gear']['aspect'], units, casts, used_names(row, 1),
                   line, {id(s):_completed(s) for s in line})

    def gear(self, slot):
        return self.items[id(slot)]

    def unique(self, target, need):
        # Include imperfect competing readings when rejecting a tie.
        return not any(s is not target and s.holder and
                       not (need - Counter(m['id'] for m in s.holder['items'])) for s in self.slots)

    def rear_cast(self, slot, roster):
        if lane(slot.point) != 'rear' or not self.gear(slot):
            return
        options = {uid for uid in self.casts - self.occupied if fits(uid, 'rear', roster)}
        if len(options) != 1:
            return
        uid = next(iter(options))
        # No other unidentified rear wearer may be competing for the cast.
        if slot.hints - {uid} or any(s is not slot and not s.name and s.holder
                                    and lane(s.point) == 'rear' for s in self.slots):
            return
        return uid


def _mana(slot, uid):
    return slot.hints == {uid} and all(h.get('basis') == '명단·마나'
                                       for h in slot.point['suggestions'])


def _carry(a, b, s, t, roster):
    """Recover a build in progress even when neither item strip has a name."""
    uid = b.rear_cast(t, roster)
    if (not uid or not _mana(t, uid) or len(b.gear(t)) < 2 or s.name or t.name
            or s.hints - {uid} or len(b.casts) < 2):
        return
    # A repeated cast with the same two teammates and one sole possible
    # rear position in the first fight supports both observations.
    common = (a.casts | a.units.keys()) & (b.casts | b.units.keys())
    if (a.rear_cast(s, roster) == uid and len(common - {uid}) >= 2
            and len(a.casts & b.casts) >= 2
            and sum(not x.name and lane(x.point) == 'rear' for x in a.slots) == 1
            and sum(uid in x.hints for x in b.slots if x.holder) == 1):
        return uid, True
    # Without an earlier cast, do not extrapolate the identity backwards.
    # Two independently positioned frontliners must still accompany the
    # same completed carry build, and the mana clue must be unique.
    shared_front = {k for k in a.units.keys() & b.units.keys()
                    if lane(a.units[k].point) == lane(b.units[k].point) == 'front'}
    if (len(shared_front) >= 2 and sum(b.gear(t).values()) == 3
            and sum(uid in x.hints for x in b.slots) == 1
            and any(_stable(a.units[k], b.units[k], a.aspect) for k in shared_front)
            and not any(fits(k, 'rear', roster) and k != uid for k in a.casts)):
        return uid, False


def _known_owner(a, b, s, t):
    """Verify an item owner against a second independently identified wearer."""
    uid = s.name or t.name
    if not uid or uid not in (a.casts | b.casts) or (s.hints | t.hints) - {uid}:
        return
    if uid not in (a if s.name else b).units:
        return
    known = s if s.name else t
    if known.holder.get('unitSource') not in {
            '교전 스킬·마나·위치 추정', '교전 장비·결과 대조', '결과 장비 대조', '교전 스킬·장비 추정'}:
        return
    if len(a.gear(s)) < 2 and not (s.rank == t.rank and s.rank in (2, 3)
                                  and uid in (b if s.name else a).casts):
        return
    for peer in a.units.keys() & b.units.keys():
        first, last = a.units[peer], b.units[peer]
        if (peer == uid or peer not in (a.casts | b.casts)
                or not _stable(first, last, a.aspect)):
            continue
        items = a.gear(first)
        if (len(items) >= 2 and not items - b.gear(last)
                and not items.keys() & b.gear(t).keys()
                and a.unique(first, items) and b.unique(last, items)
                and (len(a.gear(s)) >= 2 or len(items) == 3)):
            return uid


def proposals(rows, cells, roster, paused):
    fights = [Fight.read(row, line) for row, line in zip(rows, cells)]
    for i, a in enumerate(fights):
        if paused():
            return
        for j in range(i+1, len(fights)):
            b = fights[j]
            if b.step - a.step > 7:
                break
            if abs(a.aspect - b.aspect) > .01:
                continue
            for s in a.slots:
                need = a.gear(s)
                if not need or not a.unique(s, need):
                    continue
                same = [v for v in b.slots if s.near(v, a.aspect)]
                if len(same) != 1:
                    continue
                t = same[0]
                if ((s.name and t.name) or not _stable(s, t, a.aspect) or need - b.gear(t)
                        or not b.unique(t, need) or sum(v.near(t, a.aspect) for v in a.slots) != 1):
                    continue
                if s.name or t.name:
                    uid = _known_owner(a, b, s, t)
                    if uid:
                        k, slot = (j, t) if s.name else (i, s)
                        stage = rows[i if s.name else j]['stage']
                        yield k, slot, uid, f'{stage} 재대결 장비·동료 스킬 대조 추정'
                else:
                    hit = _carry(a, b, s, t, roster)
                    if hit:
                        uid, both = hit
                        if both:
                            yield i, s, uid, f"{rows[j]['stage']} 재대결 후열 스킬·장비 대조 추정"
                        yield j, t, uid, f"{rows[i]['stage']} 재대결 장비·후열 스킬·시작 마나 대조 추정"
