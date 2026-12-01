"""0.4's org lift (seats, authority, pitches, reports, the org view, nudges and delegates),
exercised by all three fixture consumers: each declares its own seats as data (its subclass
of `SeatSchema`), registers its own acts and seat rules, proposes its own pitch kinds and runs
delegates through its own hiring stand-in, on its own state type. Runs repeat for a seed, a
one-off is refused, and every tuple stays sorted."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

import pytest
from pydantic import Field

from simcore.kernel.errors import OneOffError, SimError
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.org.actions import change_leader, new_unit, place_member
from simcore.org.authority import (
    Applied,
    AuthorityKinds,
    Draws,
    HolderMonth,
    holders_acting,
    right_chance,
    run_holders,
)
from simcore.org.delegates import DelegateRun, work_plans
from simcore.org.models import HiringPlan, OrgState, OrgUnit, PlanActivity
from simcore.org.phase import cleared, nudged_morale
from simcore.org.pitches import (
    PitchCandidate,
    best_first,
    draw_month_pitches,
    score_due_pitches,
    settle_pitch,
)
from simcore.org.reports import mood, seat_committee, settle_term, term_passes, voice_of
from simcore.org.rules import build_org_view, supervisor_terms
from simcore.org.seat_models import (
    EntityLeadership,
    LeadershipState,
    Pitch,
    SeatAuthority,
    keep_decisions,
    put_authority,
    put_entity_record,
    put_holder,
)
from simcore.org.seats import AuthorityDef, Guardrail, SeatSchema, SeatsSchema, seat_position
from simcore.people.models import Person
from tests.consumers.people_fixtures import SHAPES, Shape
from tests.consumers.test_org import Terms
from tests.consumers.test_people import person

TABLE = StreamTable.build({"seat_x": 41, "pitch_x": 42, "delegate_x": 43})
ENTITY = 1


# --- Each consumer's seats, as its own data --------------------------------------------------


class PtSeat(SeatSchema):
    who: Literal["partner", "staff"]
    income: bool = False
    slots: Literal["one", "per_group", "committee"]


class TstSeat(SeatSchema):
    who: Literal["executive"]
    slots: Literal["one"]


class PlazaSeat(SeatSchema):
    who: Literal["member"]
    slots: Literal["one", "per_crew"]


def _auth(does: str, key: str) -> AuthorityDef:
    return AuthorityDef(
        does=does, guardrails=(Guardrail(key=key, label=key, default=2, min=0, max=5),)
    )


SEATS: dict[str, tuple[SeatSchema, ...]] = {
    "pt_like": (
        PtSeat(
            key="finance_chief",
            label="Finance",
            short="FIN",
            stage=0,
            who="staff",
            slots="one",
            weights={"craft": 0.5, "negotiation": 0.5},
            effect="collection",
            authority=_auth("writes down", "per_month"),
            pitches=("cost_cut",),
        ),
        PtSeat(
            key="group_head",
            label="Group head",
            short="GH",
            stage=0,
            who="partner",
            income=True,
            slots="per_group",
            weights={"leadership": 1.0},
            effect="flow",
            authority=_auth("opens plans", "per_month"),
            pitches=("hire_more",),
        ),
    ),
    "tst_like": (
        TstSeat(
            key="cto",
            label="CTO",
            short="CTO",
            stage=0,
            who="executive",
            slots="one",
            weights={"technology": 0.7, "ambition": 0.3},
            effect="velocity",
            authority=_auth("ships", "per_month"),
            pitches=("rewrite",),
        ),
    ),
    "plaza_like": (
        PlazaSeat(
            key="quartermaster",
            label="Quartermaster",
            short="QM",
            stage=0,
            who="member",
            slots="one",
            weights={"negotiation": 1.0},
            effect="supply",
            authority=_auth("restocks", "per_month"),
            pitches=("new_route",),
        ),
    ),
}
ACT_KIND = {"pt_like": "write_down", "tst_like": "ship", "plaza_like": "restock"}
ONE_OFF = {"pt_like": "admit", "tst_like": "raise_round", "plaza_like": "truce"}


@dataclass(frozen=True, slots=True)
class Act:
    kind: str
    amount: int


@dataclass(frozen=True, slots=True)
class MiniState:
    """A consumer's own state: people, a ledger of acts, energy, org and leadership."""

    turn: int
    people: tuple[Person, ...]
    done: tuple[int, ...] = ()
    energy: tuple[tuple[int, int | None], ...] = ()
    org: OrgState = OrgState()
    leadership: LeadershipState = LeadershipState()
    morale: tuple[tuple[int, float], ...] = ()

    def person(self, pid: int) -> Person:
        return next(p for p in self.people if p.id == pid)

    def energy_of(self, pid: int) -> int | None:
        return dict(self.energy).get(pid)


