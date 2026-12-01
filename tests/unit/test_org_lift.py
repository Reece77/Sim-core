"""0.4's org lift: the seat score and effect within their clamps, the quality and pitch odds
within theirs, the leadership tuples kept sorted, guardrails validated, the authority draw
seeded on the stream its caller names, pitches settled and scored, plans' hires counted, and
the org's general rules."""

from __future__ import annotations

from dataclasses import dataclass, replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from simcore.kernel.errors import (
    InvalidActionError,
    OneOffError,
    OrgRuleError,
    RegistryError,
    SimError,
    UnknownPlanError,
    UnknownSeatError,
    UnknownUnitError,
)
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.org.actions import (
    clean_name,
    close,
    find_active_unit,
    find_live_plan,
    leader_rules,
    members_of,
    new_plan,
    new_unit,
    pause_plans_where,
    place_member,
    raise_morale_points,
    record_hire,
)
from simcore.org.authority import (
    ActingHolder,
    Applied,
    AuthorityKinds,
    Draws,
    HolderMonth,
    decision_payload,
    right_chance,
    run_holders,
)
from simcore.org.delegates import activity_text, plan_offer_salary
from simcore.org.models import HiringPlan, OrgState, OrgUnit, PlanActivity
from simcore.org.pitches import (
    PitchCandidate,
    case_spread,
    decline_drop,
    decline_pitch,
    make_pitch,
    pitch_chance,
    pitch_record,
    quarter_start,
    settle_pitch,
)
from simcore.org.reports import quarter_decisions, quarter_end
from simcore.org.seat_models import (
    LeadershipState,
    Pitch,
    SeatAuthority,
    SeatDecision,
    keep_decisions,
    put_authority,
    put_holder,
    with_pitch,
)
from simcore.org.seats import (
    AuthorityDef,
    Guardrail,
    SeatSchema,
    SeatsSchema,
    committee_effect,
    find_seat,
    fit_band_of,
    merged_guardrails,
    score_effect,
    seat_position,
)
from tests.consumers.test_org import Terms

TABLE = StreamTable.build({"seat_t": 50})


@dataclass(frozen=True)
class ScoreTerms:
    vacant_effect: float = -0.5
    score_mid: float = 10
    score_span: float = 8
    effect_range: tuple[float, float] = (-0.5, 1.0)
    fit_bands: tuple[float, ...] = (8, 11, 14)


@dataclass(frozen=True)
class Quality:
    base: float = 0.55
    per_score: float = 0.03
    min: float = 0.6
    max: float = 0.98


@dataclass(frozen=True)
class PitchTerms:
    base: float = 0.3
    per_ambition: float = 0.05
    chance_clamp: tuple[float, float] = (0.05, 0.95)
    record_months: int = 6
    spread_base: float = 0.2
    spread_per_point: float = 0.03
    spread_clamp: tuple[float, float] = (0.1, 0.6)
    decline_morale: float = 3
    decline_morale_high_ego: float = 6
    high_ego: float = 15


SEAT = SeatSchema(
    key="chief",
    label="Chief",
    short="C",
    stage=1,
    who="anyone",
    slots="one",
    weights={"craft": 0.25, "ambition": 0.75},
    effect="e",
    authority=AuthorityDef(
        does="acts", guardrails=(Guardrail(key="cap", label="Cap", default=2, min=0, max=4),)
    ),
)


@given(st.floats(1, 20))
def test_the_seat_effect_stays_within_its_range(score: float) -> None:
    e = score_effect(score, ScoreTerms())
    assert -0.5 <= e <= 1.0
    assert fit_band_of(score, ScoreTerms().fit_bands) in ("weak", "fair", "good", "strong")


@given(st.lists(st.floats(-0.5, 1.0), max_size=9), st.integers(0, 5))
def test_a_committees_effect_is_a_mean_within_the_range(values: list[float], least: int) -> None:
    e = committee_effect(values, least, -0.5)
    assert -0.5 - 1e-9 <= e <= 1.0 + 1e-9
    assert committee_effect([], 0, -0.5) == 0.0


@given(st.floats(-50, 80), st.floats(-1, 1))
def test_the_odds_stay_within_their_clamps(score: float, bonus: float) -> None:
    assert 0.6 <= right_chance(score, Quality(), bonus) <= 0.98
    t = PitchTerms()
    assert 0.05 <= pitch_chance(score, t) <= 0.95
    assert 0.1 <= case_spread(score, t) <= 0.6
    assert decline_drop(score, t) in (3, 6)


