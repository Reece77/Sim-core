"""A fixture consumer shaped like Tech Startup Tycoon (TST `3da2f5b`): its twelve phase names,
one company book plus the personal `9` book, its game-defined legacy streams (`market` 4,
`finance` 16, registered with `legacy_reserved`), the `board` alias of core stream 17, a
regulator's investigation on its `regulation` stream (62), and a 2008 start (turn -24,
ADR-0024), so negative turns run through every core path.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

from simcore.cases import Case, CaseKind, OutcomeDef, StageDef, open_case
from simcore.cases import advance as advance_case
from simcore.governance import Body, Member, Motion, ballot_noise, remove_leader, succeed, tally
from simcore.interfaces import Effect, EffectRegistry, KpiValue, clamp_param
from simcore.kernel.ledger import Book, Chart, LedgerBalances, LedgerEntry
from simcore.kernel.money import times
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.state import CoreState, SubStateSpec
from simcore.turn import TurnContext
from tests.consumers.harness import Consumer

GAME: Final = "tst_like"
CO: Final = 1
STREAMS: Final = StreamTable.build(
    {"market": 4, "finance": 16, "regulation": 62},
    aliases={"board": "governance"},
    legacy_reserved=True,
)
CASH, REVENUE, COGS, EQUITY = "1000_cash", "4000_revenue", "5000_cogs", "3000_equity"
CHART: Final = Chart(books=(Book("company", ""), Book("personal", "9", "person")))
PROBE: Final = CaseKind(
    key="antitrust_probe",
    stages=(StageDef("inquiry", 2, 3), StageDef("hearing", 1, 2)),
    win=OutcomeDef("cleared"),
    lose=OutcomeDef("fined", (Effect.of("brand", CO, points=-5.0),)),
)


@dataclass(frozen=True, slots=True)
class Products:
    users: int = 1_000
    price_cents: int = 4_000
    brand: float = 40.0


@dataclass(frozen=True, slots=True)
class Boardroom:
    board: Body = Body(1, "board", ())
    motions: tuple[Motion, ...] = ()
    probes: tuple[Case, ...] = ()


class Brand:
    name = "brand"

    def validate(self, effect: Effect) -> Effect:
        return clamp_param(effect, "points", -20.0, 20.0)

    def apply(self, state: CoreState, effect: Effect) -> CoreState:
        p = state.sub(Products)
        brand = min(max(p.brand + float(dict(effect.params)["points"]), 0.0), 100.0)
        return state.with_sub(replace(p, brand=brand))


class CompanyKpis:
    key = "company"

    def kpis(self, state: CoreState, entity_id: int) -> dict[str, KpiValue]:
        p = state.sub(Products)
        return {"users": p.users, "mrr_cents": p.users * p.price_cents, "brand": p.brand}


def _noop(ctx: TurnContext) -> TurnContext:
    return ctx


def sales_revenue_churn(ctx: TurnContext) -> TurnContext:
    p = ctx.state.sub(Products)
    growth = float(ctx.rng.stream(ctx.turn, "market", 0).normal(0.05, 0.02))
    users = max(0, p.users + int(p.users * growth))
    revenue = users * p.price_cents
    cogs = times(revenue, 0.18)
    ctx = ctx.post(
        LedgerEntry.transfer(
            turn=ctx.turn, entity_id=CO, memo="sales", debit=CASH, credit=REVENUE, amount=revenue
        ),
        LedgerEntry.transfer(
            turn=ctx.turn, entity_id=CO, memo="hosting", debit=COGS, credit=CASH, amount=cogs
        ),
    )
    return ctx.with_state(ctx.state.with_sub(replace(p, users=users)))


def financing(ctx: TurnContext) -> TurnContext:
    if ctx.turn != -20:
        return ctx
    raised = int(ctx.rng.stream(ctx.turn, "finance", CO).integers(1_000_000_00, 3_000_000_00))
    return ctx.post(
        LedgerEntry.transfer(
            turn=ctx.turn, entity_id=CO, memo="seed round", debit=CASH, credit=EQUITY, amount=raised
        )
    )


def stage_checks(ctx: TurnContext) -> TurnContext:
    room = ctx.state.sub(Boardroom)
    board = room.board
    rng, turn = ctx.rng, ctx.turn
    motions = list(room.motions)
    brand = ctx.state.sub(Products).brand
    if turn == -12 and board.leader_id is not None:
        mid = len(motions) + 1
        motion = tally(
            board,
            Motion(mid, board.id, "remove_leader", board.leader_id, 5_000, turn),
            lambda m: (45.0 - brand) / 10.0,
            lambda pid: ballot_noise(rng, turn, "board", mid, pid, 1.0),
        )
        motions.append(motion)
        if motion.status == "passed":
            board = remove_leader(board, motion, turn)
    board = succeed(board, turn, lambda pid: float(-pid), eligible=(2, 3))
    probes = list(room.probes)
    state = ctx.state
    effects = ctx.data
    assert isinstance(effects, EffectRegistry)
    if turn == -18:
        probes.append(
            open_case(
                PROBE,
                case_id=1,
                entity_id=CO,
                subject_id=CO,
                turn=turn,
                true_odds_bp=4_000,
                gen=_probe_gen(ctx, 1),
            )
        )
    out = []
    for c in probes:
        if c.open and c.opened_turn != turn:
            c = advance_case(PROBE, c, turn, _probe_gen(ctx, c.id))
            if not c.open:
                state = effects.apply(state, PROBE.outcome(c.outcome or "").effects)
        out.append(c)
    room = replace(state.sub(Boardroom), board=board, motions=tuple(motions), probes=tuple(out))
    return ctx.with_state(state.with_sub(room))


def _probe_gen(ctx: TurnContext, case_id: int):  # type: ignore[no-untyped-def]
    return ctx.rng.stream(ctx.turn, "regulation", case_id)


# TST's PHASES tuple, tst/sim/turn.py at 3da2f5b (tests/unit/test_turn_order.py).
TST_ORDER: Final = (
    "apply_player_decisions",
    "rival_decisions",
    "research_progress",
    "production_and_capacity",
    "sales_revenue_churn",
    "payroll_and_operating_costs",
    "financing",
    "people_updates",
    "market_and_macro_update",
    "stage_checks",
    "snapshot_and_month_end_report",
    "event_director_requests",
)
_BODIES = {
    "sales_revenue_churn": sales_revenue_churn,
    "financing": financing,
    "stage_checks": stage_checks,
}
SLOT_OF: Final = dict(
    zip(
        TST_ORDER,
        (
            "decisions",
            "actors",
            "progress",
            "operations",
            "revenue",
            "costs",
            "financing",
            "people",
            "world",
            "checks",
            "report",
            "requests",
        ),
        strict=True,
    )
)
PHASES = tuple((SLOT_OF[n], n, _BODIES.get(n, _noop), (), ()) for n in sorted(TST_ORDER))


def setup(state: CoreState, rng: RngFactory) -> tuple[CoreState, LedgerBalances]:
    del rng
    members = tuple(Member(pid, 1, 50.0) for pid in (1, 2, 3, 4, 5))
    state = state.with_sub(Boardroom(board=Body(1, "board", members, leader_id=1)))
    return state, {(CO, CASH, "USD"): 25_000_000, (CO, EQUITY, "USD"): -25_000_000}


SPECS = (
    SubStateSpec("products", Products, Products()),
    SubStateSpec("boardroom", Boardroom, Boardroom()),
)


def consumer() -> Consumer:
    return Consumer(
        game=GAME,
        start_ym=(2010, 1),
        start_turn=-24,  # January 2008
        streams=STREAMS,
        chart=CHART,
        specs=SPECS,
        phases=PHASES,
        kpis=(CompanyKpis(),),
        effects=EffectRegistry((Brand(),)),
        entity_ids=(CO,),
        setup=setup,
        decisions=lambda turn: None,
    )
