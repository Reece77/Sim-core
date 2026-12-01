"""What a delegate sees of hiring (SC-0015): an entity's open searches, its open candidates
and the hires its offers won, as plain views.

Lifted from PT `ptk/sim/recruitment/hook.py` (PT-M19): the views carry what the entity can
see only. A delegate acts through the same bodies as the player (`simcore.hiring.actions`),
with the delegate as actor, so energy, the interview rule and the intake's season apply. The
requests a delegate sends, and its hook's protocol, stay each game's.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from simcore.hiring.context import HiringHolder


@dataclass(frozen=True, slots=True)
class SearchView:
    search_id: int
    entity_id: int
    role: str
    channel: str
    opened_turn: int
    plan_id: int | None


@dataclass(frozen=True, slots=True)
class CandidateView:
    """An open candidate as the entity sees it (rank candidates by the entity's revealed
    ranges, `simcore.people.reveal.revealed_range`)."""

    candidate_id: int  # person id
    search_id: int
    role: str
    level: str
    channel: str
    ask_cents: int  # the salary they expect (shown exactly, TST 7)
    interviewed: bool  # by anyone at the entity (TST ADR-0016)
    pending_offer_id: int | None
    offer_allowed: bool  # False for an intake candidate before the intake's offer month
    plan_id: int | None  # the plan of the search that found them


@dataclass(frozen=True, slots=True)
class HireView:
    """An offer accepted in phase 1: the person joins now, or at `start_turn` (an intake)."""

    offer_id: int
    person_id: int
    entity_id: int
    plan_id: int | None
    unit_id: int | None
    accepted_turn: int
    start_turn: int


def search_views(state: HiringHolder, entity_id: int) -> tuple[SearchView, ...]:
    """The entity's open searches, by id."""
    return tuple(
        SearchView(s.id, s.entity_id, s.role, s.channel, s.opened_turn, s.plan_id)
        for s in state.searches
        if s.entity_id == entity_id and s.status == "open"
    )


def candidate_views(
    state: HiringHolder,
    entity_id: int,
    is_intake: Callable[[str], bool],
    role: str | None = None,
) -> tuple[CandidateView, ...]:
    """The entity's open candidates (optionally of one role), by candidate id. An intake
    candidate's offer is allowed only in its last month (the intake's offer month)."""
    out = []
    for c in state.candidates:
        if c.entity_id != entity_id or c.status != "open":
            continue
        person = state.person(c.person_id)
        if role is not None and person.role != role:
            continue
        search = state.search(c.search_id)
        pending = state.pending_offer_for(c.person_id)
        out.append(
            CandidateView(
                candidate_id=c.person_id,
                search_id=c.search_id,
                role=person.role,
                level=person.level,
                channel=c.channel,
                ask_cents=c.ask_cents,
                interviewed=c.interviewed_turn is not None,
                pending_offer_id=pending.id if pending is not None else None,
                offer_allowed=not is_intake(c.channel) or state.turn == c.expires_turn,
                plan_id=search.plan_id if search is not None else None,
            )
        )
    return tuple(out)


def hire_views(state: HiringHolder, entity_id: int, turn: int) -> tuple[HireView, ...]:
    """Offers of the entity accepted in phase 1 of `turn`, by offer id."""
    return tuple(
        HireView(o.id, o.candidate_id, o.entity_id, o.plan_id, o.unit_id, turn, o.start_turn)
        for o in state.offers
        if o.entity_id == entity_id and o.status == "accepted" and o.resolved_turn == turn
    )


def energy_left(state: HiringHolder, person_id: int) -> int | None:
    """The person's energy this month; None if they do not track energy."""
    return state.person_state(person_id).energy
