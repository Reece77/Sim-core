"""Delegated hiring: a plan's delegate works it each month (TST formulas.md 13.10, TST
ADR-0015; 0.4).

Lifted from PT `ptk/sim/firmorg/delegates.py` (ported from TST's). Hiring is reached only
through the game's `Delegation` (its hiring system's requests, applied as the delegate, and
what an entity can see of its searches, candidates and hires), so this module knows no game's
hiring rules. Plans pause when their owner no longer qualifies; then each
active plan in id order has its delegate (given the month's energy once) open a search if the
plan is short and none is open for the role, interview the best candidates the entity does
not know well while more than the reserve remains, scout each of the role's searches once,
and make offers. Before that, last phase's accepted offers are counted against their plans
and the hires placed in their units, and filled or closed plans release their searches.

Choosing is deterministic and reads only what the entity can see (the game's `known_score`
and `known_potential` from revealed ranges, TST ADR-0007); randomness happens only inside the
game's requests, from the stream its caller names keyed (person id, n), where n counts that
delegate's accepted requests this turn.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Protocol

import numpy as np

from simcore.kernel.errors import SimError
from simcore.kernel.money import BP_DENOMINATOR
from simcore.kernel.rng import RngFactory
from simcore.org.actions import pause_plans_where, place_member, put_plan, record_hire
from simcore.org.authority import Applied, Draws
from simcore.org.models import HiringPlan, OrgState, PlanActivity, PlanFocus

CAMPUS = "campus"  # the channel of a campus plan: a yearly intake, offered in its own month
ANY = "any"  # a plan's channel that lets the game choose its search channel


class SearchSeen(Protocol):
    @property
    def search_id(self) -> int: ...
    @property
    def role(self) -> str: ...
    @property
    def channel(self) -> str: ...
    @property
    def plan_id(self) -> int | None: ...


class CandidateSeen(Protocol):
    @property
    def candidate_id(self) -> int: ...
    @property
    def search_id(self) -> int: ...
    @property
    def level(self) -> str: ...
    @property
    def channel(self) -> str: ...
    @property
    def ask_cents(self) -> int: ...
    @property
    def interviewed(self) -> bool: ...
    @property
    def pending_offer_id(self) -> int | None: ...
    @property
    def offer_allowed(self) -> bool: ...
    @property
    def plan_id(self) -> int | None: ...


class HireSeen(Protocol):
    @property
    def person_id(self) -> int: ...
    @property
    def plan_id(self) -> int | None: ...
    @property
    def unit_id(self) -> int | None: ...


class Delegation[S, R, B, E, L](Protocol):
    """What the game supplies: its hiring system's requests and views (R is its request
    type), its org sub-state, and the running balances (B) its requests read."""

    # the org sub-state and the books
    def org(self, state: S) -> OrgState: ...
    def with_org(self, state: S, org: OrgState) -> S: ...
    def entities(self, state: S) -> Sequence[int]: ...
    def employer_of(self, state: S, person_id: int) -> int | None: ...
    def may_own_plan(self, state: S, person_id: int) -> bool: ...
    # what the entity can see of people
    def known_score(self, state: S, entity_id: int, person_id: int) -> float: ...
    def known_potential(self, state: S, entity_id: int, person_id: int) -> float: ...
    def potential_level(self, level: str) -> bool: ...
    # the hiring system
    def energy_cost(self, request: R) -> int: ...
    def energy_left(self, state: S, person_id: int) -> int | None: ...
    def set_energy(self, state: S, person_id: int, energy: int) -> S: ...
    def searches(self, state: S, entity_id: int) -> Sequence[SearchSeen]: ...
    def candidates(self, state: S, entity_id: int, role: str) -> Sequence[CandidateSeen]: ...
    def hires(self, state: S, entity_id: int, turn: int) -> Sequence[HireSeen]: ...
    def apply(
        self, state: S, request: R, *, actor_id: int, draws: Draws, balances: B
    ) -> Applied[S, E, L]: ...
    def advance(self, balances: B, entries: tuple[E, ...]) -> B: ...
    # the requests a delegate sends
    def open_search(self, role: str, channel: str, level: str | None, plan_id: int) -> R: ...
    def interview(self, candidate_id: int) -> R: ...
    def scout(self, search_id: int) -> R: ...
    def offer(
        self, candidate_id: int, salary_cents: int, plan_id: int, unit_id: int | None
    ) -> R: ...
    def close_search(self, search_id: int) -> R: ...
    # the month's terms, and the log of a plan's activity
    def search_channel(self, plan_channel: str) -> str: ...
    def plan_log(self, state: S, plan: HiringPlan, activity: PlanActivity) -> L: ...


@dataclass(frozen=True, slots=True)
class DelegateStep[R]:
    """One request a delegate's hiring system accepted, in the order taken."""

    entity_id: int
    actor_id: int
    plan_id: int
    request: R


