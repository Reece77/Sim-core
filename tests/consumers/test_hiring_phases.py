"""0.4's hiring phases and actions (SC-0015), run by all three fixture consumers on their own
state class through their own recruiting context: a year of searches, interviews, offers,
intakes, payroll, morale, departures and tag reveals repeats for a seed and differs across
seeds, every entry balances, morale stays in 0-100, tuples stay sorted, and each consumer's
rules (channels, intake, fees, extra terms) are the ones applied."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.hiring import actions, hook, phases
from simcore.hiring.context import SearchRequest
from simcore.hiring.formulas import monthly_salary_cents
from simcore.hiring.models import Candidate, PersonState, Search
from simcore.hiring.records import with_candidates, with_person_states, with_search
from simcore.hiring.rules import floor_cents, offer_preview
from simcore.kernel.errors import (
    InsufficientEnergyError,
    InterviewRequiredError,
    InvalidActionError,
    OfferExistsError,
    UnknownCandidateError,
    UnknownPersonError,
    UnknownSearchError,
)
from simcore.kernel.ledger import LedgerEntry
from simcore.kernel.log import LogItem
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.people.models import Employment, WorkMonth
from simcore.people.reveal import new_reveal_state
from tests.consumers.hiring_context import GAMES, FixtureRecruiting, HiringState, context

TABLE = StreamTable.build({"intake_x": 40})  # the intake pool's stream (the game's own)
LATERAL = {"pt_like": "recruiter", "tst_like": "referral", "plaza_like": "word_of_mouth"}


def _founded(game: str, seed: int) -> tuple[HiringState, FixtureRecruiting, RngFactory]:
    """Turn 0: a founder (1) and two staff (2, 3) on entity 1's books, known to it."""
    ctx = context(game)
    rng = RngFactory(seed, TABLE)
    shape = ctx.game.shape
    state = HiringState(turn=0)
    seed_search = Search(0, 1, shape.role, "seed", 1, 0)
    people = []
    for pid in (1, 2, 3):
        gen = rng.stream(0, "people_gen", 0, pid)
        p = ctx.new_person(state, gen, seed_search, shape.levels[-1], pid, None, False)
        if pid == 1:
            p = replace(p, is_founder=True, founding_member=True)
        people.append(p)
    jobs = tuple(Employment(id=p.id, person_id=p.id, entity_id=1, start_turn=0) for p in people)
    reveals = tuple(
        new_reveal_state(
            observer_id=1, person=p, turn=0, rng=rng, data=ctx.data, balance=ctx.config
        )
        for p in people
    )
    state = HiringState(turn=0, people=tuple(people), employments=jobs, reveals=reveals)
    return phases.starting_pay(state, ctx), ctx, rng


def _draws(rng: RngFactory, turn: int, seq: int):  # type: ignore[no-untyped-def]
    return lambda: rng.stream(turn, "actions", seq)


