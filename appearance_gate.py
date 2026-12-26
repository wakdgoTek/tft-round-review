"""Offline comparison on frozen marker labels. Never imported by the player."""
from collections import Counter, defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Marker:
    game: int
    key: str
    side: int
    x: float
    y: float


def segments(marker, middle, wearer):
    yield 'all'
    yield 'enemy' if marker.side else 'own'
    if middle and marker.side:
        yield 'middle_enemy'
    if wearer:
        yield 'wearer'
        if middle and marker.side:
            yield 'middle_enemy_wearer'


def check(labels, baseline, candidate, *, games):
    """Map the exact same positions to IDs. Absent predictions count as misses."""
    if not labels or not games or {p.game for p in labels} != set(games):
        raise ValueError("Labels must cover all requested held-out games")
    stats = Counter()
    losses = []
    for marker, (truth, middle, wearer) in labels.items():
        if marker.side not in (0, 1) or not isinstance(truth, str) or not truth.strip():
            raise ValueError("Invalid held-out label")
        old, new = baseline.get(marker), candidate.get(marker)
        if old == truth and new != truth:
            losses.append(marker)
        for group in segments(marker, middle, wearer):
            stats[group, 'labels'] += 1
            stats[group, 'before'] += old == truth
            stats[group, 'after'] += new == truth
            stats[group, 'unknown_before'] += not old
            stats[group, 'unknown_after'] += not new
            stats[group, 'wrong_before'] += bool(old and old != truth)
            stats[group, 'wrong_after'] += bool(new and new != truth)
            stats[group, 'new_wrong'] += bool(new and new != truth and old != new)
    # Gains may never mask a lost correct prediction or a newly wrong one.
    return dict(stats=stats, losses=losses,
                passes=not losses and not stats['all', 'new_wrong'],
                improved=stats['all', 'after'] > stats['all', 'before'])


def diagnose(labels, predictions, observations, ranks, *, games):
    """Group failures without exporting crops. All IDs must use the same vocabulary.

    observations contains (game, side, unit_id) triples before the fold split.
    ranks maps a marker to the true unit's one-based standalone rank. Pass an
    explicit None for a failed lookup or unusable crop. A rank is not proof
    that the final board should have accepted the standalone prediction.
    """
    games = set(games)
    check(labels, predictions, predictions, games=games)
    if len(games) < 2:
        raise ValueError("Expected at least two independent matches")
    sources = defaultdict(Counter)
    for game, side, uid in observations:
        if game not in games or side not in (0, 1) or not isinstance(uid, str) or not uid.strip():
            raise ValueError("Invalid training observation")
        sources[side, uid][game] += 1
    totals, breakdown, by_unit = Counter(), Counter(), Counter()
    for marker, (truth, middle, wearer) in labels.items():
        output = predictions.get(marker)
        state = 'correct' if output == truth else 'wrong' if output else 'unknown'
        # Many frames from the held-out match must contribute zero support.
        support = sources[marker.side, truth]
        n = len(support) - int(marker.game in support)
        coverage = 'none' if not n else 'one_game' if n == 1 else 'multiple_games'
        groups = tuple(segments(marker, middle, wearer))
        for group in groups:
            totals[group, coverage, state] += 1
        if state == 'correct':
            continue
        if not n:
            bucket = 'unseen'
        elif marker not in ranks:
            raise ValueError("Missing diagnostic for covered marker")
        elif ranks[marker] is None:
            bucket = 'unscored'
        elif type(ranks[marker]) is not int or ranks[marker] < 1:
            raise ValueError("Expected positive integer rank or None")
        else:
            bucket = 'top3' if ranks[marker] <= 3 else 'below3'
        for group in groups:
            breakdown[group, bucket, state] += 1
        by_unit[marker.side, truth, coverage, bucket, state] += 1
    return dict(totals=totals, breakdown=breakdown, by_unit=by_unit)
