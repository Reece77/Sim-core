"""The people phase (PT's turn phase 8): strain, growth and familiarity, level steps, reveals.

Lifted from PT `ptk/sim/people/phase.py`, unchanged in behaviour. People are processed in
ascending id order. Each person on an entity's books (active or notice) takes, in order:
growth and familiarity from their month of work, strain and burnout, the yearly level step
(PT's September class year, PT ADR PT-0006 1), then one `employed_month` of reveal for the
entity that employs them, with the entity's best true judgment of talent as scout (TST
formulas.md 4). A person with no `WorkMonth` worked no hours that month. Growth is multiplied
by a mentoring term (TST 13.5's `M_growth`), passed in by person id (1 for anyone not listed);
a month's strain gain is scaled by the game's `strain_factor` (PT's event modifiers).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Final, Protocol

from simcore.kernel.calendar import YearMonth, turn_to_ym
from simcore.kernel.fastcopy import replace
from simcore.kernel.rng import RngFactory
from simcore.people.config import PeopleConfig, PeopleData
from simcore.people.growth import grow_person
from simcore.people.models import Employment, Person, RevealState, WorkMonth
from simcore.people.reveal import apply_knowledge_action
from simcore.people.strain import strain_month

EMPLOYED_ACTION: Final = "employed_month"
STRAIN_GAIN: Final = "strain_gain"  # the event-modifier stat that scales strain gains


class PeopleHolder(Protocol):
    """A game state holding sim-core's people tuples (each sorted as documented)."""

    @property
    def turn(self) -> int: ...
    @property
    def people(self) -> tuple[Person, ...]: ...
    @property
    def employments(self) -> tuple[Employment, ...]: ...
    @property
    def reveals(self) -> tuple[RevealState, ...]: ...


def advance_class_year(
    person: Person, turn: int, start: YearMonth, balance: PeopleConfig
) -> Person:
    """A level with a `next_level` steps up once a year, in the step month."""
    if turn_to_ym(turn, start)[1] != balance.people.class_year_month:
        return person
    nxt = balance.people.levels[person.level].next_level
    return person if nxt is None else replace(person, level=nxt)


def people_month[S: PeopleHolder](
    state: S,
    start: YearMonth,
    rng: RngFactory,
    data: PeopleData,
    balance: PeopleConfig,
    work: Mapping[int, WorkMonth],
    mentoring: Mapping[int, float] | None = None,
    *,
    strain_factor: Callable[[int], float] = lambda _pid: 1.0,
) -> S:
    turn = state.turn
    employer = {e.person_id: e.entity_id for e in state.employments if e.counts_as_staff}
    # A yearly intake joins in its start month; it does not also step up on its first day.
    joined = {e.person_id for e in state.employments if e.start_turn == turn and turn > 0}
    updated: dict[int, Person] = {}
    for person in state.people:  # sorted by id
        if person.id not in employer:
            continue
        month = work.get(person.id, WorkMonth(person_id=person.id))
        m_growth = 1.0 if mentoring is None else mentoring.get(person.id, 1.0)
        p = grow_person(person, turn, rng, data, balance, month, m_growth)
        p = strain_month(p, turn, month, balance, strain_factor(p.id))
        updated[p.id] = p if p.id in joined else advance_class_year(p, turn, start, balance)
    people = tuple(updated.get(p.id, p) for p in state.people)

    scouts: dict[int, float] = {}
    for p in people:
        if p.id in employer:
            entity = employer[p.id]
            scouts[entity] = max(scouts.get(entity, 0.0), p.skills["judgment_of_talent"])
    skill_keys = frozenset(data.skill_keys)

    def known(rv: RevealState) -> RevealState:
        if employer.get(rv.person_id) != rv.observer_id:
            return rv
        return apply_knowledge_action(
            rv,
            EMPLOYED_ACTION,
            scouts[rv.observer_id],
            balance,
            turn=turn,
            skill_keys=skill_keys,
        )

    return replace(state, people=people, reveals=tuple(known(rv) for rv in state.reveals))
