"""Hiring's turn-phase steps: notices end, offers resolve, signed intakes start; payroll and
year-end bonuses; morale, resignations and tag reveals; the scale's raises; candidates leave,
lateral batches arrive, intake pools are drawn and scouted; energy resets (TST formulas.md
6-10; SC-0015).

Lifted from PT `ptk/sim/recruitment/phases.py` (PT-M19), behaviour unchanged to the bit: the
same records in the same order, the same draws from the same streams with the same keys, the
same float operations in the same order. What PT reads of its own state (pay scales, places,
markets, standing, the intake calendar, event modifiers) is read through the game's
`RecruitingContext`; the state is reached through `HiringHolder` and the upserts in
`simcore.hiring.records`.

Each step is pure: state (plus the turn's generators) in; new state, the game's entries and
log items out. People are processed in ascending id order; every draw comes from a stream the
caller names, keyed by the record it belongs to (TST ADR-0013).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

import numpy as np

from simcore.hiring.context import (
    CostLine,
    HiringBooks,
    HiringHolder,
    HiringText,
    PayrollTally,
    Posting,
    RecruitingContext,
    WorkedHoursRule,
)
from simcore.hiring.formulas import (
    ROLL_RANGE,
    acceptance_probability,
    bonus_fairness_shock,
    hours_term,
    interest_term,
    is_lowball,
    monthly_salary_cents,
    morale_noise_sd,
    morale_step,
    morale_target,
    offer_score,
    pay_term,
    pitch,
    policy_pay_cents,
    prorated,
    prospects_term,
    resignation_bp,
    roll_succeeds,
)
from simcore.hiring.models import Candidate, CandidateStatus, OfferStatus, PersonState, Search
from simcore.hiring.records import (
    with_candidates,
    with_employment,
    with_offer,
    with_people,
    with_person_states,
    with_reveals,
    with_search,
    without_people,
)
from simcore.kernel.calendar import MONTHS_PER_YEAR, YearMonth, format_turn, turn_to_ym
from simcore.kernel.fastcopy import replace
from simcore.kernel.log import ParamValue
from simcore.kernel.money import BP_DENOMINATOR, Cents, pct_of
from simcore.kernel.rng import RngFactory
from simcore.people.generator import weighted_pick
from simcore.people.models import Employment, Person, RevealState, WorkMonth
from simcore.people.reveal import apply_knowledge_action, new_reveal_state
from simcore.people.strain import burnout_effects_active

TENTHS_PER_HOUR = 10  # tunable-exempt: hours are integer tenths
FULL_POLICY_BP = BP_DENOMINATOR  # tunable-exempt: 100% of the market

type Ctx[S, E, L] = RecruitingContext[S, E, L]


def name_of(person: Person) -> str:
    return f"{person.first_name} {person.last_name}"


def _ym[S](state: S, turn: int, ctx: Ctx[S, object, object]) -> YearMonth:
    return turn_to_ym(turn, ctx.start(state))


def _log[S, E, L](
    ctx: Ctx[S, E, L],
    turn: int,
    entity_id: int,
    template: str,
    link_kind: str | None = None,
    link_id: int | None = None,
    **params: ParamValue,
) -> L:
    return ctx.inbox(turn, entity_id, template, link_kind, link_id, params)


def _transfer[S, E, L](
    ctx: Ctx[S, E, L], turn: int, entity_id: int, memo: str, debit: str, amount: Cents
) -> E:
    cash = ctx.accounts.cash
    return ctx.entry(turn, entity_id, memo, (Posting(debit, amount), Posting(cash, -amount)))


def employees(state: HiringHolder) -> list[tuple[Employment, Person]]:
    """Staff (active or notice) who are not founding members, by person id."""
    pairs = []
    for e in state.employments:
        if e.counts_as_staff:
            person = state.person(e.person_id)
            if not person.founding_member:
                pairs.append((e, person))
    return sorted(pairs, key=lambda pair: pair[1].id)


# --- Phase 1: notices end, offers resolve, signed intakes start ------------------------------


def end_notices[S: HiringHolder, E, L](
    state: S, books: HiringBooks[E, L], text: HiringText
) -> tuple[S, tuple[L, ...]]:
    """Notice employments become ended in phase 1 of their end_turn (TST 10)."""
    logs = []
    for e in state.employments:
        if e.status == "notice" and e.end_turn is not None and e.end_turn <= state.turn:
            state = with_employment(state, replace(e, status="ended"))
            params: dict[str, ParamValue] = {
                "name": name_of(state.person(e.person_id)),
                "reason": e.end_reason or "left",
            }
            logs.append(
                books.inbox(state.turn, e.entity_id, text.employee_left, None, None, params)
            )
    return state, tuple(logs)


def hire[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], person: Person, entity_id: int, salary: Cents
) -> S:
    """Employ a person from this turn, at new-hire morale, with their profile known."""
    employment = Employment(
        id=state.next_id("employment"),
        person_id=person.id,
        entity_id=entity_id,
        start_turn=state.turn,
        salary_cents=salary,
    )
    state = with_employment(state, employment)
    ps = state.person_state(person.id)
    state = with_person_states(state, [replace(ps, morale=ctx.morale.new_hire)])
    # Working together shows interests and work style (TST M1c review): reveal them at hire.
    reveal = state.reveal(entity_id, person.id)
    if reveal is not None and reveal.profile_revealed_turn is None:
        state = with_reveals(state, [replace(reveal, profile_revealed_turn=state.turn)])
    return state


def offer_pitch[S: HiringHolder, E, L](state: S, ctx: Ctx[S, E, L], actor_id: int) -> float:
    """The pitch from the true recruiting skill of whoever made the offer (TST 7, M2)."""
    return pitch(state.person(actor_id).skills[ctx.keys.recruiting], ctx.hiring)


def resolve_offers[S: HiringHolder, E, L](
    state: S, rng: RngFactory, ctx: Ctx[S, E, L], *, stream: str
) -> tuple[S, tuple[E, ...], tuple[L, ...]]:
    """Pending offers resolve in offer-id order (one draw from `stream`, key offer id; TST 7).
    A lateral joins at once; an intake hire signs for the intake's start."""
    entries: list[E] = []
    logs: list[L] = []
    hiring = ctx.hiring
    text = ctx.text
    start_ym = ctx.start(state)
    for offer in [o for o in state.offers if o.status == "pending"]:
        candidate = state.candidate(offer.candidate_id)
        person = state.person(offer.candidate_id)
        ask = candidate.ask_cents if candidate is not None else offer.salary_cents
        # money-exact: ratio
        ratio = offer.salary_cents / ask
        draw = float(rng.stream(state.turn, stream, offer.id).random())
        accepted = False
        if candidate is not None and candidate.status == "open" and not is_lowball(ratio, hiring):
            score = offer_score(
                ratio=ratio,
                matching_interests=ctx.favoured_interests(person),
                risk_appetite=person.personality[ctx.keys.risk_appetite],
                offer=hiring.offer,
                prestige=ctx.standing(
                    state, offer.entity_id, person.role, ctx.is_intake(candidate.channel)
                ),
                pitch=offer_pitch(state, ctx, offer.actor_id)
                + ctx.pitch_bonus(state, offer.entity_id),
            )
            accepted = draw < acceptance_probability(score, hiring.offer)
        status: OfferStatus = "accepted" if accepted else "declined"
        intake = candidate is not None and ctx.is_intake(candidate.channel)
        start = ctx.intake_start_turn(state) if intake and accepted else state.turn
        state = with_offer(
            state, replace(offer, status=status, resolved_turn=state.turn, start_turn=start)
        )
        if candidate is not None:
            cand_status: CandidateStatus = (
                ("signed" if intake else "hired") if accepted else "declined"
            )
            state = with_candidates(
                state, [replace(candidate, status=cand_status, resolved_turn=state.turn)]
            )
        if not accepted:
            logs.append(
                _log(
                    ctx,
                    state.turn,
                    offer.entity_id,
                    text.offer_declined,
                    "candidate",
                    person.id,
                    name=name_of(person),
                    role=ctx.role_label(person.role),
                )
            )
            continue
        if intake:
            logs.append(
                _log(
                    ctx,
                    state.turn,
                    offer.entity_id,
                    text.intake_accepted,
                    "candidate",
                    person.id,
                    name=name_of(person),
                    role=ctx.role_label(person.role),
                    class_year=turn_to_ym(start, start_ym)[0],
                    start_label=format_turn(start, start_ym),
                )
            )
            continue
        state = hire(state, ctx, person, offer.entity_id, offer.salary_cents)
        if candidate is not None:
            fee = ctx.placement_fee(state, candidate, person, offer.salary_cents)
            if fee:
                memo = text.fee_memo.format(name=name_of(person))
                entries.append(
                    _transfer(ctx, state.turn, offer.entity_id, memo, ctx.accounts.fees, fee)
                )
        logs.append(
            _log(
                ctx,
                state.turn,
                offer.entity_id,
                text.offer_accepted,
                "person",
                person.id,
                name=name_of(person),
                level=ctx.level_label(person.level),
                role=ctx.role_label(person.role),
                salary_cents=offer.salary_cents,
            )
        )
    return state, tuple(entries), tuple(logs)