def _play(game: str, seed: int, months: int = 14) -> tuple[HiringState, list[object]]:
    """A year and a bit: the founder hires through a lateral channel (and the intake, if the
    game has one), interviewing everyone and offering each candidate their ask."""
    state, ctx, rng = _founded(game, seed)
    out: list[object] = []
    balances: dict[tuple[int, str, str], int] = {(1, "1000_cash", "USD"): 10**9}
    shape = ctx.game.shape
    seq = 0
    for t in range(months):
        state = replace(state, turn=t)
        state, left = phases.end_notices(state, ctx, ctx.text)
        state, entries, resolved = phases.resolve_offers(state, rng, ctx, stream="hiring")
        state, started = phases.start_signed(state, ctx)
        pay_entries, pay_logs = phases.payroll(state, ctx)
        work = {pid: WorkMonth(pid, other_tenths=1500 + 40 * pid) for pid in state.staff_ids(1)}
        state, gone = phases.morale_and_departures(
            state, rng, ctx, work, morale_stream="morale", resign_stream="resign"
        )
        state, tags = phases.monthly_tag_reveals(state, rng, ctx, stream="tags")
        state = phases.apply_scale(state, ctx.scale_pay)
        # the player's month
        if not any(s.status == "open" and s.channel == LATERAL[game] for s in state.searches):
            request = SearchRequest(shape.role, LATERAL[game], place="uptown" if t == 0 else None)
            state = actions.open_search(state, ctx, 1, request, balances).state
        if ctx.game.intake is not None and t == 1:
            request = SearchRequest(shape.role, ctx.game.intake)
            state = actions.open_search(state, ctx, 1, request, balances).state
        for view in hook.candidate_views(state, 1, ctx.is_intake):
            seq += 1
            try:
                if not view.interviewed:
                    done = actions.check_candidate(
                        state, ctx, 1, view.candidate_id, "interview", _draws(rng, t, seq)
                    )
                    state, out = done.state, [*out, *done.log]
                if view.offer_allowed and view.pending_offer_id is None:
                    state = actions.make_offer(
                        state, ctx, 1, view.candidate_id, view.ask_cents
                    ).state
            except InsufficientEnergyError:
                break
        state = phases.expire_candidates(state)
        state, batches = phases.lateral_batches(state, rng, ctx, stream="people_gen")
        state, pools = phases.intake_pools(state, rng, ctx, stream="intake_x")
        state = phases.trial_scouting(state, ctx)
        state = phases.reset_energy(state, ctx.energy_per_month)
        out += [*left, *entries, *resolved, *started, *pay_entries, *pay_logs, *gone, *tags]
        out += [*batches, *pools]
    return state, out


def _sorted(state: HiringState) -> bool:
    return (
        [p.id for p in state.people] == sorted({p.id for p in state.people})
        and [e.id for e in state.employments] == sorted({e.id for e in state.employments})
        and [c.person_id for c in state.candidates]
        == sorted({c.person_id for c in state.candidates})
        and [o.id for o in state.offers] == sorted({o.id for o in state.offers})
        and [s.id for s in state.searches] == sorted({s.id for s in state.searches})
        and [ps.person_id for ps in state.person_states]
        == sorted({ps.person_id for ps in state.person_states})
    )


@pytest.mark.parametrize("game", sorted(GAMES))
def test_a_year_of_hiring_repeats_for_a_seed_and_keeps_its_invariants(game: str) -> None:
    state, out = _play(game, 5)
    assert (state, out) == _play(game, 5)
    assert (state, out) != _play(game, 6)
    assert _sorted(state)
    entries = [x for x in out if isinstance(x, LedgerEntry)]
    logs = [x for x in out if isinstance(x, LogItem)]
    assert entries and logs
    for e in entries:  # balanced by construction; the memo and accounts are the game's
        assert sum(line.amount for line in e.lines) == 0
    assert all(0 <= ps.morale <= 100 for ps in state.person_states if ps.morale is not None)
    hired = [o for o in state.offers if o.status == "accepted"]
    assert hired, "someone accepted their ask"
    kinds = Counter(x.kind for x in logs)
    assert kinds["candidates_arrived"] >= 1 and kinds["bonuses_paid"] == 1
    assert state.notes == ("1:uptown",)  # the game recorded where its first search hires
    fees = [e for e in entries if e.memo.startswith("Placement fee")]
    lateral_hires = [
        o for o in hired if (c := state.candidate(o.candidate_id)) and c.channel == LATERAL[game]
    ]
    assert bool(fees) == (GAMES[game].fee_channel is not None and bool(lateral_hires))