@given(
    st.lists(
        st.tuples(
            st.integers(1, 3),
            st.sampled_from("abc"),
            st.integers(0, 3),
            st.integers(1, 9) | st.none(),
        ),
        max_size=20,
    )
)
def test_holders_and_authorities_stay_sorted(moves: list[tuple[int, str, int, int | None]]) -> None:
    ls = LeadershipState()
    for entity, seat, slot, pid in moves:
        ls = put_holder(ls, entity, seat, slot, pid, 0)
        ls = put_authority(ls, SeatAuthority(entity, seat, slot, pid is not None))
        if pid is None:
            assert ls.holder(entity, seat, slot) is None
        else:
            assert ls.holder(entity, seat, slot).person_id == pid  # type: ignore[union-attr]
    keys = [(h.entity_id, h.seat, h.slot) for h in ls.holders]
    assert keys == sorted(set(keys))
    akeys = [(a.entity_id, a.seat, a.slot) for a in ls.authorities]
    assert akeys == sorted(set(akeys))


def _pitch(pid: int, **kw: object) -> Pitch:
    pick = PitchCandidate(1.0, "k", "t", "w", 50, 100, (("b", 2), ("a", 1)))
    return replace(make_pitch(pid, 1, "chief", 0, 9, 3, pick, 0.25), **kw)  # type: ignore[arg-type]


def test_pitches_stay_sorted_and_the_next_id_moves_past_them() -> None:
    ls = with_pitch(with_pitch(LeadershipState(), _pitch(4)), _pitch(2))
    assert [p.id for p in ls.pitches] == [2, 4] and ls.next_pitch_id == 5
    p = ls.pitches[0]
    assert (p.low, p.central, p.high) == (75, 100, 125)
    assert p.with_param("c", 3).params == (("a", 1), ("b", 2), ("c", 3))
    assert p.with_param("a", 7).param("a") == 7


def test_guardrails_are_validated_and_merged() -> None:
    assert merged_guardrails(SEAT, (("cap", 1),), ()) == (("cap", 1),)
    assert merged_guardrails(SEAT, None, [("cap", 4)]) == (("cap", 4),)
    with pytest.raises(InvalidActionError):
        merged_guardrails(SEAT, None, [("cap", 5)])
    with pytest.raises(InvalidActionError):
        merged_guardrails(SEAT, None, [("other", 1)])
    data = SeatsSchema(seats=(SEAT,))
    assert seat_position(data.seats, "chief") == 0 and find_seat(data.seats, "chief") is SEAT
    with pytest.raises(UnknownSeatError):
        seat_position(data.seats, "nobody")
    with pytest.raises(ValueError):
        SeatsSchema(seats=(SEAT, SEAT))


def test_decisions_are_kept_for_their_months_only() -> None:
    old = SeatDecision(1, 1, "chief", 0, 9, "k", "did")
    ls = LeadershipState(decisions=(old,))
    assert keep_decisions(ls, 2, (), 3) is ls  # nothing changes: the same object
    new = SeatDecision(5, 1, "chief", 0, 9, "k", "did again", mistake=True)
    kept = keep_decisions(ls, 5, (new,), 3)
    assert kept.decisions == (new,)
    assert quarter_decisions(kept, 9, 5) == ["did again"]
    assert decision_payload(new)["source"] == "seat" and decision_payload(new)["mistake"]


@dataclass(frozen=True, slots=True)
class Act:
    kind: str


@dataclass(frozen=True, slots=True)
class S:
    turn: int
    acts: tuple[str, ...] = ()
    energy: int | None = 7


class E:
    def energy(self, state: S, person_id: int) -> int | None:
        return state.energy

    def set_energy(self, state: S, person_id: int, energy: int | None) -> S:
        return replace(state, energy=energy)


def _kinds() -> AuthorityKinds[S, Act, int, str]:
    kinds: AuthorityKinds[S, Act, int, str] = AuthorityKinds(frozenset({"big"}))

    def go(state: S, a: Act, draws: Draws) -> Applied[S, int, str]:
        assert state.energy == 40  # the month's energy, not the holder's own
        return Applied(replace(state, acts=(*state.acts, a.kind)), (int(draws().integers(9)),))

    kinds.register("small", go)
    return kinds


def test_the_kinds_registry_refuses_one_offs() -> None:
    kinds = _kinds()
    with pytest.raises(RegistryError):
        kinds.register("big", lambda s, a, d: Applied(s))
    with pytest.raises(RegistryError):
        kinds.register("small", lambda s, a, d: Applied(s))
    rng = RngFactory(1, TABLE)
    for kind in ("big", "unknown"):
        with pytest.raises(OneOffError):
            kinds.apply(S(0), Act(kind), lambda: rng.stream(0, "seat_t"))
    assert kinds.kinds == frozenset({"small"}) and kinds.one_off == frozenset({"big"})