def start_signed[S: HiringHolder, E, L](state: S, ctx: Ctx[S, E, L]) -> tuple[S, tuple[L, ...]]:
    """A signed intake starts in phase 1 of its start turn, on the entity's intake salary for
    that month (or the offer's, if higher)."""
    logs = []
    for offer in state.offers:
        if offer.status != "accepted" or offer.start_turn != state.turn:
            continue
        candidate = state.candidate(offer.candidate_id)
        if candidate is None or candidate.status != "signed":
            continue
        person = state.person(offer.candidate_id)
        salary = max(offer.salary_cents, ctx.intake_salary(state, offer.entity_id, person))
        state = with_candidates(state, [replace(candidate, status="hired")])
        state = hire(state, ctx, person, offer.entity_id, salary)
        logs.append(
            _log(
                ctx,
                state.turn,
                offer.entity_id,
                ctx.text.intake_started,
                "person",
                person.id,
                name=name_of(person),
                role=ctx.role_label(person.role),
                salary_cents=salary,
            )
        )
    return state, tuple(logs)


# --- Phase 6: payroll and operating costs ----------------------------------------------------


def payroll_tally[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], entity_id: int, place: int | None = None
) -> PayrollTally:
    """One entity's people on the books this month (one place's, or all with None): heads,
    monthly salaries by account and benefits rounded per person."""
    salaries: dict[str, Cents] = {}
    people: list[Person] = []
    benefits = 0
    for e in state.staff(entity_id):
        if place is not None and ctx.place_of(state, entity_id, state.person(e.person_id)) != place:
            continue
        person = state.person(e.person_id)
        people.append(person)
        account = ctx.salary_account(person)
        if account is None or e.salary_cents <= 0:
            continue
        monthly = monthly_salary_cents(e.salary_cents)
        salaries[account] = salaries.get(account, 0) + monthly
        benefits += ctx.benefits(monthly)
    return PayrollTally(
        heads=len(people), people=tuple(people), salaries=tuple(salaries.items()), benefits=benefits
    )