@dataclass(frozen=True, slots=True)
class DelegateRun[S, R, E, L]:
    state: S
    entries: tuple[E, ...] = ()
    log: tuple[L, ...] = ()
    taken: tuple[DelegateStep[R], ...] = ()


class Ranker[S](Protocol):
    """What ranking reads: the entity's known score and potential, and the game's levels a
    potential plan considers."""

    def known_score(self, state: S, entity_id: int, person_id: int) -> float: ...
    def known_potential(self, state: S, entity_id: int, person_id: int) -> float: ...
    def potential_level(self, level: str) -> bool: ...


def plan_offer_salary(ask_cents: int, ratio_bp: int) -> int:
    """The ask x the plan's ratio, rounded half to even to whole cents."""
    return round(Fraction(ask_cents * ratio_bp, BP_DENOMINATOR))


def rank_candidates[S](
    world: Ranker[S],
    state: S,
    entity_id: int,
    pool: Sequence[CandidateSeen],
    focus: PlanFocus = "current",
) -> list[CandidateSeen]:
    """Candidates best first (13.10 step 2). Focus current: by the known score, ties by id.
    Focus potential: the game's potential levels only, by the known potential, ties by the
    known score, then id."""
    if focus == "potential":
        juniors = [c for c in pool if world.potential_level(c.level)]
        return sorted(
            juniors,
            key=lambda c: (
                -world.known_potential(state, entity_id, c.candidate_id),
                -world.known_score(state, entity_id, c.candidate_id),
                c.candidate_id,
            ),
        )
    return sorted(
        pool, key=lambda c: (-world.known_score(state, entity_id, c.candidate_id), c.candidate_id)
    )


def delegate_stream(
    rng: RngFactory, turn: int, stream: str, actor: int, n: int
) -> np.random.Generator:
    """The delegate's n-th accepted request this turn draws on `stream` keyed (actor, n)."""
    return rng.stream(turn, stream, actor, n)


@dataclass(slots=True)
class _Run[S, R, B, E, L]:
    state: S
    balances: B
    rng: RngFactory
    stream: str
    reserve: int
    world: Delegation[S, R, B, E, L]
    entries: list[E] = field(default_factory=list)
    logs: list[L] = field(default_factory=list)
    taken: list[DelegateStep[R]] = field(default_factory=list)
    counts: dict[int, int] = field(default_factory=dict)  # accepted requests per delegate
    turn: int = 0

    @property
    def org(self) -> OrgState:
        return self.world.org(self.state)

    def energy(self, person_id: int) -> int:
        return self.world.energy_left(self.state, person_id) or 0

    def cost(self, request: R) -> int:
        return self.world.energy_cost(request)

    def attempt(self, plan: HiringPlan, request: R) -> bool:
        """Apply the request as the plan's delegate; a refused one changes nothing."""
        actor, turn = plan.owner_id, self.turn
        n = self.counts.get(actor, 0)

        def draws() -> np.random.Generator:
            return delegate_stream(self.rng, turn, self.stream, actor, n)

        try:
            out = self.world.apply(
                self.state, request, actor_id=actor, draws=draws, balances=self.balances
            )
        except SimError:
            return False
        self.state = out.state
        self.balances = self.world.advance(self.balances, out.entries)
        self.entries += out.entries
        self.logs += out.log
        self.taken.append(DelegateStep(plan.entity_id, actor, plan.id, request))
        self.counts[actor] = n + 1
        return True


