"""Frozen event records (TST formulas.md 16, 23; TST ADR-0005, ADR-0012).

Lifted from PT `ptk/sim/events/models.py` (ported from TST's), with general names. Field
order and values are part of every consumer's state digest, so they never change; only the
names are general (SC-0014):

- `entity_id`: the entity an event, storyline, queued event or modifier belongs to;
- the *subject slots* every event-shaped record carries, in this order: `person_ids` (the
  people it is about; a pair is two), `unit_id` (an org unit), `party_id` (an outside party
  the entity deals with), `project_id` (a piece of work the entity runs), `area` (a line of
  business or a region);
- an effect's `target` is a string whose kinds the game declares (`TargetScheme`).

Phase 12 of turn T queues next month's events as `GameEvent`s with status "pending" and
returns an `EventRequest` for each. After the turn commits, the game's event service writes
the words and the validated choices (status "open"); the player answers during month T + 1,
or Continue answers minor and major ones with their first choice. A written critical event
blocks Continue until it is answered.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final, Literal

PCT = 100  # tunable-exempt: percent

type Severity = Literal["minor", "major", "critical"]
SEVERITIES: Final = ("minor", "major", "critical")
type EventStatus = Literal["pending", "open", "answered", "auto"]
type StorylineStatus = Literal["active", "ended"]
type Tone = Literal["grounded", "light"]
type TextKind = str  # the game's read-only text kinds


@dataclass(frozen=True, slots=True)
class Effect:
    """One validated effect. `target` is a target string ("person:<id>", "pair:<a>-<b>",
    "unit:<id>", the game's entity, party or project kind with its id, an id-less word, or ""
    for a follow-up). A `modifier` also names its `stat` and how many `months` it runs; its
    value is percent. (Not `simcore.interfaces.Effect`, the case and proposal effect.)"""

    type: str
    target: str
    value: float = 0.0
    stat: str = ""
    months: int = 0


@dataclass(frozen=True, slots=True)
class Modifier:
    """A running effect of an event choice (TST 23.2): `stat` of `target` x (1 + value_pct /
    100) every month from `start_turn` until `end_turn` (exclusive), then it expires."""

    id: int
    entity_id: int
    event_id: int | None
    target: str  # a person, unit or entity target string
    stat: str
    value_pct: float
    start_turn: int
    end_turn: int

    def active(self, turn: int) -> bool:
        return self.start_turn <= turn < self.end_turn

    @property
    def factor(self) -> float:
        return 1 + self.value_pct / PCT


@dataclass(frozen=True, slots=True)
class EventChoice:
    key: str
    label: str
    effects: tuple[Effect, ...] = ()
    do_nothing: bool = False  # an explicit "Do nothing" choice (TST 23.2)


@dataclass(frozen=True, slots=True)
class GameEvent:
    id: int
    entity_id: int
    turn: int  # the month it is shown in (queued in phase 12 of turn - 1)
    template_id: str
    category: str
    severity: Severity
    trigger: str
    strength: float
    person_ids: tuple[int, ...] = ()  # the trigger's people (a pair: two)
    unit_id: int | None = None
    party_id: int | None = None
    project_id: int | None = None
    area: str | None = None
    months: int | None = None
    amount_cents: int | None = None  # a sum the trigger names
    cash_base_cents: int = 0  # the base money effects are capped against, when queued
    tone: Tone = "grounded"
    storyline_id: int | None = None
    status: EventStatus = "pending"
    title: str = ""
    body: str = ""
    choices: tuple[EventChoice, ...] = ()
    chosen: str | None = None
    resolved_turn: int | None = None
    source: str = ""  # who wrote the words: claude, template or mock

    @property
    def is_open(self) -> bool:
        return self.status in ("pending", "open")

    def choice(self, key: str) -> EventChoice | None:
        return next((c for c in self.choices if c.key == key), None)


@dataclass(frozen=True, slots=True)
class Storyline:
    """A multi-month thread of template steps (TST 16.6)."""

    id: int
    entity_id: int
    key: str  # the template storyline key
    title: str
    step: int  # the last step queued
    started_turn: int
    summary: str
    person_ids: tuple[int, ...] = ()
    unit_id: int | None = None
    party_id: int | None = None
    project_id: int | None = None
    area: str | None = None
    next_turn: int | None = None  # the month the next step is shown in
    next_template: str | None = None
    status: StorylineStatus = "active"
    ended_turn: int | None = None


@dataclass(frozen=True, slots=True)
class QueuedEvent:
    """A follow-up of a critical event (TST 16.3), or an event the game's engine queues by
    template id (`simcore.events.director.queue_event`)."""

    id: int
    entity_id: int
    template_id: str
    due_turn: int  # the month it is shown in
    source_event_id: int | None  # None: queued by the engine
    person_ids: tuple[int, ...] = ()
    unit_id: int | None = None
    party_id: int | None = None
    project_id: int | None = None
    area: str | None = None
    done: bool = False


@dataclass(frozen=True, slots=True)
class ColleaguePair:
    """Two colleagues who work together, `a < b` (TST 16.7's relationship). `value` is the true
    relationship (-100 to 100); the player sees only a label."""

    a: int
    b: int
    value: float
    start: float
    since_turn: int

    @property
    def key(self) -> tuple[int, int]:
        return (self.a, self.b)


@dataclass(frozen=True, slots=True)
class TextRequest:
    """Read-only LLM text (TST 16.8) of a kind the game names. `ref_id` is what the text is
    about, if anything (a project, a party, a person: the kind says which)."""

    kind: TextKind
    entity_id: int
    turn: int
    ref_id: int | None = None


@dataclass(frozen=True, slots=True)
class EventRequest:
    """What phase 12 asks the game's event service to write (TST ADR-0012). The service reads
    the stored event and the state for everything else; `targets` is the eligible list."""

    event_id: int
    entity_id: int
    turn: int
    template_id: str
    severity: Severity
    tone: Tone
    targets: tuple[str, ...]
    storyline_id: int | None = None


@dataclass(frozen=True, slots=True)
class EventsState:
    """Every events table (sorted by id; colleague pairs by (a, b)). Records are never dropped
    except expired modifiers and colleague pairs whose people left."""

    events: tuple[GameEvent, ...] = ()
    storylines: tuple[Storyline, ...] = ()
    queued: tuple[QueuedEvent, ...] = ()
    modifiers: tuple[Modifier, ...] = ()
    colleagues: tuple[ColleaguePair, ...] = ()
    next_event_id: int = 1
    next_storyline_id: int = 1
    next_queued_id: int = 1
    next_modifier_id: int = 1

    def event(self, event_id: int) -> GameEvent | None:
        return next((e for e in self.events if e.id == event_id), None)

    def storyline(self, storyline_id: int) -> Storyline | None:
        return next((s for s in self.storylines if s.id == storyline_id), None)

    def open_events(self, entity_id: int) -> tuple[GameEvent, ...]:
        return tuple(e for e in self.events if e.entity_id == entity_id and e.is_open)

    def pair(self, a: int, b: int) -> ColleaguePair | None:
        x, y = (a, b) if a < b else (b, a)
        return next((p for p in self.colleagues if p.a == x and p.b == y), None)


EMPTY_EVENTS: Final = EventsState()


# --- Upserts (return new EventsState; tuples stay sorted) -------------------------------------


def with_event(es: EventsState, event: GameEvent) -> EventsState:
    rest = [e for e in es.events if e.id != event.id]
    return replace(
        es,
        events=tuple(sorted([*rest, event], key=lambda e: e.id)),
        next_event_id=max(es.next_event_id, event.id + 1),
    )


def with_storyline(es: EventsState, story: Storyline) -> EventsState:
    rest = [s for s in es.storylines if s.id != story.id]
    return replace(
        es,
        storylines=tuple(sorted([*rest, story], key=lambda s: s.id)),
        next_storyline_id=max(es.next_storyline_id, story.id + 1),
    )


def with_queued(es: EventsState, queued: QueuedEvent) -> EventsState:
    rest = [q for q in es.queued if q.id != queued.id]
    return replace(
        es,
        queued=tuple(sorted([*rest, queued], key=lambda q: q.id)),
        next_queued_id=max(es.next_queued_id, queued.id + 1),
    )


def with_modifier(es: EventsState, modifier: Modifier) -> EventsState:
    rest = [m for m in es.modifiers if m.id != modifier.id]
    return replace(
        es,
        modifiers=tuple(sorted([*rest, modifier], key=lambda m: m.id)),
        next_modifier_id=max(es.next_modifier_id, modifier.id + 1),
    )


def with_pairs(es: EventsState, pairs: tuple[ColleaguePair, ...]) -> EventsState:
    return replace(es, colleagues=tuple(sorted(pairs, key=lambda p: p.key)))