def test_holders_draw_the_named_stream_first_and_get_back_their_energy() -> None:
    auth = SeatAuthority(1, "chief", 0, True)
    holder = ActingHolder(SEAT, 0, 9, auth)
    seen: list[bool] = []

    def rule(h: HolderMonth[S, Act, int, str, SeatSchema]) -> None:
        seen.append(h.right)
        assert h.rail("cap") == 2
        h.act(Act("small"), "did", mistake=not h.right)
        h.act(Act("big"), "never")  # refused: not recorded

    run = run_holders(
        S(4),
        turn=4,
        entity_id=1,
        holders=[holder],
        rules={"chief": rule},
        kinds=_kinds(),
        rng=RngFactory(3, TABLE),
        stream="seat_t",
        seat_position=lambda k: 2,
        chance=lambda st, h: 0.5,
        energy=E(),
        energy_per_month=40,
    )
    gen = RngFactory(3, TABLE).stream(4, "seat_t", 2, 1, 0)
    right = float(gen.random()) < 0.5
    assert seen == [right]
    assert run.entries == (int(gen.integers(9)),)  # the act's draw follows on the generator
    assert run.state.acts == ("small",) and run.state.energy == 7
    assert [d.action for d in run.decisions] == ["small"]
    assert run.decisions[0].mistake is (not right)


def test_settling_a_pitch_approves_or_fails_it() -> None:
    class Access:
        def leadership(self, state: S) -> LeadershipState:
            return self.ls

        def with_leadership(self, state: S, ls: LeadershipState) -> S:
            self.ls = ls
            return state

        ls = LeadershipState()

    access = Access()
    p = _pitch(1)
    access.ls = with_pitch(access.ls, p)

    def boom(st: S, pitch: Pitch) -> tuple[S, tuple[int, ...], tuple[str, ...]]:
        raise SimError("no")

    out = settle_pitch(S(3), access, p, 3, boom)
    assert out.error == "no" and access.ls.pitch(1).status == "failed"  # type: ignore[union-attr]
    ok = settle_pitch(S(3), access, p, 3, lambda st, q: (st, (5,), ("ok",)))
    assert ok.pitch.status == "approved" and ok.entries == (5,) and ok.log == ("ok",)
    decline_pitch(S(3), access, p, 4)
    assert access.ls.pitch(1).status == "declined"  # type: ignore[union-attr]
    scored = (replace(p, outcome="hit"), replace(p, id=2, outcome="miss"), replace(p, id=3))
    assert pitch_record(scored, 9) == (1, 1)
    assert [m for m in range(1, 13) if quarter_start(m)] == [1, 4, 7, 10]
    assert [m for m in range(1, 13) if quarter_end(m)] == [3, 6, 9, 12]


def _unit(uid: int, parent: int | None = None, leader: int | None = None) -> OrgUnit:
    return OrgUnit(
        id=uid,
        entity_id=1,
        kind="k",
        name=f"U{uid}",
        parent_id=parent,
        leader_id=leader,
        created_turn=0,
    )


def test_the_orgs_general_rules() -> None:
    org = new_unit(new_unit(OrgState(), _unit(1)), _unit(2, 1))
    assert org.next_unit_id == 3 and find_active_unit(org, 1, 2).parent_id == 1
    with pytest.raises(UnknownUnitError):
        find_active_unit(org, 2, 1)
    org = place_member(place_member(org, 5, 1), 4, 1)
    assert [m.person_id for m in org.members] == [4, 5]
    assert members_of(org, 1, lambda pid: pid != 4) == (5,)
    with pytest.raises(OrgRuleError):
        clean_name(org, 1, "  u1 ")
    assert clean_name(org, 1, " New   name ") == "New name"
    with pytest.raises(OrgRuleError):
        leader_rules(org, org.units[0], 7)  # not a member
    with pytest.raises(OrgRuleError):
        leader_rules(org, org.units[0], None)  # nobody to remove
    leader_rules(org, org.units[0], 5)
    plan = HiringPlan(
        id=1,
        entity_id=1,
        owner_id=5,
        unit_id=1,
        role="r",
        target=2,
        channel="any",
        ratio_bp=10_000,
        created_turn=0,
    )
    org = new_plan(org, plan)
    assert find_live_plan(org, 1, 1) == plan
    with pytest.raises(UnknownPlanError):
        find_live_plan(close(org, plan, 3), 1, 1)
    paused = pause_plans_where(org, lambda p: p.owner_id != 5)
    assert paused.plans[0].status == "paused"
    once = record_hire(plan, 8)
    assert record_hire(once, 8) is once
    assert record_hire(once, 3) == replace(plan, hired=2, hires=(3, 8), status="filled")


@dataclass(frozen=True)
class RaiseTerms(Terms):
    pay_cut_morale: float = -10
    raise_cooldown_turns: int = 12
    raise_morale: float = 3


def test_the_raise_morale_and_the_delegates_text() -> None:
    t = RaiseTerms()
    assert raise_morale_points(100, 90, None, 5, t) == -10
    assert raise_morale_points(100, 105, None, 5, t) == 3
    assert raise_morale_points(100, 105, 0, 5, t) == 0.0
    assert plan_offer_salary(1001, 15_000) == 1502  # half to even
    a = PlanActivity(turn=0, searches=1, interviews=4, offers=2)
    assert activity_text(a, "analyst") == (
        "opened a new search, interviewed 4 analysts and made 2 offers"
    )
    assert activity_text(PlanActivity(turn=0, scouted=1), "x", "potential") == (
        "scouted 1 candidate, favouring potential"
    )