def monthly_cost_lines[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], entity_id: int, place: int | None = None
) -> tuple[CostLine, ...]:
    """One entity's phase-6 costs this month (before year-end bonuses): the game's lines over
    the tally of its people (one place's, or the whole entity's with None)."""
    return ctx.cost_lines(state, entity_id, place, payroll_tally(state, ctx, entity_id, place))


def bonus_cents[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], e: Employment, person: Person
) -> tuple[Cents, Cents]:
    """(paid, market) year-end bonus for one person: the market's, times the entity's policy
    where the game says it follows it, prorated by months employed in the year. Notice
    employments and anyone without a salary get none."""
    if e.status != "active" or e.salary_cents <= 0:
        return 0, 0
    year, month = _ym(state, state.turn, ctx)
    first = state.turn - (month - 1)  # January's turn
    months = state.turn - max(e.start_turn, first) + 1
    market = prorated(
        ctx.market_bonus(state, e.entity_id, person, year, e.salary_cents),
        months,
        MONTHS_PER_YEAR,
    )
    if ctx.bonus_follows_policy(person):
        return policy_pay_cents(market, ctx.pay_policy(state, e.entity_id)), market
    return market, market


def payroll[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L]
) -> tuple[tuple[E, ...], tuple[L, ...]]:
    """Phase 6: each entity's costs in one entry a payroll place, and the bonus month's
    bonuses in another. Place 0 is the entity's home: its lines carry no place."""
    entries: list[E] = []
    logs: list[L] = []
    text = ctx.text
    cash = ctx.accounts.cash
    bonus_month = _ym(state, state.turn, ctx)[1] == ctx.bonus_month
    for entity_id in ctx.entities(state):
        for place in ctx.payroll_places(state, entity_id):
            costs = [c for c in monthly_cost_lines(state, ctx, entity_id, place) if c.amount]
            total = sum(c.amount for c in costs)
            posted = place or None  # the home place posts entity-wide lines
            if total:
                entries.append(
                    ctx.entry(
                        state.turn,
                        entity_id,
                        text.costs_memo.format(labels=", ".join(c.label for c in costs)),
                        (
                            *(Posting(c.account, c.amount, posted) for c in costs),
                            Posting(cash, -total, posted),
                        ),
                    )
                )
        if not bonus_month:
            continue
        paid = 0
        count = 0
        by_place: dict[int, int] = {}
        for e in state.staff(entity_id):
            person = state.person(e.person_id)
            amount, _market = bonus_cents(state, ctx, e, person)
            if amount:
                paid += amount
                count += 1
                pid = ctx.place_of(state, entity_id, person)
                by_place[pid] = by_place.get(pid, 0) + amount
        if not paid:
            continue
        memo = text.bonuses_memo.format(count=count)
        if set(by_place) <= {0}:  # all at home: one transfer
            entries.append(_transfer(ctx, state.turn, entity_id, memo, ctx.accounts.bonuses, paid))
        else:
            postings = tuple(
                line
                for pid, amt in sorted(by_place.items())
                for line in (
                    Posting(ctx.accounts.bonuses, amt, pid or None),
                    Posting(cash, -amt, pid or None),
                )
            )
            entries.append(ctx.entry(state.turn, entity_id, memo, postings))
        pct = ctx.pay_policy(state, entity_id).pct_bp
        policy = (
            "in line with"
            if pct == FULL_POLICY_BP
            else "below"
            if pct < FULL_POLICY_BP
            else "above"
        )
        logs.append(
            _log(
                ctx,
                state.turn,
                entity_id,
                text.bonuses_paid,
                "finance",
                total_cents=paid,
                count=count,
                policy=policy,
            )
        )
    return tuple(entries), tuple(logs)