def _pending[S, R, B, E, L](run: _Run[S, R, B, E, L], plan: HiringPlan) -> int:
    pool = run.world.candidates(run.state, plan.entity_id, plan.role)
    return sum(1 for c in pool if c.pending_offer_id is not None and c.plan_id == plan.id)


def still_needed[S, R, B, E, L](run: _Run[S, R, B, E, L], plan: HiringPlan) -> int:
    current = run.org.plan(plan.id) or plan
    return current.target - current.hired - _pending(run, current)


def _role_pool[S, R, B, E, L](
    run: _Run[S, R, B, E, L], plan: HiringPlan
) -> tuple[CandidateSeen, ...]:
    pool = run.world.candidates(run.state, plan.entity_id, plan.role)
    if plan.channel == CAMPUS:
        return tuple(c for c in pool if c.channel == CAMPUS)
    return tuple(c for c in pool if plan.level is None or c.level == plan.level)


def _work_plan[S, R, B, E, L](run: _Run[S, R, B, E, L], plan: HiringPlan) -> PlanActivity:
    """Steps 1-5 of TST formulas.md 13.10 for one plan."""
    world = run.world
    entity, owner, role = plan.entity_id, plan.owner_id, plan.role
    activity = PlanActivity(turn=run.turn)
    reserve = run.reserve

    # 1. Short, and nothing open for the role: open a search.
    channel = world.search_channel(plan.channel)
    searching = any(
        s.role == role and (s.channel == CAMPUS) == (plan.channel == CAMPUS)
        for s in world.searches(run.state, entity)
    )
    if still_needed(run, plan) > 0 and not searching:
        opening = world.open_search(role, channel, plan.level, plan.id)
        if run.energy(owner) >= run.cost(opening) and run.attempt(plan, opening):
            activity = replace(activity, searches=activity.searches + 1)

    # 2-3. Interview the best uninterviewed candidates while more than the reserve remains.
    for cand in rank_candidates(world, run.state, entity, _role_pool(run, plan), plan.focus):
        if cand.interviewed:
            continue
        request = world.interview(cand.candidate_id)
        if run.energy(owner) - run.cost(request) <= reserve:
            break
        if run.attempt(plan, request):
            activity = replace(activity, interviews=activity.interviews + 1)

    # 4. Scout each of the role's searches once with the energy left.
    pool_ids = {c.search_id for c in _role_pool(run, plan)}
    for open_search in world.searches(run.state, entity):
        if open_search.search_id not in pool_ids:
            continue
        scout = world.scout(open_search.search_id)
        if run.energy(owner) < max(reserve, run.cost(scout)):
            break
        scouted = sum(1 for c in _role_pool(run, plan) if c.search_id == open_search.search_id)
        if run.attempt(plan, scout):
            activity = replace(activity, scouted=activity.scouted + scouted)

    # 5. Offer to the best interviewed candidates without a pending offer, as many as needed.
    needed = still_needed(run, plan)
    for cand in rank_candidates(world, run.state, entity, _role_pool(run, plan), plan.focus):
        if needed <= 0:
            break
        if not cand.interviewed or cand.pending_offer_id is not None or not cand.offer_allowed:
            continue
        offer = world.offer(
            cand.candidate_id, plan_offer_salary(cand.ask_cents, plan.ratio_bp), plan.id,
            plan.unit_id,
        )  # fmt: skip
        if run.energy(owner) >= run.cost(offer) and run.attempt(plan, offer):
            needed -= 1
            activity = replace(activity, offers=activity.offers + 1)
    return activity


def _record_hires[S, R, B, E, L](run: _Run[S, R, B, E, L]) -> None:
    """Offers accepted in the hiring phase of this turn: count plan hires, place hires."""
    world = run.world
    for entity in world.entities(run.state):
        for hire in world.hires(run.state, entity, run.turn):
            org = run.org
            plan = org.plan(hire.plan_id) if hire.plan_id is not None else None
            unit = hire.unit_id if hire.unit_id is not None else (plan.unit_id if plan else None)
            live = org.unit(unit) if unit is not None else None
            if live is not None and live.status == "active" and live.entity_id == entity:
                org = place_member(org, hire.person_id, unit)
                run.state = world.with_org(run.state, org)
            if plan is None or hire.person_id in plan.hires:
                continue
            run.state = world.with_org(run.state, put_plan(org, record_hire(plan, hire.person_id)))