class Energy:
    def energy(self, state: MiniState, person_id: int) -> int | None:
        return state.energy_of(person_id)

    def set_energy(self, state: MiniState, person_id: int, energy: int | None) -> MiniState:
        rest = dict(state.energy)
        rest[person_id] = energy
        return replace(state, energy=tuple(sorted(rest.items())))


class Access:
    def leadership(self, state: MiniState) -> LeadershipState:
        return state.leadership

    def with_leadership(self, state: MiniState, leadership: LeadershipState) -> MiniState:
        return replace(state, leadership=leadership)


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
    record_months: int = 3
    spread_base: float = 0.2
    spread_per_point: float = 0.03
    spread_clamp: tuple[float, float] = (0.1, 0.6)
    decline_morale: float = 3
    decline_morale_high_ego: float = 6
    high_ego: float = 15


@dataclass(frozen=True)
class ScoreTerms:
    vacant_effect: float = -0.5
    score_mid: float = 10
    score_span: float = 8
    effect_range: tuple[float, float] = (-0.5, 1.0)
    fit_bands: tuple[float, ...] = (8, 11, 14)


def _game(shape: Shape) -> tuple[MiniState, Sequence[SeatSchema]]:
    people = tuple(person(shape, 11, n) for n in range(4))
    state = MiniState(turn=3, people=people)
    seats = SEATS[shape.game]
    ls = state.leadership
    for i, seat in enumerate(seats):
        slot = 7 if seat.slots == "per_group" else 0
        ls = put_holder(ls, ENTITY, seat.key, slot, people[i].id, 0)
        ls = put_authority(ls, SeatAuthority(ENTITY, seat.key, slot, True, (("per_month", 3),)))
    return replace(state, leadership=ls), seats


def _kinds(game: str) -> AuthorityKinds[MiniState, Act, int, str]:
    kinds: AuthorityKinds[MiniState, Act, int, str] = AuthorityKinds(frozenset({ONE_OFF[game]}))

    def handle(state: MiniState, act: Act, draws: Draws) -> Applied[MiniState, int, str]:
        if act.amount > 4:
            raise SimError("too much")
        extra = int(draws().integers(0, 100))  # the act's own draw, after the quality draw
        return Applied(replace(state, done=(*state.done, act.amount)), (extra,), (act.kind,))

    kinds.register(ACT_KIND[game], handle)
    return kinds


def _rule(game: str):  # type: ignore[no-untyped-def]
    def rule(h: HolderMonth[MiniState, Act, int, str, SeatSchema]) -> None:
        n = h.rail("per_month") if h.right else h.rail("per_month") - 1
        for amount in range(n):
            h.act(Act(ACT_KIND[game], amount + 3), f"acted {amount}", mistake=not h.right)

    return rule


def _run(state: MiniState, seats: Sequence[SeatSchema], game: str, seed: int):  # type: ignore[no-untyped-def]
    holders = holders_acting(
        seats,
        in_play=lambda s: True,
        slots=lambda s: (7,) if s.slots == "per_group" else (0,),
        authority=lambda s, slot: state.leadership.authority(ENTITY, s.key, slot),
        seated=lambda s, slot: (
            h.person_id if (h := state.leadership.holder(ENTITY, s.key, slot)) else None
        ),
    )
    return run_holders(
        state,
        turn=state.turn,
        entity_id=ENTITY,
        holders=holders,
        rules={s.key: _rule(game) for s in seats},
        kinds=_kinds(game),
        rng=RngFactory(seed, TABLE),
        stream="seat_x",
        seat_position=lambda key: seat_position(seats, key),
        chance=lambda st, h: right_chance(10.0, Quality()),
        energy=Energy(),
        energy_per_month=50,
    )


@pytest.mark.parametrize("shape", SHAPES, ids=lambda s: s.game)
def test_holders_act_under_authority_for_each_consumer(shape: Shape) -> None:
    state, seats = _game(shape)
    data = SeatsSchema(seats=tuple(seats))
    assert [s.key for s in data.seats] == [s.key for s in seats]
    run = _run(state, seats, shape.game, 5)
    assert run == _run(state, seats, shape.game, 5)  # repeats for a seed
    assert run.decisions and all(d.entity_id == ENTITY for d in run.decisions)
    assert run.state.energy == state.energy or all(e is None for _, e in run.state.energy)
    # amounts above the act's limit were refused and not recorded
    assert all(a <= 4 for a in run.state.done) and len(run.decisions) == len(run.state.done)
    with pytest.raises(OneOffError):
        _kinds(shape.game).apply(
            state, Act(ONE_OFF[shape.game], 1), lambda: RngFactory(1, TABLE).stream(0, "seat_x")
        )
    kept = keep_decisions(state.leadership, state.turn, run.decisions, 2)
    assert kept.decisions == run.decisions