# --- Phase 8: morale, resignations, tag reveals ----------------------------------------------


def area_worked_tenths(work: WorkMonth) -> int:
    """The default reading of whose hours count (PT's): hours booked to areas
    (`WorkMonth.area_tenths`), less unpaid hours (`pro_bono_tenths`), plus the unpaid hours
    the entity credits (`credited_tenths`). Hours in `other_tenths` never count, so a game
    that books its people's time there sees zero hours and the idle penalty unless it books
    them to areas or gives its context a `WorkedHoursRule` (0.5)."""
    return sum(t for _, t in work.area_tenths) - work.pro_bono_tenths + work.credited_tenths


def hours_ratio(
    work: WorkMonth | None, target_hours: int, *, worked_tenths: int | None = None
) -> float | None:
    """Hours this month at an annual rate, over the level's target (hours a year). The hours
    are `worked_tenths` when given (a context's `WorkedHoursRule`), else
    `area_worked_tenths(work)`: area hours, with unpaid hours counted only as far as the
    entity credits them. None without a month of work, or with no target."""
    if work is None or target_hours <= 0:
        return None
    worked = area_worked_tenths(work) if worked_tenths is None else worked_tenths
    return worked * MONTHS_PER_YEAR / (target_hours * TENTHS_PER_HOUR)


