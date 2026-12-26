"""Offline experiment on post-match gaps. No model updates or player imports."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import re

import numpy as np

import appearance_bank as bank
from appearance_gate import Marker, check, segments


@dataclass(frozen=True, eq=False)
class View:
    marker: Marker
    stage: str
    features: tuple
    direct: str | None = None
    allowed: frozenset | None = None


def collect(game, groups, textures, roster, context):
    """Read unambiguous opening bars from BEFORE the final appearance pass."""
    from body_vision import DIRECT
    from formation_evidence import used_names
    from gear_evidence import GLOVES
    from local_parts import landmarks
    from opening_mana import same_point

    for key, crops in textures.items():
        row = groups[key]
        for side, x, y, pixels in crops:
            names, racks, points, invalid = landmarks(row, x, y, side)
            if invalid or len(points) != 1 or len(names) > 1:
                continue
            if any(item.get('recovered') or item['id'] in GLOVES
                   for rack in racks for item in rack['items']):
                continue
            p = points[0]
            marker = Marker(game, key, side, p['x'], p['y'])
            uid = next(iter(names), None)
            if uid:
                sources = [h.get('unitSource') for h in racks if h.get('unitId')]
                sources.extend(m.get('source') for field in ('positionMatches', 'bodyMatches')
                               for m in row.get(field, ()) if m['team'] == side
                               and same_point(m, x, y, row['gear']['aspect']))
                if uid in roster and sources and all(s in DIRECT for s in sources):
                    yield View(marker, row['stage'], bank.features(pixels), direct=uid)
                continue
            allowed = roster.keys() - used_names(row, side)
            if side in row.get('confirmed', ()):
                allowed.intersection_update(u['id'] for u in row['teams'][side])
            hints = {s['id'] for s in p.get('suggestions', ())}
            evidence = context.get(key, {}).get((side, p['x'], p['y']))
            for constraint in (hints, evidence):
                if constraint:
                    allowed.intersection_update(constraint)
            yield View(marker, row['stage'], bank.features(pixels), allowed=frozenset(allowed))


def _independent(query, votes, heads):
    """Collapse connected groups of near-clones, including the query itself."""
    views = [query, *votes]
    similar = np.ones((len(views), len(views)), dtype=bool)
    for i, (mean, _) in enumerate(heads):
        z = bank.normalize(np.stack([v.features[i] for v in views]) - mean)
        similar &= z @ z.T >= .97
    seen = set()
    for start, view in enumerate(views):
        if start in seen:
            continue
        pending = [start]
        while pending:
            index = pending.pop()
            if index not in seen:
                seen.add(index)
                pending.extend(np.flatnonzero(similar[index]))
        if start:
            yield view


def propose(views, baseline, banks):
    """Use only direct IDs unchanged on the frozen board. Never read truth."""
    views = list(views)
    counts = Counter(v.marker for v in views)
    by_camera = defaultdict(list)
    for v in views:
        p = v.marker
        if (p in baseline and counts[p] == 1 and p.side in (0, 1)
                and re.fullmatch(r'[1-9]-[1-9]', v.stage or '')):
            by_camera[p.game, p.side].append(v)
    reasons, witnesses, stages = {}, {}, {}
    available = defaultdict(set)
    compared, winners = set(), set()
    pending = defaultdict(list)
    occupied = {(p.game, p.key, p.side, uid) for p, uid in baseline.items() if uid}
    for (game, side), batch in by_camera.items():
        model = banks[game][side]
        queries, rounds = [], defaultdict(list)
        for v in batch:
            if v.direct and baseline[v.marker] == v.direct:
                rounds[v.stage].append(v)
            elif not v.direct and not baseline[v.marker]:
                queries.append(v)
        votes = defaultdict(list)
        opportunities = Counter()
        for stage, refs in sorted(rounds.items()):
            ids = Counter(r.direct for r in refs)
            refs = [r for r in refs if ids[r.direct] == 1]
            eligible = [q for q in queries if q.stage != stage
                        and all(q.marker.key != r.marker.key for r in refs)]
            if len(refs) < 3 or not eligible:
                continue
            compared.update(r.marker for r in refs)
            opportunities.update(q.marker for q in eligible)
            for q in eligible:
                available[q.marker].update(r.marker for r in refs)
            matches = bank.compare(model, [(q.stage, q.features) for q in eligible],
                                   [(stage, r.direct, r.features) for r in refs])
            lookup = {r.direct: r for r in refs}
            for q, match in zip(eligible, matches, strict=True):
                if match:
                    winner = lookup[match[0]]
                    votes[q.marker].append(winner)
                    winners.add(winner.marker)
        for q in queries:
            p = q.marker
            hits = votes[p]
            if len({r.direct for r in hits}) > 1:
                reasons[p] = 'conflict'
            elif opportunities[p] < 2:
                reasons[p] = 'insufficient_rounds'
            elif len(hits) < 2:
                reasons[p] = 'one_vote' if hits else 'no_vote'
            else:
                refs = list(_independent(q, hits, model[1]))
                uid = hits[0].direct
                slot = (game, p.key, side, uid)
                if len(refs) < 2:
                    reasons[p] = 'near_duplicate'
                elif slot in occupied or (q.allowed is not None and uid not in q.allowed):
                    reasons[p] = 'board_conflict'
                else:
                    pending[slot].append((p, refs))
    changes = {}
    for (*_, uid), choices in pending.items():
        for p, refs in choices:
            if len(choices) != 1:
                reasons[p] = 'ambiguous_slot'
                continue
            changes[p] = uid
            reasons[p] = 'proposed'
            witnesses[p] = tuple(r.marker for r in refs)
            stages[p] = tuple(r.stage for r in refs)
    return dict(changes=changes, reasons=reasons, compared=compared, winners=winners,
                witnesses=witnesses, stages=stages, available=dict(available))


def score(labels, baseline, trial, *, games):
    """Audit unlabelled changes and original errors outside the predictor."""
    changes = trial['changes']
    if any(p not in baseline or baseline[p] or not uid for p, uid in changes.items()):
        raise ValueError('Only existing gaps can be filled')
    result = check(labels, baseline, {**baseline, **changes}, games=games)
    wrong = {p for p, (truth, _, _) in labels.items() if baseline.get(p) and baseline[p] != truth}
    used = {p for markers in trial['witnesses'].values() for p in markers}
    result['references'] = {
        name: dict(total=len(group), wrong=len(group & wrong), unverified=len(group - labels.keys()))
        for name, group in [('compared', trial['compared']), ('winners', trial['winners']), ('used', used)]
    }
    # Each eligible stage contributes at most one reference per ID. Estimate
    # how many gaps could be filled even by a perfect ranker on these pools.
    gaps, support = Counter(), Counter()
    for p, (truth, middle, wearer) in labels.items():
        if baseline.get(p):
            continue
        reason = trial['reasons'].get(p, 'no_view')
        refs = trial['available'].get(p, ())
        matching = [r for r in refs if baseline[r] == truth]
        verified = [r for r in matching if r in labels and r not in wrong]
        for group in segments(p, middle, wearer):
            gaps[group, reason] += 1
            support[group, 'two_named'] += len(matching) >= 2
            support[group, 'two_verified'] += len(verified) >= 2
    result.update(gaps=gaps, support=support)
    result['unverified'] = len(changes.keys() - labels.keys())
    result['eligible'] = (result['passes'] and result['improved'] and not result['unverified']
                          and not result['references']['used']['wrong']
                          and not result['references']['used']['unverified'])
    return result
