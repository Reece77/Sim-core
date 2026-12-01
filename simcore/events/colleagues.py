"""Relationships between colleagues (TST formulas.md 16.7): two people who work together form a
pair; its start value comes from their temperaments, the game's behaviour tags push it each
month, and it drifts back toward the start. Events read pairs and change them. The player
sees only a label.

Lifted from PT `ptk/sim/events/colleagues.py` (ported from TST's); changed: who works together
(PT: people on the same open project team) and each person's start trait and monthly push are
the game's, passed in to `colleagues_month`.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable

from simcore.events.config import ColleaguesBalance
from simcore.events.models import ColleaguePair, EventsState, with_pairs
from simcore.kernel.fastcopy import replace

LABELS = ("hostile", "strained", "neutral", "good", "close")


def pair_key(x: int, y: int) -> tuple[int, int]:
    return (x, y) if x < y else (y, x)


def relationship_start(temperament_a: float, temperament_b: float, cfg: ColleaguesBalance) -> float:
    """round(base - per_temperament x |temperament_a - temperament_b|), clamped (true values)."""
    raw = round(cfg.start_base - cfg.start_per_temperament * abs(temperament_a - temperament_b))
    return float(max(cfg.start_clamp.lo, min(cfg.start_clamp.hi, raw)))


def clamp_relationship(value: float, cfg: ColleaguesBalance) -> float:
    return max(cfg.range.lo, min(cfg.range.hi, value))


def relationship_step(value: float, start: float, push: float, cfg: ColleaguesBalance) -> float:
    """One month: tag pushes first, then `drift` of the way back to the start value."""
    pushed = value + push
    return clamp_relationship(pushed + cfg.drift * (start - pushed), cfg)


def relationship_label(value: float, cfg: ColleaguesBalance) -> str:
    """hostile, strained, neutral, good or close, on the rounded value."""
    v = round(value)
    hostile, strained, good, close = cfg.label_bounds
    if v <= hostile:
        return "hostile"
    if v <= strained:
        return "strained"
    if v < good:
        return "neutral"
    if v < close:
        return "good"
    return "close"


def tag_push(tags: Iterable[str], cfg: ColleaguesBalance) -> float:
    """The monthly push a person's behaviour tags give each pair they are in (TST 16.7)."""
    return sum(cfg.tag_push.get(tag, 0.0) for tag in tags)


def colleagues_month(
    es: EventsState,
    working: Iterable[tuple[int, int]],
    staff: Collection[int],
    turn: int,
    cfg: ColleaguesBalance,
    *,
    temperament: Callable[[int], float],
    push: Callable[[int], float],
) -> EventsState:
    """The month's step: each pair in `working` (a < b) not yet known forms at its start value
    (from `temperament`); every pair whose people are both in `staff` takes one monthly step
    (with `push` of each person); pairs with someone gone are dropped."""
    existing = {p.key: p for p in es.colleagues}
    for a, b in working:
        if (a, b) not in existing:
            start = relationship_start(temperament(a), temperament(b), cfg)
            existing[(a, b)] = ColleaguePair(a, b, start, start, turn)
    pushes = {pid: push(pid) for pid in staff}
    out: list[ColleaguePair] = []
    for key in sorted(existing):
        pair = existing[key]
        if pair.a not in staff or pair.b not in staff:
            continue
        moved = relationship_step(pair.value, pair.start, pushes[pair.a] + pushes[pair.b], cfg)
        out.append(replace(pair, value=moved))
    return with_pairs(es, tuple(out))


def with_pair_value(es: EventsState, a: int, b: int, value: float) -> EventsState:
    pair = es.pair(a, b)
    if pair is None:
        return es
    pairs = tuple(replace(p, value=value) if p.key == pair.key else p for p in es.colleagues)
    return with_pairs(es, pairs)