def morale_terms[S: HiringHolder, E, L](
    state: S, ctx: Ctx[S, E, L], e: Employment, person: Person, work: WorkMonth | None
) -> float:
    """Pay + interesting work + hours + prospects (TST 9), then the game's extra terms, added
    in order. The hours are the context's `worked_tenths` if it has one (0.5), else
    `area_worked_tenths`."""
    cfg = ctx.morale
    worked = (
        ctx.worked_tenths(work) if work is not None and isinstance(ctx, WorkedHoursRule) else None
    )
    total = (
        pay_term(e.salary_cents, ctx.market_pay(state, e.entity_id, person), cfg)
        + interest_term(ctx.favoured_interests(person), cfg)
        + hours_term(hours_ratio(work, ctx.hours_target(person), worked_tenths=worked), cfg)
        + prospects_term(person.level, ctx.has_sponsor(state, person.id), cfg)
    )
    for term in ctx.extra_morale_terms(state, e, person, work):
        total += term
    return total


def morale_and_departures[S: HiringHolder, E, L](
    state: S,
    rng: RngFactory,
    ctx: Ctx[S, E, L],
    work: Mapping[int, WorkMonth],
    *,
    morale_stream: str,
    resign_stream: str,
) -> tuple[S, tuple[L, ...]]:
    """Morale (one normal draw from `morale_stream`), then a resignation roll (one integer
    from `resign_stream`) for active employees who resign at all, each keyed by person id, by
    person id. Founding members are excluded. The bonus month adds the bonus-fairness shock."""
    logs: list[L] = []
    cfg = ctx.morale
    keys = ctx.keys
    month = _ym(state, state.turn, ctx)[1]
    bonus_month = month == ctx.bonus_month
    pull = ctx.market_pull(state)
    moved: list[PersonState] = []
    for employment, person in employees(state):
        target = morale_target(
            morale_terms(state, ctx, employment, person, work.get(person.id)), cfg
        ) * ctx.morale_factor(state, person.id)
        ps = state.person_state(person.id)
        start = cfg.start if ps.morale is None else ps.morale
        noise = float(
            rng.stream(state.turn, morale_stream, person.id).normal(
                0.0, morale_noise_sd(person.personality[keys.temperament], cfg)
            )
        )
        morale = morale_step(start, target, noise, cfg)
        if bonus_month:
            paid, market = bonus_cents(state, ctx, employment, person)
            morale = min(max(morale + bonus_fairness_shock(paid, market, cfg), 0.0), 100.0)
        moved.append(replace(ps, morale=morale))

        if employment.status != "active" or not ctx.resigns(person):
            continue
        chance = resignation_bp(
            morale,
            person.personality[keys.loyalty],
            ctx.resign,
            job_hopper=keys.job_hopper in person.tags,
            lifer=keys.lifer in person.tags,
            burnout=burnout_effects_active(person, state.turn, ctx.config),
            month_mult=ctx.month_mult(person.level, month),
            pull=pull * ctx.resign_factor(state, employment.entity_id),
        )
        roll = int(rng.stream(state.turn, resign_stream, person.id).integers(0, ROLL_RANGE))
        if not roll_succeeds(roll, chance):
            continue
        state = with_employment(
            state,
            replace(
                employment,
                status="notice",
                end_turn=state.turn + 1,
                end_reason=ctx.text.resign_reason,
            ),
        )
        logs.append(
            _log(
                ctx,
                state.turn,
                employment.entity_id,
                ctx.text.resigned,
                "person",
                person.id,
                name=name_of(person),
            )
        )
    return with_person_states(state, moved), tuple(logs)


def tag_text[S, E, L](ctx: Ctx[S, E, L], tag: str) -> str:
    return next(x.reveal_text for x in ctx.data.tags if x.key == tag)


