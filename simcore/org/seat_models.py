"""Frozen models for seats, authority, pitches and seat decisions (TST formulas.md 18, 24, 27;
0.4).

Lifted from PT `ptk/sim/firmorg/seat_models.py` (ported from TST's), with general names: an
entity's seat has a slot (0 for a single seat; a unit id or a committee member's slot, as the
game's seat data says); a pitch's kind is the game's; an entity's committee mode (elected or
appointed) is an entity record. Everything is one `LeadershipState` sub-state. Field order
is part of every consumer's state digest, so it never changes.

The helpers at the end return a new `LeadershipState` with one record put in its place, each
tuple kept sorted as documented.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final, Literal

type PitchStatus = Literal["pending", "approved", "declined", "lapsed", "failed"]
type PitchOutcome = Literal["hit", "miss"]
SINGLE_SLOT: Final = 0


@dataclass(frozen=True, slots=True)
class SeatHolder:
    entity_id: int
    seat: str  # the game's seat key
    slot: int  # 0: the seat; else the slot the seat data defines
    person_id: int
    appointed_turn: int


@dataclass(frozen=True, slots=True)
class SeatAuthority:
    """The player's grant (TST 24.1): whether the holder acts, and the guardrails set."""

    entity_id: int
    seat: str
    slot: int
    enabled: bool
    guardrails: tuple[tuple[str, int], ...] = ()  # (key, value), by key; missing = default

    def value(self, key: str, default: int) -> int:
        return next((v for k, v in self.guardrails if k == key), default)


@dataclass(frozen=True, slots=True)
class SeatDecision:
    """One thing a holder did under authority (TST 24.2), with whether it was a mistake.
    The mistake flag is engine-only: a view shows what was done, never the flag."""

    turn: int
    entity_id: int
    seat: str
    slot: int
    person_id: int
    action: str  # the action kind taken
    text: str
    mistake: bool = False


@dataclass(frozen=True, slots=True)
class Pitch:
    """A big move a holder proposes (TST 27.1). Cases are integers in the kind's unit (the
    game's: cents, people, bp ...), from displayed knowledge only."""

    id: int
    entity_id: int
    seat: str
    slot: int
    person_id: int
    kind: str  # the game's pitch kind
    title: str
    why: str
    made_turn: int
    cost_cents: int
    low: int
    central: int
    high: int
    params: tuple[tuple[str, int], ...] = ()  # (key, value), by key: what approval does
    status: PitchStatus = "pending"
    resolved_turn: int | None = None
    baseline: int = 0  # what follow-through measures from (the kind's unit)
    outcome: PitchOutcome | None = None
    outcome_turn: int | None = None
    measured: int | None = None

    def param(self, key: str, default: int = 0) -> int:
        return next((v for k, v in self.params if k == key), default)

    def with_param(self, key: str, value: int) -> Pitch:
        """The pitch with one param set (params stay sorted by key)."""
        return replace(self, params=tuple(sorted({**dict(self.params), key: value}.items())))


@dataclass(frozen=True, slots=True)
class EntityLeadership:
    """An entity's committee mode (PT spec 9.2): `committee_elected` None = the game's
    default; a proposed term waits for the game's vote."""

    entity_id: int
    committee_elected: bool | None = None
    committee_proposed: bool | None = None
    last_meeting_turn: int | None = None


@dataclass(frozen=True, slots=True)
class LeadershipState:
    holders: tuple[SeatHolder, ...] = ()  # sorted by (entity_id, seat, slot)
    authorities: tuple[SeatAuthority, ...] = ()  # sorted by (entity_id, seat, slot)
    decisions: tuple[SeatDecision, ...] = ()  # in the order taken; the last months' only
    pitches: tuple[Pitch, ...] = ()  # sorted by id
    entities: tuple[EntityLeadership, ...] = ()  # sorted by entity id
    next_pitch_id: int = 1

    def holder(self, entity_id: int, seat: str, slot: int = SINGLE_SLOT) -> SeatHolder | None:
        for h in self.holders:
            if h.entity_id == entity_id and h.seat == seat and h.slot == slot:
                return h
        return None

    def authority(self, entity_id: int, seat: str, slot: int = SINGLE_SLOT) -> SeatAuthority | None:
        for a in self.authorities:
            if a.entity_id == entity_id and a.seat == seat and a.slot == slot:
                return a
        return None

    def entity(self, entity_id: int) -> EntityLeadership:
        return next(
            (f for f in self.entities if f.entity_id == entity_id), EntityLeadership(entity_id)
        )

    def pitch(self, pitch_id: int) -> Pitch | None:
        return next((p for p in self.pitches if p.id == pitch_id), None)

    def seats_of(self, person_id: int) -> tuple[SeatHolder, ...]:
        return tuple(h for h in self.holders if h.person_id == person_id)


EMPTY_LEADERSHIP: Final = LeadershipState()


# --- Putting one record in place --------------------------------------------------------------


def put_holder(
    ls: LeadershipState, entity_id: int, seat: str, slot: int, person_id: int | None, turn: int
) -> LeadershipState:
    """Seat `person_id` (appointed in `turn`), or vacate the seat when it is None."""
    rest = [
        h
        for h in ls.holders
        if not (h.entity_id == entity_id and h.seat == seat and h.slot == slot)
    ]
    if person_id is not None:
        rest.append(SeatHolder(entity_id, seat, slot, person_id, turn))
    holders = tuple(sorted(rest, key=lambda h: (h.entity_id, h.seat, h.slot)))
    return replace(ls, holders=holders)


def put_authority(ls: LeadershipState, authority: SeatAuthority) -> LeadershipState:
    key = (authority.entity_id, authority.seat, authority.slot)
    rest = [a for a in ls.authorities if (a.entity_id, a.seat, a.slot) != key]
    merged = sorted([*rest, authority], key=lambda a: (a.entity_id, a.seat, a.slot))
    return replace(ls, authorities=tuple(merged))


def put_entity_record(ls: LeadershipState, record: EntityLeadership) -> LeadershipState:
    rest = [f for f in ls.entities if f.entity_id != record.entity_id]
    merged = sorted([*rest, record], key=lambda f: f.entity_id)
    return replace(ls, entities=tuple(merged))


def with_pitch(ls: LeadershipState, pitch: Pitch) -> LeadershipState:
    """Put the pitch in place by id; `next_pitch_id` stays past every id."""
    rest = [p for p in ls.pitches if p.id != pitch.id]
    merged = tuple(sorted([*rest, pitch], key=lambda p: p.id))
    return replace(ls, pitches=merged, next_pitch_id=max(ls.next_pitch_id, pitch.id + 1))


def keep_decisions(
    ls: LeadershipState, turn: int, new: tuple[SeatDecision, ...], keep_turns: int
) -> LeadershipState:
    """Keep the last `keep_turns` turns' decisions and add this turn's. The same object comes
    back when nothing changes."""
    keep_from = turn - keep_turns + 1
    kept = tuple(d for d in ls.decisions if d.turn >= keep_from)
    if not new and kept == ls.decisions:
        return ls
    return replace(ls, decisions=kept + new)