def _candidates(game: str, st: MiniState, slot: int) -> list[PitchCandidate]:
    kind = SEATS[game][0].pitches[0]
    return best_first(
        PitchCandidate(
            score=float(n),
            kind=kind,
            title=f"{kind} {n}",
            why="because",
            cost_cents=100 * n,
            central=10 * n,
            params=(("n", n),),
        )
        for n in (1, 3, 2)
    )


@pytest.mark.parametrize("shape", SHAPES, ids=lambda s: s.game)
def test_pitches_are_drawn_settled_and_scored_for_each_consumer(shape: Shape) -> None:
    state, seats = _game(shape)
    from simcore.org.authority import ActingHolder

    holders = [
        ActingHolder(s, a.slot, h.person_id, a)
        for s in seats
        for a in state.leadership.authorities
        if a.seat == s.key
        for h in state.leadership.holders
        if h.seat == s.key
    ]

    def draw(st: MiniState) -> tuple[MiniState, list[str]]:
        return draw_month_pitches(
            st,
            turn=st.turn,
            entity_id=ENTITY,
            holders=holders,
            access=Access(),
            rng=RngFactory(2, TABLE),
            stream="pitch_x",
            terms=PitchTerms(),
            ambition=lambda s, pid: 20.0,
            candidates=lambda s, h: _candidates(shape.game, s, h.slot),
            pick_quality=lambda s, h: 0.9,
            shown_score=lambda s, h: 12.0,
            lapsed_log=lambda s, p: f"lapsed {p.id}",
            made_log=lambda s, p: f"made {p.id}",
            force=True,
        )

    after, logs = draw(state)
    assert after == draw(state)[0] and logs
    pitches = after.leadership.pitches
    assert [p.id for p in pitches] == sorted(p.id for p in pitches)
    assert all(p.low <= p.central <= p.high and p.status == "pending" for p in pitches)
    _, relogs = draw(after)  # the next draw lapses the pending ones first
    assert any(r.startswith("lapsed") for r in relogs)
    first = pitches[0]

    def execute(st: MiniState, p: Pitch) -> tuple[MiniState, tuple[int, ...], tuple[str, ...]]:
        if p.cost_cents > 1000:
            raise SimError("cannot afford it")
        return replace(st, done=(*st.done, p.central)), (p.cost_cents,), ("executed",)

    settled = settle_pitch(after, Access(), first, after.turn, execute)
    assert settled.pitch.status == "approved" and settled.entries == (first.cost_cents,)
    st = replace(settled.state, turn=after.turn + 3)
    scored, _, scored_logs = score_due_pitches(
        st,
        turn=st.turn,
        access=Access(),
        record_months=3,
        measure=lambda s, p: 20,
        scored=lambda s, p, hit, v: (s, f"{p.id}:{'hit' if hit else 'miss'}"),
    )
    if settled.pitch.status == "approved":
        assert scored_logs and scored.leadership.pitch(first.id).outcome is not None  # type: ignore[union-attr]


