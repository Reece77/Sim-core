"""Hiring's immediate actions (TST ADR-0014; SC-0015): they take effect at once, in their own
transaction. Open and close a search, interview and reference-check a candidate, scout a
search's pool, make and withdraw an offer, set the pay policy, lay someone off.

Lifted from PT `ptk/sim/recruitment/actions.py` (PT-M19), behaviour unchanged: the same checks
in the same order (the game's own checks where PT's were law's: a search's role, channel,
tiers and intake season, an offer's season, who may be laid off), the same energy keys, the
same draws. The action types and their payloads stay each game's (its decision log's
vocabulary); a game's dispatcher calls these bodies with the action's fields.

Every action names an `actor_id`: the player's founder or a delegate (`simcore.hiring.hook`).
The actor's employer is the acting entity. Energy is spent at once by whoever tracks it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import numpy as np

from simcore.hiring.context import HiringHolder, Posting, RecruitingContext, SearchRequest
from simcore.hiring.formulas import ROLL_RANGE, monthly_salary_cents, roll_succeeds
from simcore.hiring.models import Candidate, Offer, PayPolicy, PolicyMode, Search
from simcore.hiring.phases import name_of, tag_text
from simcore.hiring.records import (
    with_candidates,
    with_employment,
    with_offer,
    with_person_states,
    with_reveals,
    with_search,
)
from simcore.kernel.errors import (
    InsufficientEnergyError,
    InterviewRequiredError,
    InvalidActionError,
    OfferExistsError,
    UnknownCandidateError,
    UnknownOfferError,
    UnknownPersonError,
    UnknownSearchError,
)
from simcore.kernel.fastcopy import replace
from simcore.kernel.ledger import LedgerBalances
from simcore.kernel.money import BP_DENOMINATOR
from simcore.kernel.scale import clamp_morale
from simcore.people.models import Person
from simcore.people.reveal import apply_knowledge_action

FULL_BP = BP_DENOMINATOR  # tunable-exempt: 100% of the market

# The generator for randomness inside one action, created only if the action draws (the game
# builds it: PT's `actions` stream keyed by seq for the player, `delegate` for delegates).
type Draws = Callable[[], np.random.Generator]
type Ctx[S, E, L] = RecruitingContext[S, E, L]


@dataclass(frozen=True, slots=True)
class Outcome[S, E, L]:
    state: S
    entries: tuple[E, ...] = ()
    log: tuple[L, ...] = ()


# --- Shared steps ---------------------------------------------------------------------------


def acting_entity(state: HiringHolder, actor_id: int) -> int:
    employment = state.employment_of(actor_id)
    if employment is None or employment.status != "active":
        raise UnknownPersonError(f"person {actor_id} is not on staff and cannot act")
    return employment.entity_id


def spend_energy[S: HiringHolder](state: S, actor_id: int, action: str, cost: int) -> S:
    """Spend `cost` of the actor's energy, if they track it."""
    ps = state.person_state(actor_id)
    if ps.energy is None:
        return state
    if ps.energy < cost:
        raise InsufficientEnergyError(f"{action} needs {cost} energy; {ps.energy} left this month")
    return with_person_states(state, [replace(ps, energy=ps.energy - cost)])


def _spend[S: HiringHolder, E, L](state: S, ctx: Ctx[S, E, L], actor_id: int, key: str) -> S:
    return spend_energy(state, actor_id, key, ctx.energy_cost(key))


def open_candidate(state: HiringHolder, entity_id: int, candidate_id: int) -> Candidate:
    candidate = state.candidate(candidate_id)
    if candidate is None or candidate.entity_id != entity_id or candidate.status != "open":
        raise UnknownCandidateError(f"no open candidate {candidate_id}")
    return candidate


def judgment[S, E, L](person: Person, ctx: Ctx[S, E, L]) -> float:
    return person.skills[ctx.keys.scouting]


# --- Actions --------------------------------------------------------------------------------


def open_search[S: HiringHolder, E, L](
    state: S,
    ctx: Ctx[S, E, L],
    actor_id: int,
    request: SearchRequest,
    balances: LedgerBalances,
) -> Outcome[S, E, L]:
    """The game checks the request (role, channel, tiers, season, cash); the actor spends the
    channel's energy; the search opens; the game records where it hires (`place`)."""
    entity = acting_entity(state, actor_id)
    if request.actor_id is None:
        request = replace(request, actor_id=actor_id)
    elif request.actor_id != actor_id:
        raise InvalidActionError(
            f"the request names actor {request.actor_id}, but {actor_id} is acting"
        )
    ctx.check_search(state, entity, request, balances)
    state = _spend(state, ctx, actor_id, request.channel)
    search = Search(
        id=state.next_id("search"),
        entity_id=entity,
        role=request.role,
        channel=request.channel,
        actor_id=actor_id,
        opened_turn=state.turn,
        level=request.level,
        tiers=tuple(sorted(set(request.tiers))),
        plan_id=request.plan_id,
    )
    state = with_search(state, search)
    return Outcome(ctx.on_search_opened(state, entity, search, request))


