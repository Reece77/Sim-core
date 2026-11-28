"""Frozen org models (TST formulas.md 13): units in a tree with leaders, memberships, hiring
plans run by delegates, per-person org facts and one-off morale nudges.

Lifted from PT `ptk/sim/org/models.py` (ported from TST's), with general names: a unit
belongs to an entity and may cover an area; its kind is the game's (PT has two); a plan's
channel is the game's hiring channel. Field order is part of every
consumer's state digest, so it never changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

type UnitKind = str  # the game's unit kinds
type UnitStatus = Literal["active", "dissolved"]
type PlanChannel = str  # the game's channels, or its "any"
type PlanFocus = Literal["current", "potential"]  # TST 13.10: best now, or spot potential
type PlanStatus = Literal["active", "paused", "filled", "closed"]


@dataclass(frozen=True, slots=True)
class OrgUnit:
    id: int
    entity_id: int
    kind: UnitKind
    name: str
    parent_id: int | None  # None = the entity's root
    leader_id: int | None  # a member of this unit, or None
    created_turn: int
    area: str | None = None  # the area a unit kind covers (the game's areas key)
    status: UnitStatus = "active"
    dissolved_turn: int | None = None


@dataclass(frozen=True, slots=True)
class Membership:
    """A person's unit; people without one belong to the entity's root."""

    person_id: int
    unit_id: int


@dataclass(frozen=True, slots=True)
class PlanActivity:
    """What a plan's delegate did in one turn (for the plan list and the inbox summary)."""

    turn: int
    searches: int = 0
    interviews: int = 0
    scouted: int = 0
    offers: int = 0

    @property
    def acted(self) -> bool:
        return bool(self.searches or self.interviews or self.scouted or self.offers)


@dataclass(frozen=True, slots=True)
class HiringPlan:
    id: int
    entity_id: int
    owner_id: int  # the delegate: a unit leader or a recruiting manager, never the founder
    unit_id: int | None  # where hires join; None = the entity's root
    role: str
    target: int  # hires wanted in total
    channel: PlanChannel
    ratio_bp: int  # offered salary as bp of the candidate's ask
    created_turn: int
    status: PlanStatus = "active"
    hired: int = 0  # accepted offers made under this plan
    closed_turn: int | None = None
    last_activity: PlanActivity | None = None
    focus: PlanFocus = "current"
    level: str | None = None  # search filter: only candidates at this level
    hires: tuple[int, ...] = ()  # person ids hired under the plan, ascending


@dataclass(frozen=True, slots=True)
class OrgPerson:
    """Org facts about one person: the turn of the last raise that earned the morale bonus
    (TST 13.8) and accelerated promotions (yearly steps skipped ahead of the step month). A
    delegate's own energy is hiring's."""

    person_id: int
    last_raise_turn: int | None = None
    accelerated_years: int = 0
    last_promoted_turn: int | None = None


@dataclass(frozen=True, slots=True)
class MoraleNudge:
    """A one-off morale change (TST 13.7, 13.8) recorded by an org action in `turn`. Morale
    applies it in that turn's people phase; the org clears it then."""

    person_id: int
    turn: int
    points: float
    reason: str


@dataclass(frozen=True, slots=True)
class OrgState:
    units: tuple[OrgUnit, ...] = ()  # every unit, dissolved included, sorted by id
    members: tuple[Membership, ...] = ()  # sorted by person id
    plans: tuple[HiringPlan, ...] = ()  # every plan, closed included, sorted by id
    people: tuple[OrgPerson, ...] = ()  # sorted by person id
    nudges: tuple[MoraleNudge, ...] = ()  # in the order recorded
    next_unit_id: int = 1
    next_plan_id: int = 1

    def unit(self, unit_id: int) -> OrgUnit | None:
        for unit in self.units:
            if unit.id == unit_id:
                return unit
        return None

    def plan(self, plan_id: int) -> HiringPlan | None:
        for plan in self.plans:
            if plan.id == plan_id:
                return plan
        return None

    def unit_of(self, person_id: int) -> int | None:
        for m in self.members:
            if m.person_id == person_id:
                return m.unit_id
        return None

    def person(self, person_id: int) -> OrgPerson:
        for p in self.people:
            if p.person_id == person_id:
                return p
        return OrgPerson(person_id=person_id)

    def entity_units(self, entity_id: int) -> tuple[OrgUnit, ...]:
        """The entity's active units, by id."""
        return tuple(u for u in self.units if u.entity_id == entity_id and u.status == "active")

    def entity_plans(self, entity_id: int) -> tuple[HiringPlan, ...]:
        """The entity's plans that are not closed, by id."""
        return tuple(p for p in self.plans if p.entity_id == entity_id and p.status != "closed")

    def led_unit(self, person_id: int) -> OrgUnit | None:
        for unit in self.units:
            if unit.status == "active" and unit.leader_id == person_id:
                return unit
        return None


EMPTY_ORG = OrgState()