@pytest.mark.parametrize("shape", SHAPES, ids=lambda s: s.game)
def test_org_view_terms_nudges_and_committee_for_each_consumer(shape: Shape) -> None:
    state, _ = _game(shape)
    ids = [p.id for p in state.people]
    unit = OrgUnit(
        id=1,
        entity_id=ENTITY,
        kind={"pt_like": "group", "tst_like": "team", "plaza_like": "crew"}[shape.game],
        name="U",
        parent_id=None,
        leader_id=None,
        created_turn=0,
    )
    org = new_unit(OrgState(), unit)
    for pid in ids[1:]:
        org = place_member(org, pid, 1)

    def nudge(o: OrgState, pid: int, pts: float, why: str) -> OrgState:
        from simcore.org.actions import add_nudge

        return add_nudge(o, pid, state.turn, pts, why)

    @dataclass(frozen=True)
    class Reorg:
        dissolve_members: float = -2
        replaced_leader: float = -5
        new_leader_members: float = -1

    org = change_leader(org, org.units[0], ids[1], tuple(ids[1:]), Reorg(), nudge)
    view = build_org_view(org, ENTITY, ids, ids[0])
    assert view.manager_of[ids[2]] == ids[1] and view.manager_of[ids[1]] == ids[0]
    keys = ("leadership", "negotiation", "craft")  # the consumers' own skill keys
    t = supervisor_terms(
        view, ids[2], lambda pid: state.person(pid).skills, lambda _: False, Terms(), keys
    )
    assert -8 <= t.morale <= 8 and 0.75 <= t.growth <= 1.5
    morale = {pid: 50.0 for pid in ids}
    bumped = nudged_morale(org, morale.get, lambda pid: pid != ids[3])
    assert [pid for pid, _ in bumped] == sorted(ids[2:3])
    assert cleared(org).nudges == ()
    assert voice_of(lambda k: 15.0 if k == "ambition" else 5.0) == "blunt"
    assert mood([], 60, 40) == "missing" and mood([70.0], 60, 40) == "behind you"
    record = EntityLeadership(ENTITY, committee_proposed=True)
    assert settle_term(record, term_passes([80.0], 60)).committee_elected is True
    ls = seat_committee(state.leadership, ENTITY, "board", ids[:2], 3, state.turn)
    assert [h.slot for h in ls.holders if h.seat == "board"] == [1, 2]
    ls = put_entity_record(ls, record)
    assert ls.entity(ENTITY) == record


# --- Delegates through each consumer's hiring stand-in ------------------------------------


@dataclass(frozen=True, slots=True)
class Seen:
    candidate_id: int
    search_id: int
    level: str
    channel: str
    ask_cents: int
    interviewed: bool
    pending_offer_id: int | None
    offer_allowed: bool
    plan_id: int | None
    role: str = "r"


@dataclass(frozen=True, slots=True)
class SearchSeen:
    search_id: int
    role: str
    channel: str
    plan_id: int | None


@dataclass(frozen=True, slots=True)
class Hire:
    person_id: int
    plan_id: int | None
    unit_id: int | None


@dataclass(frozen=True, slots=True)
class HiringState:
    turn: int
    org: OrgState
    staff: tuple[int, ...]
    searches: tuple[SearchSeen, ...] = ()
    pool: tuple[Seen, ...] = ()
    energy: tuple[tuple[int, int], ...] = ()
    hired: tuple[Hire, ...] = ()


@dataclass
class World:
    """A consumer's hiring system: requests are tuples ('open', ...), ('interview', id) ..."""

    game: str
    costs: dict[str, int] = field(
        default_factory=lambda: {"open": 5, "interview": 3, "scout": 2, "offer": 4, "close": 0}
    )

    def org(self, state: HiringState) -> OrgState:
        return state.org

    def with_org(self, state: HiringState, org: OrgState) -> HiringState:
        return replace(state, org=org)

    def entities(self, state: HiringState) -> Sequence[int]:
        return (ENTITY,)

    def employer_of(self, state: HiringState, person_id: int) -> int | None:
        return ENTITY if person_id in state.staff else None

    def may_own_plan(self, state: HiringState, person_id: int) -> bool:
        return True

    def known_score(self, state: HiringState, entity_id: int, person_id: int) -> float:
        return float(person_id % 7)

    def known_potential(self, state: HiringState, entity_id: int, person_id: int) -> float:
        return float(person_id % 5)

    def potential_level(self, level: str) -> bool:
        return level == "junior"

    def energy_cost(self, request: tuple[object, ...]) -> int:
        return self.costs[str(request[0])]

    def energy_left(self, state: HiringState, person_id: int) -> int | None:
        return dict(state.energy).get(person_id)

    def set_energy(self, state: HiringState, person_id: int, energy: int) -> HiringState:
        e = dict(state.energy)
        e[person_id] = energy
        return replace(state, energy=tuple(sorted(e.items())))

    def searches(self, state: HiringState, entity_id: int) -> Sequence[SearchSeen]:
        return state.searches

    def candidates(self, state: HiringState, entity_id: int, role: str) -> Sequence[Seen]:
        return state.pool

    def hires(self, state: HiringState, entity_id: int, turn: int) -> Sequence[Hire]:
        return state.hired

    def apply(
        self,
        state: HiringState,
        request: tuple[object, ...],
        *,
        actor_id: int,
        draws: Draws,
        balances: int,
    ) -> Applied[HiringState, int, str]:
        state = self.set_energy(
            state, actor_id, (self.energy_left(state, actor_id) or 0) - self.energy_cost(request)
        )
        what = request[0]
        if what == "open":
            sid = len(state.searches) + 1
            found = tuple(
                Seen(
                    100 * sid + n,
                    sid,
                    "junior",
                    str(request[2]),
                    1000 + n,
                    False,
                    None,
                    True,
                    request[4],
                )  # type: ignore[arg-type]
                for n in range(int(draws().integers(2, 5)))
            )
            search = SearchSeen(sid, str(request[1]), str(request[2]), request[4])  # type: ignore[arg-type]
            return Applied(
                replace(state, searches=(*state.searches, search), pool=state.pool + found),
                (1,),
                (f"{self.game} open",),
            )
        if what == "interview":
            pool = tuple(
                replace(c, interviewed=True) if c.candidate_id == request[1] else c
                for c in state.pool
            )
            return Applied(replace(state, pool=pool))
        if what == "offer":
            pool = tuple(
                replace(c, pending_offer_id=1) if c.candidate_id == request[1] else c
                for c in state.pool
            )
            return Applied(replace(state, pool=pool), (), ("offer",))
        return Applied(state)

    def advance(self, balances: int, entries: tuple[int, ...]) -> int:
        return balances + sum(entries)

    def open_search(
        self, role: str, channel: str, level: str | None, plan_id: int
    ) -> tuple[object, ...]:
        return ("open", role, channel, level, plan_id)

    def interview(self, candidate_id: int) -> tuple[object, ...]:
        return ("interview", candidate_id)

    def scout(self, search_id: int) -> tuple[object, ...]:
        return ("scout", search_id)

    def offer(
        self, candidate_id: int, salary_cents: int, plan_id: int, unit_id: int | None
    ) -> tuple[object, ...]:
        return ("offer", candidate_id, salary_cents, plan_id, unit_id)

    def close_search(self, search_id: int) -> tuple[object, ...]:
        return ("close", search_id)

    def search_channel(self, plan_channel: str) -> str:
        return "board" if plan_channel == "any" else plan_channel

    def plan_log(self, state: HiringState, plan: HiringPlan, activity: PlanActivity) -> str:
        return f"{self.game}: plan {plan.id} acted"