def close_search[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], actor_id: int, search_id: int
) -> Outcome[S, E, L]:
    entity = acting_entity(state, actor_id)
    search = state.search(search_id)
    if search is None or search.entity_id != entity or search.status != "open":
        raise UnknownSearchError(f"no open search {search_id}")
    state = _spend(state, ctx, actor_id, "close_search")
    return Outcome(with_search(state, replace(search, status="closed", closed_turn=state.turn)))


def _check_tags[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], entity: int, person: Person, draws: Draws
) -> S:
    """One roll a still-hidden tag, in the person's tag order, at the on-check chance."""
    reveal = state.reveal(entity, person.id)
    if reveal is None:
        return state
    known = {tag for tag, _ in reveal.revealed_tags}
    hidden = [t for t in person.tags if t not in known]
    if not hidden:
        return state
    gen = draws()
    found = [
        t
        for t in hidden
        if roll_succeeds(int(gen.integers(0, ROLL_RANGE)), ctx.tag_reveal_bp_on_check)
    ]
    if not found:
        return state
    revealed = reveal.revealed_tags + tuple((t, state.turn) for t in found)
    return with_reveals(state, [replace(reveal, revealed_tags=revealed)])


def check_candidate[S: HiringHolder, E, L](
    state: S,
    ctx: Ctx[S, E, L],
    actor_id: int,
    candidate_id: int,
    action: Literal["interview", "reference_check"],
    draws: Draws,
) -> Outcome[S, E, L]:
    """An interview or a reference check: the knowledge action with the actor's judgment,
    the first interview recorded (TST ADR-0016), then the tag rolls."""
    entity = acting_entity(state, actor_id)
    candidate = open_candidate(state, entity, candidate_id)
    state = _spend(state, ctx, actor_id, action)
    person = state.person(candidate.person_id)
    reveal = state.reveal(entity, person.id)
    if reveal is None:
        raise UnknownCandidateError(f"no knowledge record for candidate {candidate_id}")
    before = {t for t, _ in reveal.revealed_tags}
    reveal = apply_knowledge_action(
        reveal,
        action,
        judgment(state.person(actor_id), ctx),
        ctx.config,
        turn=state.turn,
        skill_keys=frozenset(ctx.data.skill_keys),
    )
    state = with_reveals(state, [reveal])
    if action == "interview" and candidate.interviewed_turn is None:
        state = with_candidates(state, [replace(candidate, interviewed_turn=state.turn)])
    state = _check_tags(state, ctx, entity, person, draws)
    after = state.reveal(entity, person.id)
    assert after is not None
    log = tuple(
        ctx.inbox(
            state.turn,
            entity,
            ctx.text.tag_revealed,
            "candidate",
            person.id,
            {"name": name_of(person), "reveal_text": tag_text(ctx, tag)},
        )
        for tag, _ in after.revealed_tags
        if tag not in before
    )
    return Outcome(state, log=log)


def scout[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], actor_id: int, search_id: int
) -> Outcome[S, E, L]:
    """A month of scouting on every open candidate of one search (TST 11.12)."""
    entity = acting_entity(state, actor_id)
    search = state.search(search_id)
    if search is None or search.entity_id != entity:
        raise UnknownSearchError(f"no search {search_id}")
    pool = [c for c in state.candidates if c.search_id == search.id and c.status == "open"]
    if not pool:
        raise InvalidActionError(f"search {search.id} has no open candidates to scout")
    state = _spend(state, ctx, actor_id, "scout")
    scout_judgment = judgment(state.person(actor_id), ctx)
    skill_keys = frozenset(ctx.data.skill_keys)
    updated = []
    for candidate in pool:
        reveal = state.reveal(entity, candidate.person_id)
        if reveal is not None:
            updated.append(
                apply_knowledge_action(
                    reveal,
                    ctx.keys.scouting_month,
                    scout_judgment,
                    ctx.config,
                    turn=state.turn,
                    skill_keys=skill_keys,
                )
            )
    return Outcome(with_reveals(state, updated))


