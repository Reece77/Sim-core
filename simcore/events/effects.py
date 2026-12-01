"""Applying an event's choice (TST formulas.md 16.3; TST ADR-0005, ADR-0014): the engine
disposes. Every effect was validated and clamped when the event was written; here it is
clamped again against the stored severity and cash base, a refused one (content rules) is
skipped, and each goes to the handler the game registered for its type. Handlers skip
anything whose target is gone (someone left, a pair ended, a project closed).

Lifted from PT `ptk/sim/events/effects.py` (ported from TST's); changed: effect types are the
game's (`EffectHandlers`), and the core runs its own two: `follow_up` (queue the template's
follow-up for next month with the event's subject) and `modifier` (start a modifier). The
events state is read from and written to the game's state through an `EventsHost`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Protocol

from simcore.events.catalog import FOLLOW_UP, MODIFIER, EventCatalog, TargetScheme, parse_target
from simcore.events.config import CapTerms
from simcore.events.content import ALLOW_ALL, BoundContent
from simcore.events.formulas import clamp_effect
from simcore.events.models import (
    Effect,
    EventChoice,
    EventsState,
    GameEvent,
    QueuedEvent,
    with_event,
    with_queued,
    with_storyline,
)
from simcore.events.modifiers import start_modifier
from simcore.events.templates import EventTemplate
from simcore.kernel.errors import (
    CriticalEventOpenError,
    EventActionError,
    RegistryError,
    UnknownEventError,
)


class EventsHost[S](Protocol):
    """How the core reads and writes the events state on a game's state."""

    def events_of(self, state: S) -> EventsState: ...

    def with_events(self, state: S, events: EventsState) -> S: ...


@dataclass(frozen=True, slots=True)
class Applied[S, E, L]:
    """A handler's result: the new state, ledger entries and log items it adds."""

    state: S
    entries: tuple[E, ...] = ()
    log: tuple[L, ...] = ()


type EffectHandler[S, E, L] = Callable[
    [S, GameEvent, Effect, str, tuple[int, ...], float], Applied[S, E, L]
]
"""(state, event, effect, target kind, target ids, clamped value) -> Applied."""


class EffectHandlers[S, E, L]:
    """A game's effect types and their handlers. `follow_up` and `modifier` are the core's
    and cannot be registered; an effect of a type with no handler is skipped."""

    RESERVED = (FOLLOW_UP, MODIFIER)

    def __init__(self) -> None:
        self._handlers: dict[str, EffectHandler[S, E, L]] = {}

    def register(self, name: str, handler: EffectHandler[S, E, L]) -> None:
        if name in self.RESERVED:
            raise RegistryError(f"effect {name!r} is the core's")
        if name in self._handlers:
            raise RegistryError(f"effect {name!r} is already registered")
        self._handlers[name] = handler

    def get(self, name: str) -> EffectHandler[S, E, L] | None:
        return self._handlers.get(name)

    @property
    def names(self) -> Mapping[str, EffectHandler[S, E, L]]:
        return MappingProxyType(self._handlers)