def _delegates(game: str, seed: int) -> DelegateRun[HiringState, tuple[object, ...], int, str]:
    plan = HiringPlan(
        id=1,
        entity_id=ENTITY,
        owner_id=5,
        unit_id=None,
        role="r",
        target=2,
        channel="any",
        ratio_bp=11_000,
        created_turn=0,
    )
    state = HiringState(turn=4, org=OrgState(plans=(plan,), next_plan_id=2), staff=(5,))
    world = World(game)
    return work_plans(
        state,
        turn=4,
        world=world,
        access=world,
        rng=RngFactory(seed, TABLE),
        stream="delegate_x",
        balances=0,
        energy_per_month=30,
        reserve=5,
    )


@pytest.mark.parametrize("game", [s.game for s in SHAPES])
def test_delegates_work_plans_through_each_consumers_hiring(game: str) -> None:
    run = _delegates(game, 3)
    assert run == _delegates(game, 3)  # repeats for a seed
    kinds = [t.request[0] for t in run.taken]
    assert kinds[0] == "open" and "interview" in kinds and kinds.count("offer") == 2
    plan = run.state.org.plan(1)
    assert plan is not None and plan.last_activity is not None and plan.last_activity.offers == 2
    assert run.log[-1] == f"{game}: plan 1 acted" and f"{game} open" in run.log
    # a hire recorded next month fills the plan's count and places nobody without a unit
    st = replace(run.state, turn=5, hired=(Hire(101, 1, None), Hire(102, 1, None)))
    world = World(game)
    nxt = work_plans(
        st,
        turn=5,
        world=world,
        access=world,
        rng=RngFactory(3, TABLE),
        stream="delegate_x",
        balances=0,
        energy_per_month=30,
        reserve=5,
    )
    filled = nxt.state.org.plan(1)
    assert filled is not None and filled.hired == 2 and filled.status == "filled"
    assert filled.hires == (101, 102)


def test_a_seat_subclass_keeps_the_core_validation() -> None:
    with pytest.raises(ValueError):
        TstSeat(
            key="cto",
            label="CTO",
            short="C",
            stage=0,
            who="executive",
            slots="one",
            weights={"technology": 0.5},
            effect="e",
            authority=AuthorityDef(does=""),
        )

    class Narrow(SeatSchema):
        stage: int = Field(ge=0, le=2)

    with pytest.raises(ValueError):
        Narrow(
            key="x",
            label="X",
            short="X",
            stage=3,
            who="w",
            slots="one",
            weights={"a": 1.0},
            effect="e",
            authority=AuthorityDef(does=""),
        )