def make_offer[S: HiringHolder, E, L](
    state: S,
    ctx: Ctx[S, E, L],
    actor_id: int,
    candidate_id: int,
    salary_cents: int,
    plan_id: int | None = None,
    unit_id: int | None = None,
) -> Outcome[S, E, L]:
    entity = acting_entity(state, actor_id)
    candidate = open_candidate(state, entity, candidate_id)
    if candidate.interviewed_turn is None:
        raise InterviewRequiredError(
            f"interview candidate {candidate.person_id} before making an offer (ADR-0016)"
        )
    ctx.check_offer(state, candidate)
    if state.pending_offer_for(candidate.person_id) is not None:
        raise OfferExistsError(
            f"candidate {candidate.person_id} already has a pending offer; withdraw it first"
        )
    if salary_cents <= 0:
        raise InvalidActionError("salary must be positive")
    state = _spend(state, ctx, actor_id, "offer")
    offer = Offer(
        id=state.next_id("offer"),
        entity_id=entity,
        candidate_id=candidate.person_id,
        actor_id=actor_id,
        salary_cents=salary_cents,
        made_turn=state.turn,
        start_turn=state.turn + 1,  # an intake: set to its start when it resolves
        plan_id=plan_id,
        unit_id=unit_id,
    )
    return Outcome(with_offer(state, offer))


def withdraw_offer[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], actor_id: int, offer_id: int
) -> Outcome[S, E, L]:
    """Removes the pending offer; the candidate stays open (TST 7)."""
    entity = acting_entity(state, actor_id)
    offer = state.offer(offer_id)
    if offer is None or offer.entity_id != entity or offer.status != "pending":
        raise UnknownOfferError(f"no pending offer {offer_id}")
    state = _spend(state, ctx, actor_id, "withdraw_offer")
    return Outcome(with_offer(state, replace(offer, status="withdrawn", resolved_turn=state.turn)))


def set_pay_policy[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], actor_id: int, mode: PolicyMode, pct_bp: int
) -> Outcome[S, E, L]:
    """Match, lag or lead the market. Lag is below 100%, lead above, within the game's
    limits; scale salaries follow from the next scale update and never fall."""
    entity = acting_entity(state, actor_id)
    min_bp, max_bp = ctx.pay_policy_limits
    if mode == "lag" and not min_bp <= pct_bp < FULL_BP:
        raise InvalidActionError(f"lag pays {min_bp}-{FULL_BP - 1} bp of the market")
    if mode == "lead" and not FULL_BP < pct_bp <= max_bp:
        raise InvalidActionError(f"lead pays {FULL_BP + 1}-{max_bp} bp of the market")
    if mode not in ("match", "lag", "lead"):
        raise InvalidActionError(f"unknown pay policy {mode!r}")
    state = _spend(state, ctx, actor_id, "pay_policy")
    return Outcome(ctx.with_pay_policy(state, entity, PayPolicy.of(mode, pct_bp)))


def lay_off[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], actor_id: int, person_id: int
) -> Outcome[S, E, L]:
    """A notice month, then gone; severance (`severance_months` of salary) paid now from
    cash to the person's salary account; everyone else on the books loses morale."""
    entity = acting_entity(state, actor_id)
    employment = state.employment_of(person_id)
    if employment is None or employment.entity_id != entity or employment.status != "active":
        raise UnknownPersonError(
            f"person {person_id} is not on the {ctx.text.entity}'s active staff"
        )
    person = state.person(person_id)
    if person.is_founder or person.id == actor_id:
        raise InvalidActionError(ctx.text.founder_lay_off)
    ctx.check_lay_off(state, person)
    state = _spend(state, ctx, actor_id, "lay_off")
    state = with_employment(
        state, replace(employment, status="notice", end_turn=state.turn + 1, end_reason="fired")
    )
    severance = monthly_salary_cents(employment.salary_cents) * ctx.severance_months
    account = ctx.salary_account(person)
    entries: tuple[E, ...] = ()
    if severance > 0 and account is not None:
        memo = ctx.text.severance_memo.format(name=name_of(person))
        postings = (Posting(account, severance), Posting(ctx.accounts.cash, -severance))
        entries = (ctx.entry(state.turn, entity, memo, postings),)
    penalty = ctx.morale.layoff_penalty
    moved = []
    for pid in state.staff_ids(entity):
        ps = state.person_state(pid)
        if pid != person.id and ps.morale is not None:
            moved.append(replace(ps, morale=clamp_morale(ps.morale + penalty)))
    state = with_person_states(state, moved)
    log = (
        ctx.inbox(
            state.turn,
            entity,
            ctx.text.laid_off,
            "person",
            person.id,
            {"name": name_of(person), "severance_cents": severance},
        ),
    )
    return Outcome(state, entries, log)