def _release_searches[S, R, B, E, L](run: _Run[S, R, B, E, L]) -> None:
    """A filled or closed plan's delegate closes the searches it opened, unless another
    active plan for the same role still uses one (13.10)."""
    world = run.world
    for plan in run.org.plans:
        if plan.status not in ("filled", "closed"):
            continue
        if world.employer_of(run.state, plan.owner_id) != plan.entity_id:
            continue
        others = any(
            p.status == "active" and p.role == plan.role and p.id != plan.id
            for p in run.org.entity_plans(plan.entity_id)
        )
        if others:
            continue
        for search in world.searches(run.state, plan.entity_id):
            if search.plan_id == plan.id:
                run.attempt(plan, world.close_search(search.search_id))


class OrgAccess[S](Protocol):
    """The org sub-state and who may own a plan, as the game reads them."""

    def org(self, state: S) -> OrgState: ...
    def with_org(self, state: S, org: OrgState) -> S: ...
    def employer_of(self, state: S, person_id: int) -> int | None: ...
    def may_own_plan(self, state: S, person_id: int) -> bool: ...


def pause_plans[S](world: OrgAccess[S], state: S) -> S:
    """Plans whose owner left the entity or may no longer own a plan pause (TST ADR-0015)."""

    def qualified(plan: HiringPlan) -> bool:
        on_staff = world.employer_of(state, plan.owner_id) == plan.entity_id
        return on_staff and world.may_own_plan(state, plan.owner_id)

    return world.with_org(state, pause_plans_where(world.org(state), qualified))


def work_plans[S, R, B, E, L](
    state: S,
    *,
    turn: int,
    world: Delegation[S, R, B, E, L] | None,
    access: OrgAccess[S],
    rng: RngFactory,
    stream: str,
    balances: B,
    energy_per_month: int,
    reserve: int,
) -> DelegateRun[S, R, E, L]:
    """The phase for every entity's delegates (TST ADR-0015). Plans act in id order. Without
    a hiring system (`world` None) plans only pause when their owners stop qualifying."""
    state = pause_plans(access, state)
    if world is None or not access.org(state).plans:
        return DelegateRun(state)
    run: _Run[S, R, B, E, L] = _Run(state, balances, rng, stream, reserve, world, turn=turn)
    _record_hires(run)
    _release_searches(run)
    energised: set[int] = set()
    for plan_id in sorted(p.id for p in run.org.plans):
        plan = run.org.plan(plan_id)
        if plan is None or plan.status != "active":
            continue
        if plan.owner_id not in energised:  # the month's own budget
            run.state = world.set_energy(run.state, plan.owner_id, energy_per_month)
            energised.add(plan.owner_id)
        activity = _work_plan(run, plan)
        if not activity.acted:
            continue
        current = run.org.plan(plan_id)
        assert current is not None
        current = replace(current, last_activity=activity)
        run.state = world.with_org(run.state, put_plan(run.org, current))
        run.logs.append(world.plan_log(run.state, current, activity))
    return DelegateRun(run.state, tuple(run.entries), tuple(run.logs), tuple(run.taken))


def _plural(word: str, count: int) -> str:
    return word if count == 1 else f"{word}s"


def activity_text(activity: PlanActivity, role_label: str, focus: PlanFocus = "current") -> str:
    """'interviewed 4 analysts and made 2 offers', plus ', favouring potential' for a
    potential plan (13.10)."""
    parts = []
    if activity.searches:
        parts.append("opened a new search")
    if activity.interviews:
        parts.append(
            f"interviewed {activity.interviews} {_plural(role_label, activity.interviews)}"
        )
    if activity.scouted:
        parts.append(f"scouted {activity.scouted} {_plural('candidate', activity.scouted)}")
    if activity.offers:
        parts.append(f"made {activity.offers} {_plural('offer', activity.offers)}")
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return f"{text}, favouring potential" if focus == "potential" else text