def monthly_tag_reveals[S: HiringHolder, E, L](
    state: S, rng: RngFactory, ctx: Ctx[S, E, L], *, stream: str
) -> tuple[S, tuple[L, ...]]:
    """Each hidden tag of an employee reveals to the employer at the monthly chance (one roll
    a still-hidden tag, in the person's tag order, from `stream` keyed by person id)."""
    logs: list[L] = []
    updated: list[RevealState] = []
    for employment, person in employees(state):
        reveal = state.reveal(employment.entity_id, person.id)
        if reveal is None or not person.tags:
            continue
        known = {t for t, _ in reveal.revealed_tags}
        hidden = [t for t in person.tags if t not in known]
        if not hidden:
            continue
        gen = rng.stream(state.turn, stream, person.id)
        found = [
            t
            for t in hidden
            if roll_succeeds(int(gen.integers(0, ROLL_RANGE)), ctx.tag_reveal_bp_per_month)
        ]
        if not found:
            continue
        updated.append(
            replace(
                reveal, revealed_tags=reveal.revealed_tags + tuple((t, state.turn) for t in found)
            )
        )
        logs += [
            _log(
                ctx,
                state.turn,
                employment.entity_id,
                ctx.text.tag_revealed,
                "person",
                person.id,
                name=name_of(person),
                reveal_text=tag_text(ctx, t),
            )
            for t in found
        ]
    return with_reveals(state, updated), tuple(logs)


# --- Phase 9: the salary scale moves ----------------------------------------------------------


def apply_scale[S: HiringHolder](
    state: S, scale_pay: Callable[[S, int, Person], Cents | None]
) -> S:
    """Anyone on the entity's scale (`scale_pay`: the game's `PayRules.scale_pay`; None off
    the scale) is paid at least the scale for their level this month: a new scale or a level
    step raises them; nothing ever cuts pay."""
    for e in state.employments:
        if not e.counts_as_staff:
            continue
        scale = scale_pay(state, e.entity_id, state.person(e.person_id))
        if scale is not None and scale > e.salary_cents:
            state = with_employment(state, replace(e, salary_cents=scale))
    return state


# --- Phase 12: candidates leave, new batches, the intake season, energy -----------------------


def expire_candidates[S: HiringHolder](state: S) -> S:
    """Open candidates without a pending offer leave in phase 12 of their expires_turn."""
    expired = [
        replace(c, status="expired", resolved_turn=state.turn)
        for c in state.candidates
        if c.status == "open"
        and c.expires_turn <= state.turn
        and state.pending_offer_for(c.person_id) is None
    ]
    return with_candidates(state, expired)


def retire_unhired[S: HiringHolder](state: S, *, after_months: int) -> tuple[S, tuple[int, ...]]:
    """0.5, opt-in (PL-M1b's follow-up): recruits who were never hired leave the state
    `after_months` months after they left the pool. A game that never calls this keeps every
    record, as 0.4 did, so no result moves until it does.

    A person is retired when their candidate record is `expired` with `resolved_turn +
    after_months <= turn`, no offer was ever made to them (any status), and they hold no
    employment (any status). Their person, candidate, person state and reveals go
    (`without_people`). The person with the highest id is always kept, so the holder's
    max + 1 ids are never reused (SC-0002). No stream is drawn. Returns the new state and the
    retired ids, ascending, so the game can drop its own rows of them."""
    if after_months < 0:
        raise ValueError(f"after_months must be >= 0, got {after_months}")
    if not state.candidates:
        return state, ()
    offered = {o.candidate_id for o in state.offers}
    employed = {e.person_id for e in state.employments}
    top = max((p.id for p in state.people), default=None)
    retired = tuple(
        sorted(
            c.person_id
            for c in state.candidates
            if c.status == "expired"
            and c.resolved_turn is not None
            and c.resolved_turn + after_months <= state.turn
            and c.person_id not in offered
            and c.person_id not in employed
            and c.person_id != top
        )
    )
    return without_people(state, retired), retired


def ask_cents[S: HiringHolder, E, L](
    gen: np.random.Generator, person: Person, state: S, entity_id: int, ctx: Ctx[S, E, L]
) -> Cents:
    """A candidate's ask: the market's pay for them where they would work, times their tier's
    share, times 1 + Normal(0, noise_sd), in whole steps. Drawn last from the person's own
    generator."""
    ask_cfg = ctx.hiring.ask
    market = ctx.market_pay(state, entity_id, person)
    if person.tier is not None:
        market = pct_of(market, ask_cfg.tier_bp.get(person.tier, FULL_POLICY_BP))
    factor = max(0.5, 1 + float(gen.normal(0.0, ask_cfg.noise_sd)))  # tunable-exempt: a floor
    step = ask_cfg.round_to_cents
    # money-exact: ratio
    return max(step, round(market * factor / step) * step)


