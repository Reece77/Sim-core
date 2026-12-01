"""Event modifiers (TST formulas.md 23.2): a choice's lasting percent change to one stat of a
person, a unit or the whole entity. A modifier starts in the month it is chosen, applies every
month for its months, then expires. Several on the same stat multiply.

Lifted from PT `ptk/sim/events/modifiers.py` (ported from TST's); changed: the stats and the
target words each accepts are the catalog's; which targets reach a person (their own, their
unit's, their entity's) is the game's to say when it asks for a factor (`stat_factor`).
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace

from simcore.events.catalog import EventCatalog, TargetScheme, kind_id
from simcore.events.config import CapTerms
from simcore.events.formulas import clamp_modifier
from simcore.events.models import Effect, EventsState, Modifier, Severity, with_modifier


def running(es: EventsState, entity_id: int, turn: int) -> tuple[Modifier, ...]:
    """The entity's modifiers that apply this month."""
    return tuple(m for m in es.modifiers if m.entity_id == entity_id and m.active(turn))


def stat_factor(
    es: EventsState,
    turn: int,
    entity_id: int,
    stat: str,
    targets: Collection[tuple[str, int | None]],
) -> float:
    """The product of the entity's active modifiers on `stat` whose (kind, id) target is one
    of `targets`, in modifier order (1.0 with none). PT: a person's own, their unit's and
    their entity's targets."""
    out = 1.0
    for m in es.modifiers:
        if m.entity_id != entity_id or m.stat != stat or not m.active(turn):
            continue
        if kind_id(m.target) in targets:
            out *= m.factor
    return out


def start_modifier(
    es: EventsState,
    entity_id: int,
    event_id: int | None,
    effect: Effect,
    severity: Severity,
    turn: int,
    *,
    catalog: EventCatalog,
    scheme: TargetScheme,
    caps: CapTerms,
) -> EventsState:
    """A chosen modifier effect starts this month, its value and months clamped again (the
    stored choice was validated already; this keeps a hand-edited save inside the caps)."""
    kind, ident = kind_id(effect.target)
    stats = catalog.modifier_stats
    if effect.stat not in stats or ident is None:
        return es
    if kind not in scheme.kinds_of_words(stats[effect.stat]):
        return es
    value, months = clamp_modifier(effect.value, effect.months, severity, caps)
    if value == 0:
        return es
    modifier = Modifier(
        id=es.next_modifier_id,
        entity_id=entity_id,
        event_id=event_id,
        target=effect.target,
        stat=effect.stat,
        value_pct=value,
        start_turn=turn,
        end_turn=turn + months,
    )
    return with_modifier(es, modifier)


def expire(es: EventsState, turn: int) -> tuple[EventsState, tuple[Modifier, ...]]:
    """At month end: modifiers whose last month was this one leave the state. Returns the
    events state and the expired modifiers."""
    done = tuple(m for m in es.modifiers if m.end_turn <= turn + 1)
    if not done:
        return es, ()
    gone = {m.id for m in done}
    kept = tuple(m for m in es.modifiers if m.id not in gone)
    return replace(es, modifiers=kept), done
