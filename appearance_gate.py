"""Offline comparison on frozen marker labels. Never imported by the player."""
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Marker:
    game: int
    key: str
    side: int
    x: float
    y: float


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
        for group in ('all', 'enemy' if marker.side else 'own',
                      'middle_enemy' if middle and marker.side else None,
                      'wearer' if wearer else None):
            if group is None:
                continue
            stats[group, 'labels'] += 1
            stats[group, 'before'] += old == truth
            stats[group, 'after'] += new == truth
            stats[group, 'new_wrong'] += bool(new and new != truth and old != new)
    # Gains may never mask a lost correct prediction or a newly wrong one.
    return dict(stats=stats, losses=losses,
                passes=not losses and not stats['all', 'new_wrong'],
                improved=stats['all', 'after'] > stats['all', 'before'])