def _actor(state: HiringHolder, search: Search) -> Person | None:
    return next((p for p in state.people if p.id == search.actor_id), None)


def new_candidates[S: HiringHolder, E, L](
    state: S,
    search: Search,
    people: list[tuple[Person, Cents]],
    knowledge: tuple[str, ...] | list[str],
    expires_turn: int,
    rng: RngFactory,
    ctx: Ctx[S, E, L],
) -> S:
    """Add a batch's people as the search's candidates, each with the entity's first
    knowledge record (sim-core's `reveal` stream) narrowed by the channel's actions, scouted
    by the search's actor."""
    actor = _actor(state, search)
    scout = actor.skills[ctx.keys.scouting] if actor is not None else 0.0
    skill_keys = frozenset(ctx.data.skill_keys)
    candidates: list[Candidate] = []
    reveals: list[RevealState] = []
    for person, ask in people:
        candidates.append(
            Candidate(
                person_id=person.id,
                entity_id=search.entity_id,
                search_id=search.id,
                channel=search.channel,
                ask_cents=ask,
                created_turn=state.turn,
                expires_turn=expires_turn,
            )
        )
        reveal = new_reveal_state(
            observer_id=search.entity_id,
            person=person,
            turn=state.turn,
            rng=rng,
            data=ctx.data,
            balance=ctx.config,
        )
        for action in knowledge:
            reveal = apply_knowledge_action(
                reveal, action, scout, ctx.config, turn=state.turn, skill_keys=skill_keys
            )
        reveals.append(reveal)
    state = with_people(state, [p for p, _ in people])
    state = with_candidates(state, candidates)
    return with_reveals(state, reveals)


def lateral_batches[S: HiringHolder, E, L](
    state: S, rng: RngFactory, ctx: Ctx[S, E, L], *, stream: str
) -> tuple[S, tuple[L, ...]]:
    """Each open search that is not an intake produces a batch (`stream`, key (search id, n)).

    Draw order: batch size from key (search id, 0) [n = 0 is the batch's own draws], then for
    the n-th candidate (n from 1) in its own generator: level (from the role's mix unless the
    search names one), tier (when the search filters and the role draws one), the person (the
    game's generator), then the ask. A channel that closes after a batch closes."""
    logs: list[L] = []
    for search in [
        s for s in state.searches if s.status == "open" and not ctx.is_intake(s.channel)
    ]:
        channel = ctx.channel_terms(search.channel)
        batch_gen = rng.stream(state.turn, stream, search.id, 0)
        count = int(batch_gen.integers(int(channel.size.lo), int(channel.size.hi), endpoint=True))
        actor = _actor(state, search)
        threshold = channel.sociability_threshold
        if (
            actor is not None
            and threshold is not None
            and actor.personality[ctx.keys.sociability] >= threshold
        ):
            count += channel.sociability_bonus
        mix = ctx.level_mix(search.role)
        weights = ctx.tier_weights(search.role, search.tiers) if search.tiers else None
        first = state.next_id("person")
        people: list[tuple[Person, Cents]] = []
        for n in range(1, count + 1):
            gen = rng.stream(state.turn, stream, search.id, n)
            level = search.level or weighted_pick(gen, mix, list(mix))
            tier = None
            if weights is not None:
                tier = weighted_pick(gen, weights, list(search.tiers))
            person = ctx.new_person(state, gen, search, level, first + n - 1, tier, False)
            people.append((person, ask_cents(gen, person, state, search.entity_id, ctx)))
        state = new_candidates(
            state,
            search,
            people,
            list(channel.knowledge),
            state.turn + ctx.hiring.candidate_shelf_turns,
            rng,
            ctx,
        )
        if ctx.closes_after_batch(search.channel):
            state = with_search(state, replace(search, status="closed", closed_turn=state.turn))
        logs.append(
            _log(
                ctx,
                state.turn,
                search.entity_id,
                ctx.text.candidates_arrived,
                "search",
                search.id,
                count=count,
                role=ctx.role_label(search.role),
                channel=ctx.channel_label(search.channel),
                shelf=ctx.hiring.candidate_shelf_turns,
            )
        )
    return state, tuple(logs)