@pytest.mark.parametrize("game", ["pt_like", "plaza_like"])
def test_an_intake_draws_its_pool_by_group_signs_and_starts_later(game: str) -> None:
    state, out = _play(game, 3, months=12)
    ctx = context(game)
    intake = [c for c in state.candidates if c.channel == ctx.game.intake]
    groups = len(ctx.intake_groups(state, Search(9, 1, "r", "x", 1, 3)))
    assert len(intake) == 2 * groups  # two a group, drawn in April
    assert {c.created_turn for c in intake} == {3}
    signed = [
        o for o in state.offers if o.status == "accepted" and state.candidate(o.candidate_id)
        and state.candidate(o.candidate_id).channel == ctx.game.intake  # type: ignore[union-attr]
    ]  # fmt: skip
    assert signed and all(o.start_turn == o.resolved_turn + 4 for o in signed)  # type: ignore[operator]
    started = [x for x in out if isinstance(x, LogItem) and x.kind == "intake_started"]
    assert len(started) == len([o for o in signed if o.start_turn < 12])
    # trial months scouted the pool: narrower than a fresh record
    rv = state.reveal(1, intake[0].person_id)
    assert rv is not None and rv.attributes


def test_the_acceptance_draw_is_the_callers_stream_keyed_by_offer() -> None:
    state, ctx, rng = _founded("tst_like", 8)
    state, _ = phases.lateral_batches(
        with_search(state, Search(1, 1, "engineer", "job_post", 1, 0)),
        rng,
        ctx,
        stream="people_gen",
    )
    cand = state.candidates[0]
    state = actions.check_candidate(
        state, ctx, 1, cand.person_id, "interview", lambda: rng.stream(0, "actions", 1)
    ).state
    state = actions.make_offer(state, ctx, 1, cand.person_id, cand.ask_cents).state
    offer = state.offers[0]
    state = replace(state, turn=1)
    after, _, _ = phases.resolve_offers(state, rng, ctx, stream="hiring")
    person = state.person(cand.person_id)
    from simcore.hiring.formulas import acceptance_probability, offer_score, pitch

    score = offer_score(
        ratio=1.0,
        matching_interests=ctx.favoured_interests(person),
        risk_appetite=person.personality["ambition"],
        offer=ctx.hiring.offer,
        prestige=0.0,
        pitch=pitch(state.person(1).skills["leadership"], ctx.hiring) + 0.1,
    )
    draw = float(rng.stream(1, "hiring", offer.id).random())
    expected = "accepted" if draw < acceptance_probability(score, ctx.hiring.offer) else "declined"
    assert after.offers[0].status == expected


def test_actions_check_their_rules_in_order() -> None:
    state, ctx, rng = _founded("pt_like", 2)
    balances: dict[tuple[int, str, str], int] = {}
    with pytest.raises(UnknownPersonError):
        actions.open_search(state, ctx, 99, SearchRequest("corporate", "recruiter"), balances)
    with pytest.raises(InvalidActionError):
        actions.open_search(state, ctx, 1, SearchRequest("corporate", "nowhere"), balances)
    state = actions.open_search(
        state, ctx, 1, SearchRequest("corporate", "recruiter", tiers=("top", "top")), balances
    ).state
    assert state.searches[0].tiers == ("top",)
    state, _ = phases.lateral_batches(state, rng, ctx, stream="people_gen")
    assert {state.person(c.person_id).tier for c in state.candidates} == {"top"}
    assert state.searches[0].status == "closed"  # a one-batch channel
    cand = state.candidates[0].person_id
    with pytest.raises(InterviewRequiredError):
        actions.make_offer(state, ctx, 1, cand, 100)
    state = actions.check_candidate(
        state, ctx, 1, cand, "interview", lambda: rng.stream(0, "actions", 1)
    ).state
    with pytest.raises(InvalidActionError, match="positive"):
        actions.make_offer(state, ctx, 1, cand, 0)
    state = actions.make_offer(state, ctx, 1, cand, 100).state
    with pytest.raises(OfferExistsError):
        actions.make_offer(state, ctx, 1, cand, 100)
    state = actions.withdraw_offer(state, ctx, 1, state.offers[0].id).state
    assert state.offers[0].status == "withdrawn" and state.candidate(cand).status == "open"  # type: ignore[union-attr]
    with pytest.raises(UnknownCandidateError):
        actions.check_candidate(
            state, ctx, 1, 999, "reference_check", lambda: rng.stream(0, "actions", 2)
        )
    with pytest.raises(UnknownSearchError):
        actions.close_search(state, ctx, 1, state.searches[0].id)  # already closed
    with pytest.raises(InvalidActionError, match="lag pays"):
        actions.set_pay_policy(state, ctx, 1, "lag", 7000)
    state = actions.set_pay_policy(state, ctx, 1, "lead", 11_000).state
    assert state.policy.pct_bp == 11_000
    with pytest.raises(InvalidActionError, match="founder"):
        actions.lay_off(state, ctx, 2, 1)
    drained = with_person_states(state, [PersonState(1, energy=0)])
    with pytest.raises(InsufficientEnergyError):
        actions.scout(drained, ctx, 1, state.searches[0].id)