@dataclass(frozen=True, slots=True)
class Resolver[S, E, L]:
    """Everything applying a choice needs besides the state: the host, the handlers, the
    catalog and target words, the caps, and the templates (for a follow-up's template)."""

    host: EventsHost[S]
    handlers: EffectHandlers[S, E, L]
    catalog: EventCatalog
    scheme: TargetScheme
    caps: CapTerms
    template: Callable[[str], EventTemplate]

    def apply_choice(
        self,
        state: S,
        event: GameEvent,
        key: str,
        turn: int,
        *,
        auto: bool,
        content: BoundContent = ALLOW_ALL,
    ) -> tuple[S, tuple[E, ...], tuple[L, ...]]:
        """Apply one choice of an open event in month `turn` and close it. An event whose
        words were never written (no choices) closes with nothing applied."""
        choice: EventChoice | None = event.choice(key)
        entries: list[E] = []
        logs: list[L] = []
        eid = event.entity_id
        for effect in choice.effects if choice else ():
            kind, ids = parse_target(effect.target)
            value = clamp_effect(
                self.catalog,
                effect.type,
                effect.value,
                event.severity,
                self.caps,
                event.cash_base_cents,
            )
            if content.refuse_effect(effect.type, effect.target) is not None:
                continue  # the draft check refuses these; a hand-edited save cannot
            if effect.type == FOLLOW_UP:
                template = self.template(event.template_id)
                if template.follow_up:
                    es = self.host.events_of(state)
                    queued = QueuedEvent(
                        id=es.next_queued_id,
                        entity_id=eid,
                        template_id=template.follow_up,
                        due_turn=turn + 1,
                        source_event_id=event.id,
                        person_ids=event.person_ids,
                        unit_id=event.unit_id,
                        party_id=event.party_id,
                        project_id=event.project_id,
                        area=event.area,
                    )
                    state = self.host.with_events(state, with_queued(es, queued))
                continue
            if effect.type == MODIFIER:
                es = start_modifier(
                    self.host.events_of(state),
                    eid,
                    event.id,
                    effect,
                    event.severity,
                    turn,
                    catalog=self.catalog,
                    scheme=self.scheme,
                    caps=self.caps,
                )
                state = self.host.with_events(state, es)
                continue
            handler = self.handlers.get(effect.type)
            if handler is None:
                continue
            out = handler(state, event, effect, kind, ids, value)
            state = out.state
            entries += out.entries
            logs += out.log
        es = with_event(
            self.host.events_of(state),
            replace(
                event,
                status="auto" if auto else "answered",
                chosen=key if choice else None,
                resolved_turn=turn,
            ),
        )
        if event.storyline_id is not None:
            story = es.storyline(event.storyline_id)
            if story is not None and story.status == "active" and story.next_template is None:
                es = with_storyline(es, replace(story, status="ended", ended_turn=turn))
        return self.host.with_events(state, es), tuple(entries), tuple(logs)

    def auto_resolve(
        self,
        state: S,
        entity_id: int,
        turn: int,
        *,
        critical: bool = False,
        content: BoundContent = ALLOW_ALL,
    ) -> tuple[S, tuple[E, ...], tuple[L, ...]]:
        """Phase 1: the entity's unanswered minor and major events resolve to their first
        choice at Continue (TST 16.3). A written critical event is left open unless
        `critical` (scripts answer it with its first choice too); an event whose words were
        never written closes with nothing applied."""
        entries: list[E] = []
        logs: list[L] = []
        for event in self.host.events_of(state).open_events(entity_id):
            if event.severity == "critical" and event.status == "open" and not critical:
                continue
            first = event.choices[0].key if event.choices else "A"
            state, posted, logged = self.apply_choice(
                state, event, first, turn, auto=True, content=content
            )
            entries += posted
            logs += logged
        return state, tuple(entries), tuple(logs)

    def choose(
        self,
        state: S,
        entity_id: int,
        event_id: int,
        key: str,
        turn: int,
        *,
        content: BoundContent = ALLOW_ALL,
    ) -> tuple[S, tuple[E, ...], tuple[L, ...]]:
        """The player answers an open, written event (an immediate action, TST ADR-0014)."""
        event = self.host.events_of(state).event(event_id)
        if event is None or event.entity_id != entity_id:
            raise UnknownEventError(f"no event {event_id}")
        if event.status != "open":
            raise EventActionError(f"event {event_id} is not waiting for an answer")
        if event.choice(key) is None:
            raise EventActionError(f"event {event_id} has no choice {key!r}")
        return self.apply_choice(state, event, key, turn, auto=False, content=content)


def critical_open(es: EventsState, entity_id: int) -> tuple[GameEvent, ...]:
    """The entity's written critical events still to answer: Continue is refused until they
    are answered (TST ADR-0006)."""
    return tuple(
        e for e in es.open_events(entity_id) if e.severity == "critical" and e.status == "open"
    )


def check_continue(es: EventsState, entity_id: int) -> None:
    """Refuse Continue while a written critical event waits."""
    waiting = critical_open(es, entity_id)
    if waiting:
        first = waiting[0]
        raise CriticalEventOpenError(
            f"answer {first.title or first.template_id!r} before you continue", first.id
        )