def intake_pools[S: HiringHolder, E, L](
    state: S, rng: RngFactory, ctx: Ctx[S, E, L], *, stream: str
) -> tuple[S, tuple[L, ...]]:
    """In the pool month, each open intake search draws its pool: for each of the game's
    keyed groups, `count` people from one generator (`stream`, the group's key), each
    person's draws in order, then their ask; the game may adjust each person (PT: the CHRO's
    campus programme). They stay until the intake's offer month; the search closes."""
    if not ctx.intake_pool_open(state):
        return state, ()
    logs: list[L] = []
    expires = ctx.intake_expires(state)
    for search in [s for s in state.searches if s.status == "open" and ctx.is_intake(s.channel)]:
        people: list[tuple[Person, Cents]] = []
        adjust = ctx.intake_adjuster(state, search)
        for group in ctx.intake_groups(state, search):
            gen = rng.stream(state.turn, stream, *group.key)
            for _ in range(group.count):
                person = ctx.new_person(
                    state,
                    gen,
                    search,
                    ctx.intake_level,
                    state.next_id("person") + len(people),
                    group.tier,
                    True,
                )
                if adjust is not None:
                    person = adjust(person)
                people.append((person, ask_cents(gen, person, state, search.entity_id, ctx)))
        state = new_candidates(state, search, people, list(ctx.intake_knowledge), expires, rng, ctx)
        state = with_search(state, replace(search, status="closed", closed_turn=state.turn))
        logs.append(
            _log(
                ctx,
                state.turn,
                search.entity_id,
                ctx.text.intake_pool,
                "search",
                search.id,
                count=len(people),
                role=ctx.role_label(search.role),
            )
        )
    return state, tuple(logs)


def trial_scouting[S: HiringHolder, E, L](state: S, ctx: Ctx[S, E, L]) -> S:
    """In each trial month, an entity learns its open intake candidates as a scouting month,
    with its best true scouting skill among active staff as scout (TST 4)."""
    if not ctx.trial_month(state):
        return state
    keys = ctx.keys
    skill_keys = frozenset(ctx.data.skill_keys)
    scouts: dict[int, float] = {}
    for e in state.employments:
        if e.status == "active":
            judgment = state.person(e.person_id).skills[keys.scouting]
            scouts[e.entity_id] = max(scouts.get(e.entity_id, 0.0), judgment)
    updated = []
    for c in state.candidates:
        if not ctx.is_intake(c.channel) or c.status != "open":
            continue
        reveal = state.reveal(c.entity_id, c.person_id)
        if reveal is not None:
            updated.append(
                apply_knowledge_action(
                    reveal,
                    keys.scouting_month,
                    scouts.get(c.entity_id, 0.0),
                    ctx.config,
                    turn=state.turn,
                    skill_keys=skill_keys,
                )
            )
    return with_reveals(state, updated)


def reset_energy[S: HiringHolder](state: S, energy_per_month: int) -> S:
    """The player's founder's energy resets for the new month (TST ADR-0014)."""
    founders = [p.id for p in state.people if p.is_founder]
    return with_person_states(
        state,
        [replace(state.person_state(pid), energy=energy_per_month) for pid in founders],
    )


def starting_pay[S: HiringHolder, E, L](state: S, ctx: Ctx[S, E, L]) -> S:
    """At a new game: every employment's salary at the entity's starting pay for the person,
    morale at its start for everyone but founding members, and the founder's energy if the
    game tracks energy (0.5: a context whose `energy_per_month` is 0 tracks none, and its
    founders get no energy record)."""
    for e in state.employments:
        person = state.person(e.person_id)
        salary = ctx.starting_salary(state, e.entity_id, person)
        state = with_employment(state, replace(e, salary_cents=salary))
    morale = [
        PersonState(person_id=p.id, morale=ctx.morale.start)
        for p in state.people
        if not p.founding_member
    ]
    state = with_person_states(state, morale)
    if ctx.energy_per_month <= 0:
        return state
    return reset_energy(state, ctx.energy_per_month)
