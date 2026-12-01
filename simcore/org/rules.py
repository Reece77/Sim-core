"""Reporting lines and the org terms of morale and growth (TST formulas.md 13.1-13.5; 0.4).

Lifted from PT `ptk/sim/firmorg/rules.py` (ported from TST's): an entity's reporting lines
from its staff, its root leader (who leads the entity root and reports to nobody) and its
units; each person's supervisor is their unit's leader, and leaders and members of leaderless
units look one level up (13.1). `supervisor_terms` gives the supervisor's span, quality, morale
term and mentoring multiplier (13.2-13.5) from TRUE skills. Everything is derived; nothing is
stored. A game may memoise views on its own immutable inputs.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Final, Protocol

from simcore.org.formulas import (
    OrgTerms,
    growth_multiplier,
    manager_morale_term,
    manager_quality,
    span_factor,
    span_limit,
)
from simcore.org.models import OrgState, OrgUnit

LEADERSHIP: Final = "leadership"
COMMUNICATION: Final = "communication"
MENTORING: Final = "mentoring"
MENTOR_TAG: Final = "mentor"


@dataclass(frozen=True, slots=True)
class OrgView:
    """One entity's reporting lines. Unit id None is the entity root."""

    entity_id: int
    root_leader_id: int | None
    units: Mapping[int, OrgUnit]  # active units by id
    unit_of: Mapping[int, int | None]  # staff person id -> unit id
    members: Mapping[int | None, tuple[int, ...]]  # unit id -> member ids, ascending
    manager_of: Mapping[int, int | None]  # staff person id -> supervisor id (None: the root's)
    reports: Mapping[int, tuple[int, ...]]  # supervisor id -> direct report ids, ascending

    def unit_chain(self, unit_id: int | None) -> tuple[int, ...]:
        """The unit and its ancestors, innermost first (the root is not listed)."""
        chain: list[int] = []
        while unit_id is not None and unit_id in self.units and unit_id not in chain:
            chain.append(unit_id)
            unit_id = self.units[unit_id].parent_id
        return tuple(chain)

    def leader_of(self, unit_id: int | None) -> int | None:
        """The unit's leader; the root's is the root leader (13.1)."""
        if unit_id is None:
            return self.root_leader_id
        return self.units[unit_id].leader_id


def build_org_view(
    org: OrgState, entity_id: int, staff: Iterable[int], root_leader_id: int | None
) -> OrgView:
    """The view from the entity's staff (ascending ids), its root leader and the org."""
    staff = tuple(staff)
    units = {u.id: u for u in org.entity_units(entity_id)}
    placed = {m.person_id: m.unit_id for m in org.members}
    unit_of: dict[int, int | None] = {}
    members: dict[int | None, list[int]] = defaultdict(list)
    for pid in staff:
        unit = placed.get(pid)
        unit = unit if unit in units and pid != root_leader_id else None
        unit_of[pid] = unit
        members[unit].append(pid)
    on_staff = set(unit_of)
    manager_of: dict[int, int | None] = {}
    reports: dict[int, list[int]] = defaultdict(list)
    for pid in staff:
        manager = _resolve_manager(pid, unit_of, units, root_leader_id, on_staff)
        manager_of[pid] = manager
        if manager is not None:
            reports[manager].append(pid)
    return OrgView(
        entity_id=entity_id,
        root_leader_id=root_leader_id,
        units=units,
        unit_of=unit_of,
        members={k: tuple(v) for k, v in members.items()},
        manager_of=manager_of,
        reports={k: tuple(v) for k, v in reports.items()},
    )


def _resolve_manager(
    person_id: int,
    unit_of: Mapping[int, int | None],
    units: Mapping[int, OrgUnit],
    root_leader_id: int | None,
    on_staff: set[int],
) -> int | None:
    if person_id == root_leader_id:
        return None
    unit_id = unit_of[person_id]
    seen: set[int] = set()
    while unit_id is not None and unit_id not in seen:
        seen.add(unit_id)
        unit = units[unit_id]
        leader = unit.leader_id
        if leader is not None and leader != person_id and leader in on_staff:
            return leader
        unit_id = unit.parent_id if unit.parent_id in units else None
    return root_leader_id


# --- Terms for one person ---------------------------------------------------------------------


class SkillLookup(Protocol):
    """A person's TRUE skills by key."""

    def __getitem__(self, key: str, /) -> float: ...


@dataclass(frozen=True, slots=True)
class ManagerTerms:
    manager_id: int | None  # the supervisor
    reports: int  # the supervisor's direct reports
    span_limit: int
    span: float  # S
    quality: float  # Q
    morale: float  # W_mgr
    growth: float  # M_growth


NO_MANAGER: Final = ManagerTerms(None, 0, 0, 1.0, 0.0, 0.0, 1.0)


def supervisor_terms(
    view: OrgView,
    person_id: int,
    skills: Callable[[int], SkillLookup],
    mentor_teammate: Callable[[int], bool],
    terms: OrgTerms,
    keys: tuple[str, str, str] = (LEADERSHIP, COMMUNICATION, MENTORING),
) -> ManagerTerms:
    """W_mgr and M_growth from the person's supervisor's TRUE skills (`skills(manager id)`)
    (13.3-13.5); `keys` are the game's leadership, communication and mentoring skills. The
    root leader has no supervisor: both terms are neutral (0 and 1)."""
    manager_id = view.manager_of.get(person_id)
    if manager_id is None:
        return NO_MANAGER
    s_of = skills(manager_id)
    lead_key, talk_key, mentor_key = keys
    n = len(view.reports.get(manager_id, ()))
    leadership = s_of[lead_key]
    s = span_factor(leadership, n, terms)
    q = manager_quality(leadership, s_of[talk_key], s_of[mentor_key], s)
    return ManagerTerms(
        manager_id=manager_id,
        reports=n,
        span_limit=span_limit(leadership, terms),
        span=s,
        quality=q,
        morale=manager_morale_term(q, terms),
        growth=growth_multiplier(s_of[mentor_key], s, mentor_teammate(person_id), terms),
    )


def teammates(view: OrgView, person_id: int) -> tuple[int, ...]:
    """The other members of the person's unit."""
    unit = view.unit_of.get(person_id)
    return tuple(p for p in view.members.get(unit, ()) if p != person_id)


def mentor_counts(view: OrgView, tagged: set[int]) -> dict[int | None, int]:
    """Members truly tagged `mentor` (`tagged`), by unit; units with none are left out."""
    counts: dict[int | None, int] = {}
    for unit, members in view.members.items():
        n = sum(1 for pid in members if pid in tagged)
        if n:
            counts[unit] = n
    return counts


def unit_has_mentor(
    view: OrgView, person_id: int, counts: Mapping[int | None, int], is_mentor: bool
) -> bool:
    """Another member of the unit truly has the `mentor` tag, noticed or not (13.5).
    `is_mentor`: the person has it themselves."""
    unit = view.unit_of.get(person_id)
    n = counts.get(unit, 0)
    if n and is_mentor and person_id in view.members.get(unit, ()):
        n -= 1
    return n > 0
