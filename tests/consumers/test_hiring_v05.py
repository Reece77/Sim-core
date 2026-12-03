"""0.5's hiring changes (SC-0019), run by all three fixture consumers on their own state and
context: the resignation's end reason from the context's text, founder energy only for a game
that tracks it, the actor on the open-search request, the opt-in retirement of never-hired
recruits, and the optional `WorkedHoursRule`. Each default keeps 0.4's results."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.hiring import actions, phases
from simcore.hiring.context import HiringText, SearchRequest, WorkedHoursRule
from simcore.hiring.models import Offer, Search
from simcore.hiring.records import with_offer, with_search
from simcore.kernel.errors import InvalidActionError
from simcore.people.models import Employment, WorkMonth
from tests.consumers.hiring_context import GAMES, FixtureRecruiting, HiringState, Resign
from tests.consumers.test_hiring_phases import LATERAL, _founded, _play

GAME_NAMES = sorted(GAMES)


class _Restless(FixtureRecruiting):
    """Everyone who may resign does: the market pulls without limit and nothing caps it."""

    resign = Resign(cap_bp=10_000)

    def market_pull(self, state: HiringState) -> float:
        return 1e9


class _Deserting(_Restless):
    text = HiringText(resign_reason="deserted", resigned="member_deserted")


class _NoEnergy(FixtureRecruiting):
    energy_per_month = 0


class _SponsorCheck(FixtureRecruiting):
    """A check that reads the actor: only person 1 may open a search."""

    seen: list[int | None]

    def check_search(self, state, entity_id, request, balances):  # type: ignore[no-untyped-def]
        self.seen.append(request.actor_id)
        if request.actor_id != 1:
            raise InvalidActionError("only the founder sponsors a search")
        super().check_search(state, entity_id, request, balances)


class _AllHours(FixtureRecruiting):
    """Every hour counts toward morale, area or not (Plaza's reading before PL-M3a's areas)."""

    def worked_tenths(self, work: WorkMonth) -> int:
        return phases.area_worked_tenths(work) + work.other_tenths


def _as(cls: type[FixtureRecruiting], game: str) -> FixtureRecruiting:
    ctx = cls(GAMES[game])
    if isinstance(ctx, _SponsorCheck):
        ctx.seen = []
    return ctx


def _resign_all(game: str, ctx: FixtureRecruiting) -> HiringState:
    state, _, rng = _founded(game, 11)
    state = replace(state, turn=1)
    state, _ = phases.morale_and_departures(
        state, rng, ctx, {}, morale_stream="morale", resign_stream="resign"
    )
    return state


@pytest.mark.parametrize("game", GAME_NAMES)
def test_a_resignation_ends_with_the_contexts_reason(game: str) -> None:
    default = _resign_all(game, _as(_Restless, game))
    ours = _resign_all(game, _as(_Deserting, game))
    left = [e for e in default.employments if e.status == "notice"]
    assert left and {e.end_reason for e in left} == {"resigned"}  # 0.4's word by default
    assert {e.end_reason for e in ours.employments if e.status == "notice"} == {"deserted"}
    # nothing else differs: same people leave, at the same turn
    assert [replace(e, end_reason="x") for e in default.employments] == [
        replace(e, end_reason="x") for e in ours.employments
    ]


@pytest.mark.parametrize("game", GAME_NAMES)
def test_starting_pay_gives_founders_energy_only_if_the_game_tracks_it(game: str) -> None:
    tracked, ctx, _ = _founded(game, 3)
    assert tracked.person_state(1).energy == ctx.energy_per_month
    untracked = phases.starting_pay(replace(tracked, person_states=()), _as(_NoEnergy, game))
    assert untracked.person_state(1).energy is None
    assert [ps for ps in tracked.person_states if ps.person_id != 1] == [
        ps for ps in untracked.person_states if ps.person_id != 1
    ]  # salaries and morale as before
    assert untracked.employments == tracked.employments


@pytest.mark.parametrize("game", GAME_NAMES)
def test_check_search_sees_the_actor(game: str) -> None:
    state, _, _ = _founded(game, 2)
    ctx = _as(_SponsorCheck, game)
    role = GAMES[game].shape.role
    out = actions.open_search(state, ctx, 1, SearchRequest(role, LATERAL[game]), {})
    assert ctx.seen == [1] and out.state.searches[0].actor_id == 1
    with pytest.raises(InvalidActionError, match="sponsors"):
        actions.open_search(state, ctx, 2, SearchRequest(role, LATERAL[game]), {})
    with pytest.raises(InvalidActionError, match="names actor 3"):
        actions.open_search(state, ctx, 2, SearchRequest(role, LATERAL[game], actor_id=3), {})
    # a request naming the acting person is the same as one naming none
    named = actions.open_search(state, ctx, 1, SearchRequest(role, LATERAL[game], actor_id=1), {})
    assert named.state == out.state


@pytest.mark.parametrize("game", GAME_NAMES)
def test_hours_count_as_the_context_says(game: str) -> None:
    state, ctx, _ = _founded(game, 4)
    e, person = phases.employees(state)[-1]
    work = WorkMonth(person.id, area_tenths=(("a", 600),), other_tenths=900)
    assert not isinstance(ctx, WorkedHoursRule)
    assert isinstance(_as(_AllHours, game), WorkedHoursRule)
    target = ctx.hours_target(person)
    assert phases.hours_ratio(work, target) == phases.hours_ratio(work, target, worked_tenths=600)
    default = phases.morale_terms(state, ctx, e, person, work)
    every = phases.morale_terms(state, _as(_AllHours, game), e, person, work)
    assert default == phases.morale_terms(state, ctx, e, person, replace(work, other_tenths=0))
    if target:
        assert every != default  # 1,500 hours a month count, not 600


# --- Retiring never-hired recruits (opt-in) ---------------------------------------------------


def _pool(game: str, seed: int) -> HiringState:
    """A year of hiring, then six quiet months in which the pool expires."""
    state, _ = _play(game, seed, months=12)
    for t in range(12, 18):
        state = phases.expire_candidates(replace(state, turn=t))
    return state


def _retirable(state: HiringState, after: int) -> set[int]:
    offered = {o.candidate_id for o in state.offers}
    employed = {e.person_id for e in state.employments}
    top = max(p.id for p in state.people)
    return {
        c.person_id
        for c in state.candidates
        if c.status == "expired"
        and c.resolved_turn is not None
        and c.resolved_turn + after <= state.turn
        and c.person_id not in offered | employed
        and c.person_id != top
    }


@pytest.mark.parametrize("game", GAME_NAMES)
def test_retire_unhired_drops_only_never_hired_recruits(game: str) -> None:
    state = _pool(game, 5)
    after, retired = phases.retire_unhired(state, after_months=3)
    assert retired and set(retired) == _retirable(state, 3)
    assert list(retired) == sorted(retired)
    gone = set(retired)
    assert not gone & {p.id for p in after.people}
    assert not gone & {c.person_id for c in after.candidates}
    assert not gone & {ps.person_id for ps in after.person_states}
    assert not gone & {r.person_id for r in after.reveals}
    assert after.employments == state.employments and after.offers == state.offers
    assert after.searches == state.searches
    assert after.next_id("person") == state.next_id("person")  # ids are never reused
    # the rest is unchanged, record for record
    assert [p for p in state.people if p.id not in gone] == list(after.people)
    # a second call finds nothing more; a longer wait retires fewer
    assert phases.retire_unhired(after, after_months=3) == (after, ())
    assert set(phases.retire_unhired(state, after_months=5)[1]) <= gone


@pytest.mark.parametrize("game", GAME_NAMES)
def test_retirement_is_off_unless_called_and_keeps_offered_and_top(game: str) -> None:
    state = _pool(game, 7)
    assert phases.retire_unhired(state, after_months=10**6) == (state, ())
    expired = [c for c in state.candidates if c.status == "expired"]
    victim = expired[0]
    offer = Offer(
        id=state.next_id("offer"),
        entity_id=1,
        candidate_id=victim.person_id,
        salary_cents=1,
        actor_id=1,
        made_turn=0,
        start_turn=0,
        status="withdrawn",
        resolved_turn=0,
    )
    _, retired = phases.retire_unhired(with_offer(state, offer), after_months=0)
    assert victim.person_id not in retired  # an offer was made: they stay with it
    with pytest.raises(ValueError):
        phases.retire_unhired(state, after_months=-1)


def test_the_newest_person_stays_so_ids_do_not_repeat() -> None:
    state, ctx, rng = _founded("tst_like", 9)
    state = with_search(state, Search(1, 1, "engineer", "job_post", 1, 0))
    state, _ = phases.lateral_batches(state, rng, ctx, stream="people_gen")
    state = phases.expire_candidates(replace(state, searches=(), turn=2))
    state = replace(state, turn=40)
    top = max(p.id for p in state.people)
    after, retired = phases.retire_unhired(state, after_months=1)
    assert top not in retired and len(retired) == len(state.candidates) - 1
    assert after.next_id("person") == top + 1


@settings(max_examples=20, deadline=None)
@given(seed=st.integers(1, 5_000), game=st.sampled_from(GAME_NAMES), after=st.integers(0, 12))
def test_retirement_never_touches_hired_or_offered_people(seed: int, game: str, after: int) -> None:
    state = _pool(game, seed)
    new, retired = phases.retire_unhired(state, after_months=after)
    kept = {p.id for p in new.people}
    assert set(retired) == _retirable(state, after)
    assert {e.person_id for e in state.employments} <= kept
    assert {o.candidate_id for o in state.offers} <= kept
    assert new.next_id("person") == state.next_id("person")
    assert len(new.people) + len(retired) == len(state.people)
    assert all(isinstance(e, Employment) for e in new.employments)
