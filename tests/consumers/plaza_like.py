"""A fixture consumer written from Plaza's design (its reuse map, PL-D0 section 8), not its
code: the stub third consumer that tests the five Plaza requirements before any interface
is marked stable.

- **Heat** per person, site, route and organisation, with slow decay: a sub-state
  (`HeatState`), a KPI provider (`HeatKpis`), an effect type (`AddHeat`) and a phase.
- **Territory**: plazas with control, tax yield and contest: a sub-state
  (`TerritoryState`), a work source (`PlazaTaxes`), an automated area (`Collection`) and a
  contest phase drawing on Plaza's own stream.
- **Books**: `clean` (the default) and `dirty` (prefix `D`), with a `launder` bridge that
  leaks 15%.
- **Cases**: investigations open when an organisation's heat passes a threshold, run through
  sim-core's case machinery on Plaza's `plaza_case` stream.
- **Governing body**: the council; its confidence in the boss falls with heat, a removal
  motion is tallied with noise from Plaza's `plaza_vote` stream, and succession always yields
  a boss or a defined vacancy.

Hidden values (an informant's loyalty, a councillor's ambition, a case's true odds) are
marked with `hidden_field`, and the prompt test plants sentinels in them.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final, Literal

import numpy as np

from simcore.cases import Case, CaseKind, OutcomeDef, ResponseDef, StageDef, open_case, respond
from simcore.cases import advance as advance_case
from simcore.governance import (
    Body,
    Member,
    Motion,
    ballot_noise,
    confidence_utility,
    remove_leader,
    succeed,
    tally,
    with_confidence,
)
from simcore.interfaces import (
    AreaContext,
    AreaOutcome,
    Effect,
    EffectRegistry,
    KpiValue,
    WorkItem,
    clamp_param,
    gather_work,
    run_areas,
)
from simcore.kernel.hidden import hidden_field, view
from simcore.kernel.ledger import (
    Book,
    BookBridge,
    Chart,
    LedgerBalances,
    LedgerEntry,
    account_balance,
    bridge_transfer,
)
from simcore.kernel.log import LogItem, inbox_item
from simcore.kernel.money import pct_of
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.state import CoreState, SubStateSpec
from simcore.turn import TurnContext
from tests.consumers.harness import Consumer

GAME: Final = "plaza_like"
ORG: Final = 1  # the player's organisation
RIVAL_ORG: Final = 2

# Plaza registers its table from 20, as PT did, avoiding 200-299 (SC-0002 rule 7).
STREAMS: Final = StreamTable.build(
    {
        "plaza_contest": 20,  # (plaza_id,): a rival's contest of a plaza this month
        "plaza_quality": 21,  # (area_index, org_id): an automated area's month
        "plaza_case": 22,  # (case_id,): an investigation's month
        "plaza_vote": 23,  # (motion_id, person_id): a councillor's vote noise
        "plaza_heat": 24,  # (org_id,): the month's heat shock
    }
)

# --- Books ----------------------------------------------------------------------------------
CLEAN_CASH: Final = "1000_cash"
FRONT_REVENUE: Final = "4100_front_revenue"
CLEAN_EQUITY: Final = "3000_equity"
CLEAN_CTA: Final = "3900_translation"
DIRTY_CASH: Final = "D1000_cash"
DIRTY_TAX: Final = "D4000_tax_income"
DIRTY_LAUNDERED: Final = "D6000_laundered"
DIRTY_CTA: Final = "D3900_translation"
CHART: Final = Chart(
    books=(Book("clean", ""), Book("dirty", "D")),
    bridges=(
        BookBridge(
            "launder",
            from_book="dirty",
            to_book="clean",
            from_account=DIRTY_CASH,
            from_contra=DIRTY_LAUNDERED,
            to_account=CLEAN_CASH,
            to_contra=FRONT_REVENUE,
            leakage_bp=1500,
        ),
    ),
)

# --- Heat -----------------------------------------------------------------------------------
type Scope = Literal["person", "site", "route", "org"]
HEAT_MAX: Final = 10_000
HEAT_DECAY_BP: Final = 400  # 4% a month: slow decay
INVESTIGATION_HEAT: Final = 2_500


@dataclass(frozen=True, slots=True)
class HeatRow:
    scope: Scope
    id: int
    heat: int  # 0..10000


@dataclass(frozen=True, slots=True)
class HeatState:
    rows: tuple[HeatRow, ...] = ()  # sorted by (scope, id)

    def get(self, scope: Scope, id: int) -> int:
        for r in self.rows:
            if r.scope == scope and r.id == id:
                return r.heat
        return 0

    def add(self, scope: Scope, id: int, points: int) -> HeatState:
        rows = {(r.scope, r.id): r.heat for r in self.rows}
        rows[(scope, id)] = min(max(rows.get((scope, id), 0) + points, 0), HEAT_MAX)
        return HeatState(tuple(HeatRow(s, i, h) for (s, i), h in sorted(rows.items())))

    def decayed(self) -> HeatState:
        return HeatState(
            tuple(replace(r, heat=r.heat - pct_of(r.heat, HEAT_DECAY_BP)) for r in self.rows)
        )


class AddHeat:
    name = "add_heat"

    def validate(self, effect: Effect) -> Effect:
        effect = clamp_param(effect, "points", -2_000, 2_000)
        scope = dict(effect.params).get("scope")
        if scope not in ("person", "site", "route", "org"):
            from simcore.kernel.errors import InvalidEffectError

            raise InvalidEffectError(f"add_heat: unknown scope {scope!r}")
        return effect

    def apply(self, state: CoreState, effect: Effect) -> CoreState:
        p = dict(effect.params)
        heat = state.sub(HeatState).add(p["scope"], effect.target, int(p["points"]))  # type: ignore[arg-type]
        return state.with_sub(heat)


class HeatKpis:
    key = "heat"

    def kpis(self, state: CoreState, entity_id: int) -> dict[str, KpiValue]:
        h = state.sub(HeatState)
        sites = [r.heat for r in h.rows if r.scope == "site"]
        return {"org_heat": h.get("org", entity_id), "hottest_site": max(sites, default=0)}


# --- Territory ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Plaza:
    id: int
    holder: int | None  # the organisation holding it
    control_bp: int  # 0..10000
    tax_cents: int  # a month's yield at full control
    contest_bp: int  # a month's chance a rival contests it


@dataclass(frozen=True, slots=True)
class TerritoryState:
    plazas: tuple[Plaza, ...] = ()  # sorted by id

    def put(self, plaza: Plaza) -> TerritoryState:
        return TerritoryState(tuple(plaza if p.id == plaza.id else p for p in self.plazas))


class PlazaTaxes:
    """A work source: each held plaza yields its tax at its control share."""

    key = "plaza_tax"

    def work(self, state: CoreState, entity_id: int) -> tuple[WorkItem, ...]:
        return tuple(
            WorkItem(self.key, p.id, 1, pct_of(p.tax_cents, p.control_bp))
            for p in state.sub(TerritoryState).plazas
            if p.holder == entity_id
        )


class TerritoryKpis:
    key = "territory"

    def kpis(self, state: CoreState, entity_id: int) -> dict[str, KpiValue]:
        held = [p for p in state.sub(TerritoryState).plazas if p.holder == entity_id]
        return {
            "plazas_held": len(held),
            "mean_control_bp": sum(p.control_bp for p in held) // len(held) if held else None,
        }


class Collection:
    """An automated area: the collector's quality firms up control of every held plaza."""

    key = "collection"

    def month(self, ctx: AreaContext) -> AreaOutcome:
        terr = ctx.state.sub(TerritoryState)
        gain = int(ctx.quality * 300)  # up to 3 points of control a month
        for p in terr.plazas:
            if p.holder == ctx.entity_id:
                terr = terr.put(replace(p, control_bp=min(p.control_bp + gain, 10_000)))
        heat = ctx.state.sub(HeatState).add("route", ctx.entity_id, 40 - gain // 10)
        return AreaOutcome(ctx.state.with_sub(terr).with_sub(heat))


# --- Cases and the council ------------------------------------------------------------------
INVESTIGATION: Final = CaseKind(
    key="investigation",
    stages=(
        StageDef("surveillance", 2, 4, (ResponseDef("lie_low", odds_shift_bp=1500),)),
        StageDef("raid", 1, 1),
        StageDef("trial", 2, 3, (ResponseDef("plea", ends_with="plea_deal"),)),
    ),
    win=OutcomeDef("acquitted", (Effect.of("add_heat", ORG, scope="org", points=-500),)),
    lose=OutcomeDef("convicted", (Effect.of("add_heat", ORG, scope="org", points=1500),)),
    settled=(OutcomeDef("plea_deal", (Effect.of("add_heat", ORG, scope="org", points=300),)),),
    odds_band_bp=2500,
)


@dataclass(frozen=True, slots=True)
class Informant:
    person_id: int
    handler_id: int
    loyalty: float = hidden_field()  # how far they would go: never shown


@dataclass(frozen=True, slots=True)
class Councillor:
    person_id: int
    seniority: int
    ambition: float = hidden_field()


@view(source=Councillor)
@dataclass(frozen=True, slots=True)
class CouncillorView:
    person_id: int
    seniority: int


@dataclass(frozen=True, slots=True)
class UnderworldState:
    cases: tuple[Case, ...] = ()
    next_case_id: int = 1
    council: Body = Body(1, "council", ())
    councillors: tuple[Councillor, ...] = ()
    informants: tuple[Informant, ...] = ()
    motions: tuple[Motion, ...] = ()
    next_motion_id: int = 1


REMOVAL_CONFIDENCE: Final = 35.0


def _uw(ctx: TurnContext) -> UnderworldState:
    return ctx.state.sub(UnderworldState)


# --- Phases ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Orders:
    launder_cents: int = 0
    case_response: str | None = None


def apply_orders(ctx: TurnContext) -> TurnContext:
    orders = ctx.decisions
    assert isinstance(orders, Orders)
    if orders.case_response is None:
        return ctx
    uw = _uw(ctx)
    cases = []
    for c in uw.cases:
        stage = INVESTIGATION.stages[c.stage_index]
        answered = any(i == c.stage_index for i, _ in c.responses)
        if c.open and not answered and any(r.name == orders.case_response for r in stage.responses):
            c = respond(INVESTIGATION, c, orders.case_response, ctx.turn)
        cases.append(c)
    return ctx.with_state(ctx.state.with_sub(replace(uw, cases=tuple(cases))))


def collect_tax(ctx: TurnContext) -> TurnContext:
    items = gather_work(ctx.state, (PlazaTaxes(),), ORG)
    entries = tuple(
        LedgerEntry.transfer(
            turn=ctx.turn,
            entity_id=ORG,
            memo=f"tax plaza {i.key}",
            debit=DIRTY_CASH,
            credit=DIRTY_TAX,
            amount=i.value_cents,
            book="dirty",
        )
        for i in items
        if i.value_cents
    )
    return ctx.post(*entries).put("taxed_cents", sum(i.value_cents for i in items))


def run_collection(ctx: TurnContext) -> TurnContext:
    out = run_areas(
        ctx.state, (Collection(),), {(ORG, "collection"): 0.6}, ctx.rng, "plaza_quality", spread=0.2
    )
    return ctx.with_state(out.state).post(*out.entries).log(*out.log)


def launder(ctx: TurnContext) -> TurnContext:
    orders = ctx.decisions
    assert isinstance(orders, Orders)
    available = account_balance(ctx.balances, ORG, DIRTY_CASH)
    amount = min(orders.launder_cents, available)
    if amount <= 0:
        return ctx
    t = bridge_transfer(
        CHART,
        "launder",
        turn=ctx.turn,
        entity_id=ORG,
        memo="launder",
        amount=amount,
        link=f"launder-{ctx.turn}",
    )
    heat = ctx.state.sub(HeatState).add("site", 7, amount // 100_000)
    return ctx.with_state(ctx.state.with_sub(heat)).post(t.sent, t.received)


def heat_month(ctx: TurnContext) -> TurnContext:
    heat = ctx.state.sub(HeatState).decayed()
    shock = int(ctx.rng.stream(ctx.turn, "plaza_heat", ORG).integers(0, 400))
    taxed = ctx.get("taxed_cents", 0)
    assert isinstance(taxed, int)
    state = ctx.state.with_sub(heat)
    effects = ctx.data
    assert isinstance(effects, EffectRegistry)
    # the month's activity through the effect registry (validated and clamped)
    state = effects.apply(
        state, (Effect.of("add_heat", ORG, scope="org", points=shock + taxed // 50_000),)
    )
    return ctx.with_state(state)


def contest(ctx: TurnContext) -> TurnContext:
    terr = ctx.state.sub(TerritoryState)
    logs: list[LogItem] = []
    for p in terr.plazas:
        gen = ctx.rng.stream(ctx.turn, "plaza_contest", p.id)
        if int(gen.integers(0, 10_000)) < p.contest_bp:
            loss = int(gen.integers(500, 2_000))
            control = p.control_bp - loss
            if control <= 0:
                p = replace(p, holder=RIVAL_ORG if p.holder == ORG else ORG, control_bp=2_000)
            else:
                p = replace(p, control_bp=control)
            terr = terr.put(p)
            logs.append(
                inbox_item(ctx.turn, ORG, "plaza_contested", link_kind="plaza", link_id=p.id)
            )
    return ctx.with_state(ctx.state.with_sub(terr)).log(*logs)


def _case_gen(ctx: TurnContext, case_id: int) -> np.random.Generator:
    """The one call site of `plaza_case`: a case's month (opening or advancing, never both)."""
    return ctx.rng.stream(ctx.turn, "plaza_case", case_id)


def investigations(ctx: TurnContext) -> TurnContext:
    uw = _uw(ctx)
    heat = ctx.state.sub(HeatState).get("org", ORG)
    cases = list(uw.cases)
    next_id = uw.next_case_id
    if heat >= INVESTIGATION_HEAT and not any(c.open for c in cases):
        odds = max(1_000, 9_000 - heat // 2)  # Plaza's formula: the odds of an acquittal
        cases.append(
            open_case(
                INVESTIGATION,
                case_id=next_id,
                entity_id=ORG,
                subject_id=ORG,
                turn=ctx.turn,
                true_odds_bp=odds,
                gen=_case_gen(ctx, next_id),
            )
        )
        next_id += 1
    state = ctx.state
    effects = ctx.data
    assert isinstance(effects, EffectRegistry)
    out = []
    for c in cases:
        if c.open and c.opened_turn != ctx.turn:
            before = c.outcome
            c = advance_case(INVESTIGATION, c, ctx.turn, _case_gen(ctx, c.id))
            if c.outcome is not None and before is None:
                state = effects.apply(state, INVESTIGATION.outcome(c.outcome).effects)
        elif c.outcome is not None and c.closed_turn == ctx.turn:  # ended by a response
            state = effects.apply(state, INVESTIGATION.outcome(c.outcome).effects)
        out.append(c)
    uw = replace(state.sub(UnderworldState), cases=tuple(out), next_case_id=next_id)
    return ctx.with_state(state.with_sub(uw))


def council(ctx: TurnContext) -> TurnContext:
    uw = _uw(ctx)
    body = uw.council
    heat = ctx.state.sub(HeatState).get("org", ORG)
    for m in body.members:
        if m.person_id != body.leader_id:
            body = with_confidence(body, m.person_id, (2_000 - heat) / 400)
    motions = list(uw.motions)
    mid = uw.next_motion_id
    logs: list[LogItem] = []
    if body.leader_id is not None and body.mean_confidence() < REMOVAL_CONFIDENCE:
        motion = Motion(mid, body.id, "remove_leader", body.leader_id, 5_001, ctx.turn)
        rng, turn = ctx.rng, ctx.turn
        motion = tally(
            body,
            motion,
            # a vote to remove: yes when confidence in the boss is low
            lambda m: -confidence_utility(1.0)(m),
            lambda pid: ballot_noise(rng, turn, "plaza_vote", mid, pid, 0.3),
            fixed={body.leader_id: False},
        )
        motions.append(motion)
        mid += 1
        if motion.status == "passed":
            body = remove_leader(body, motion, ctx.turn)
            logs.append(inbox_item(ctx.turn, ORG, "boss_removed"))
    if body.leader_id is None:
        seniority = {c.person_id: c.seniority for c in uw.councillors}
        removed = {
            m.subject_id for m in motions if m.kind == "remove_leader" and m.status == "passed"
        }
        eligible = [m.person_id for m in body.members if m.person_id not in removed]
        body = succeed(body, ctx.turn, lambda pid: seniority.get(pid, 0), eligible=eligible)
    uw = replace(uw, council=body, motions=tuple(motions), next_motion_id=mid)
    return ctx.with_state(ctx.state.with_sub(uw)).log(*logs)


PHASES = (
    ("decisions", "apply_orders", apply_orders, (), ()),
    ("operations", "collect_tax", collect_tax, (), ()),
    ("operations", "run_collection", run_collection, ("collect_tax",), ()),
    ("revenue", "launder", launder, (), ()),
    ("world", "heat_month", heat_month, (), ("contest",)),
    ("world", "contest", contest, (), ()),
    ("checks", "investigations", investigations, (), ()),
    ("checks", "council", council, ("investigations",), ()),
)


def setup(state: CoreState, rng: RngFactory) -> tuple[CoreState, LedgerBalances]:
    del rng
    terr = TerritoryState(
        (
            Plaza(1, ORG, 6_000, 4_000_000, 1_500),
            Plaza(2, ORG, 4_500, 2_500_000, 2_500),
            Plaza(3, RIVAL_ORG, 7_000, 3_000_000, 1_000),
        )
    )
    members = tuple(Member(pid, w, 60.0) for pid, w in ((101, 3), (102, 2), (103, 2), (104, 1)))
    uw = UnderworldState(
        council=Body(1, "council", members, leader_id=101),
        councillors=(
            Councillor(101, 20, ambition=0.9),
            Councillor(102, 12, ambition=0.4),
            Councillor(103, 15, ambition=0.7),
            Councillor(104, 3, ambition=0.2),
        ),
        informants=(Informant(201, 102, loyalty=0.31),),
    )
    state = state.with_sub(terr).with_sub(uw).with_sub(HeatState().add("org", ORG, 1_500))
    balances = {(ORG, CLEAN_CASH, "USD"): 50_000_00, (ORG, CLEAN_EQUITY, "USD"): -50_000_00}
    return state, balances


def decisions(turn: int) -> Orders:
    return Orders(
        launder_cents=3_000_000 if turn % 3 == 2 else 0,
        case_response="lie_low" if turn % 4 == 1 else None,
    )


SPECS = (
    SubStateSpec("heat", HeatState, HeatState()),
    SubStateSpec("territory", TerritoryState, TerritoryState()),
    SubStateSpec("underworld", UnderworldState, UnderworldState()),
)


def consumer() -> Consumer:
    return Consumer(
        game=GAME,
        start_ym=(2026, 1),
        start_turn=0,
        streams=STREAMS,
        chart=CHART,
        specs=SPECS,
        phases=PHASES,
        kpis=(HeatKpis(), TerritoryKpis()),
        effects=EffectRegistry((AddHeat(),)),
        entity_ids=(ORG, RIVAL_ORG),
        setup=setup,
        decisions=decisions,
    )
