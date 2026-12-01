"""The org's state changes and the general rules of its actions (TST ADR-0014, formulas.md
13.1, 13.7, 13.8, 13.10; 0.4).

Lifted from PT `ptk/sim/firmorg/actions.py` (ported from TST's): everything that changes an
`OrgState` (a unit, a plan or a person's org facts put in place; a person placed in a unit; a
one-off morale nudge recorded), unit names, a unit's dissolution and change of leader with
their nudges, the raise's morale term, plans pausing when their owner no longer qualifies, and
a plan's hires. The action types, which unit kinds exist and where they may sit, who may own a
plan and what a promotion is are each game's; its handlers call these.

Every rule a change could break raises a `SimError` and changes nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Final, Protocol

from simcore.kernel.errors import OrgRuleError, UnknownPlanError, UnknownUnitError
from simcore.org.formulas import OrgTerms, is_raise_bonus
from simcore.org.models import HiringPlan, Membership, MoraleNudge, OrgPerson, OrgState, OrgUnit

UNIT_NAME_MAX: Final = 64  # tunable-exempt: a unit name's column width


def put_unit(org: OrgState, unit: OrgUnit) -> OrgState:
    units = (*tuple(u for u in org.units if u.id != unit.id), unit)
    return replace(org, units=tuple(sorted(units, key=lambda u: u.id)))


def put_plan(org: OrgState, plan: HiringPlan) -> OrgState:
    plans = (*tuple(p for p in org.plans if p.id != plan.id), plan)
    return replace(org, plans=tuple(sorted(plans, key=lambda p: p.id)))


def put_org_person(org: OrgState, person: OrgPerson) -> OrgState:
    people = (*tuple(p for p in org.people if p.person_id != person.person_id), person)
    return replace(org, people=tuple(sorted(people, key=lambda p: p.person_id)))


def place_member(org: OrgState, person_id: int, unit_id: int | None) -> OrgState:
    """Put a person in a unit (None: the entity root)."""
    members = tuple(m for m in org.members if m.person_id != person_id)
    if unit_id is not None:
        members = tuple(
            sorted((*members, Membership(person_id, unit_id)), key=lambda m: m.person_id)
        )
    return replace(org, members=members)


def add_nudge(org: OrgState, person_id: int, turn: int, points: float, reason: str) -> OrgState:
    """Record a one-off morale change (none for 0 points); morale applies it this turn."""
    if points == 0:
        return org
    item = MoraleNudge(person_id=person_id, turn=turn, points=points, reason=reason)
    return replace(org, nudges=(*org.nudges, item))


def new_unit(org: OrgState, unit: OrgUnit) -> OrgState:
    """Add a unit created with id `org.next_unit_id`."""
    return put_unit(replace(org, next_unit_id=unit.id + 1), unit)


def new_plan(org: OrgState, plan: HiringPlan) -> OrgState:
    """Add a plan created with id `org.next_plan_id`."""
    return put_plan(replace(org, next_plan_id=plan.id + 1), plan)


def find_active_unit(org: OrgState, entity_id: int, unit_id: int) -> OrgUnit:
    unit = org.unit(unit_id)
    if unit is None or unit.entity_id != entity_id or unit.status != "active":
        raise UnknownUnitError(f"no unit {unit_id}")
    return unit


def find_live_plan(org: OrgState, entity_id: int, plan_id: int) -> HiringPlan:
    plan = org.plan(plan_id)
    if plan is None or plan.entity_id != entity_id or plan.status == "closed":
        raise UnknownPlanError(f"no hiring plan {plan_id}")
    return plan


def members_of(org: OrgState, unit_id: int, on_staff: Callable[[int], bool]) -> tuple[int, ...]:
    """Staff in the unit, ascending (`on_staff`: still on some entity's books)."""
    return tuple(m.person_id for m in org.members if m.unit_id == unit_id and on_staff(m.person_id))


def clean_name(org: OrgState, entity_id: int, name: str, keep: int | None = None) -> str:
    """A unit name with whitespace collapsed, unique within the entity (case-insensitive)."""
    cleaned = " ".join(name.split())
    if not cleaned:
        raise OrgRuleError("a unit needs a name")
    if len(cleaned) > UNIT_NAME_MAX:
        raise OrgRuleError(f"a unit name may have at most {UNIT_NAME_MAX} characters")
    taken = {u.name.casefold() for u in org.entity_units(entity_id) if u.id != keep}
    if cleaned.casefold() in taken:
        raise OrgRuleError(f"there is already a unit named {cleaned!r}")
    return cleaned


type Nudge = Callable[[OrgState, int, float, str], OrgState]


class ReorgTerms(Protocol):
    """The one-off morale of a reorganisation (TST 13.7), as the game's balance holds it."""

    @property
    def dissolve_members(self) -> float: ...
    @property
    def replaced_leader(self) -> float: ...
    @property
    def new_leader_members(self) -> float: ...


def dissolved_org(
    org: OrgState,
    unit: OrgUnit,
    turn: int,
    members: tuple[int, ...],
    terms: ReorgTerms,
    nudge: Nudge,
) -> OrgState:
    """Members and child units move to the parent, each member nudged; plans for the unit
    move to the parent too (13.7)."""
    parent = unit.parent_id
    for pid in members:
        org = place_member(org, pid, parent)
        org = nudge(org, pid, terms.dissolve_members, "unit dissolved")
    for child in org.entity_units(unit.entity_id):
        if child.parent_id == unit.id:
            org = put_unit(org, replace(child, parent_id=parent))
    for plan in org.entity_plans(unit.entity_id):
        if plan.unit_id == unit.id:
            org = put_plan(org, replace(plan, unit_id=parent))
    dissolved = replace(unit, status="dissolved", dissolved_turn=turn, leader_id=None)
    return put_unit(org, dissolved)


def change_leader(
    org: OrgState,
    unit: OrgUnit,
    new: int | None,
    members: tuple[int, ...],
    terms: ReorgTerms,
    nudge: Nudge,
) -> OrgState:
    """Any change of leader: the leader who loses the post and each other member are nudged
    (13.7). The game checks who may lead first (`leader_rules`)."""
    old = unit.leader_id
    for pid in members:
        if pid == new:
            continue
        if pid == old:
            org = nudge(org, pid, terms.replaced_leader, "replaced as leader")
        else:
            org = nudge(org, pid, terms.new_leader_members, "new leader")
    return put_unit(org, replace(unit, leader_id=new))


def leader_rules(org: OrgState, unit: OrgUnit, new: int | None) -> None:
    """A leader is a member of the unit and leads at most one; removing needs a leader."""
    old = unit.leader_id
    if new is None:
        if old is None:
            raise OrgRuleError(f"{unit.name} has no leader to remove")
        return
    if new == old:
        raise OrgRuleError("they already lead this unit")
    if org.unit_of(new) != unit.id:
        raise OrgRuleError(f"a leader must be a member of the unit; move them to {unit.name}")
    if org.led_unit(new) is not None:
        raise OrgRuleError("a person leads at most one unit")


class RaiseTerms(OrgTerms, Protocol):
    """The raise's morale terms (13.8)."""

    @property
    def pay_cut_morale(self) -> float: ...
    @property
    def raise_cooldown_turns(self) -> int: ...
    @property
    def raise_morale(self) -> float: ...


def raise_morale_points(
    old_cents: int, new_cents: int, last_raise_turn: int | None, turn: int, terms: RaiseTerms
) -> float:
    """+raise_morale for a raise of at least the threshold (once per cooldown), the pay-cut
    morale for any cut, else 0 (13.8)."""
    if new_cents < old_cents:
        return terms.pay_cut_morale
    cooled = last_raise_turn is None or turn - last_raise_turn >= terms.raise_cooldown_turns
    if cooled and is_raise_bonus(old_cents, new_cents, terms):
        return terms.raise_morale
    return 0.0


def pause_plans_where(org: OrgState, qualified: Callable[[HiringPlan], bool]) -> OrgState:
    """Active and filled plans whose owner no longer qualifies (`qualified`) pause."""
    for plan in org.plans:
        if plan.status not in ("active", "filled"):
            continue
        if not qualified(plan):
            org = put_plan(org, replace(plan, status="paused"))
    return org


def close(org: OrgState, plan: HiringPlan, turn: int) -> OrgState:
    return put_plan(org, replace(plan, status="closed", closed_turn=turn))


def record_hire(plan: HiringPlan, person_id: int) -> HiringPlan:
    """A hire under the plan: counted once; an active plan that reaches its target fills."""
    if person_id in plan.hires:
        return plan
    hired = plan.hired + 1
    status = "filled" if hired >= plan.target and plan.status == "active" else plan.status
    return replace(plan, hired=hired, hires=tuple(sorted((*plan.hires, person_id))), status=status)