def test_lay_off_pays_severance_and_costs_everyone_else_morale() -> None:
    state, ctx, _ = _founded("tst_like", 4)
    before = state.person_state(3).morale
    out = actions.lay_off(state, ctx, 1, 2)
    salary = state.employment_of(2).salary_cents  # type: ignore[union-attr]
    (entry,) = out.entries
    assert entry.lines[0].amount == monthly_salary_cents(salary) * 2
    assert out.state.employment_of(2).status == "notice"  # type: ignore[union-attr]
    assert out.state.person_state(3).morale == before + ctx.morale.layoff_penalty  # type: ignore[operator]
    assert out.log[0].kind == "laid_off"


def test_the_offer_preview_reads_what_the_entity_knows() -> None:
    state, ctx, rng = _founded("pt_like", 6)
    state = with_search(state, Search(1, 1, "corporate", "recruiter", 1, 0))
    state, _ = phases.lateral_batches(state, rng, ctx, stream="people_gen")
    cand = state.candidates[0]
    low = offer_preview(state, ctx, cand, cand.ask_cents // 2)
    assert low.hint == "unlikely" and low.floor_cents == floor_cents(cand.ask_cents, 0.85)
    assert offer_preview(state, ctx, cand, cand.ask_cents * 2, actor_id=1).ratio == 2.0


def test_payroll_posts_the_games_cost_lines_and_a_year_end_bonus() -> None:
    state, ctx, _ = _founded("plaza_like", 7)
    entries, logs = phases.payroll(state, ctx)
    (costs,) = entries
    tally = phases.payroll_tally(state, ctx, 1)
    assert tally.heads == 3 and costs.memo == "Monthly costs: Salaries, Benefits, Rent"
    assert costs.lines[-1].amount == -(tally.salary("5000_salaries") + tally.benefits + 3_000_00)
    december = replace(state, turn=11)
    entries, logs = phases.payroll(december, ctx)
    assert entries[1].memo == "Year-end bonuses (3)" and logs[0].kind == "bonuses_paid"


@settings(max_examples=60, deadline=None)
@given(rows=st.lists(st.tuples(st.integers(1, 40), st.floats(0, 100)), min_size=1, max_size=12))
def test_upserts_keep_tuples_sorted_and_unique(rows: list[tuple[int, float]]) -> None:
    state = HiringState(turn=0)
    for pid, m in rows:
        state = with_person_states(state, [PersonState(pid, morale=m)])
        state = with_candidates(state, [Candidate(pid, 1, 1, "c", 1, 0, 3)])
    keys = [ps.person_id for ps in state.person_states]
    assert keys == sorted({pid for pid, _ in rows}) == [c.person_id for c in state.candidates]
    last = {pid: m for pid, m in rows}
    assert all(ps.morale == last[ps.person_id] for ps in state.person_states)


@settings(max_examples=25, deadline=None)
@given(seed=st.integers(1, 10_000), game=st.sampled_from(sorted(GAMES)))
def test_morale_stays_in_range_and_the_books_balance(seed: int, game: str) -> None:
    state, out = _play(game, seed, months=4)
    assert all(0 <= ps.morale <= 100 for ps in state.person_states if ps.morale is not None)
    for e in out:
        if isinstance(e, LedgerEntry):
            assert sum(line.amount for line in e.lines) == 0
    assert _sorted(state)
