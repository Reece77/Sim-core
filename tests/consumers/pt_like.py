"""A fixture consumer shaped like Partner Track (PT `0329497`): its twelve phase names in
their ADR-0006 slots, its three books (the firm's, the personal `9` book and the client-money
`C` book, with a bridge for a bill paid from client money), a partnership voted on with PT's
`vote` stream (28), a malpractice claim on `risk_case` (141), an automated billing area on
`auto_quality` (60), and the `partnership` alias of core stream 17. Turn 0 is January 2005.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

from simcore.cases import Case, CaseKind, OutcomeDef, ResponseDef, StageDef, open_case, respond
from simcore.cases import advance as advance_case
from simcore.governance import Body, Member, Motion, ballot_noise, tally, with_confidence
from simcore.interfaces import (
    AreaContext,
    AreaOutcome,
    Effect,
    EffectRegistry,
    KpiValue,
    clamp_param,
    run_areas,
)
from simcore.kernel.ledger import (
    Book,
    BookBridge,
    Chart,
    LedgerBalances,
    LedgerEntry,
    account_balance,
    bridge_transfer,
)
from simcore.kernel.money import pct_of
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.state import CoreState, SubStateSpec
from simcore.turn import TurnContext
from tests.consumers.harness import Consumer

GAME: Final = "pt_like"
FIRM: Final = 1
STREAMS: Final = StreamTable.build(
    {"demand": 20, "vote": 28, "auto_quality": 60, "risk_case": 141},
    aliases={"partnership": "governance"},
)
CASH, WIP, RECEIVABLES, FEES, SALARIES, CAPITAL = (
    "1000_cash",
    "1100_unbilled_wip",
    "1200_receivables",
    "4000_fees",
    "5000_associate_salaries",
    "3000_partners_capital",
)
CLIENT_BANK, OWED_TO_CLIENTS = "C1000_client_bank", "C2000_owed_to_clients"
PERSONAL_CASH, PERSONAL_EQUITY = "9100_personal_cash", "9900_personal_equity"
CHART: Final = Chart(
    books=(
        Book("firm", ""),
        Book("personal", "9", "person"),
        Book("client_money", "C", "third_party"),
    ),
    bridges=(
        BookBridge(
            "bill_paid",
            from_book="client_money",
            to_book="firm",
            from_account=CLIENT_BANK,
            from_contra=OWED_TO_CLIENTS,
            to_account=CASH,
            to_contra=RECEIVABLES,
        ),
    ),
)
CLAIM: Final = CaseKind(
    key="malpractice_claim",
    stages=(
        StageDef("demand", 1, 2, (ResponseDef("settle", ends_with="settled"),)),
        StageDef("litigation", 2, 4, (ResponseDef("contest", odds_shift_bp=500),)),
    ),
    win=OutcomeDef("defended", (Effect.of("reputation", FIRM, points=1.0),)),
    lose=OutcomeDef("liable", (Effect.of("reputation", FIRM, points=-4.0),)),
    settled=(OutcomeDef("settled", (Effect.of("reputation", FIRM, points=-1.0),)),),
)


@dataclass(frozen=True, slots=True)
class Practice:
    wip_cents: int = 0
    billed_cents: int = 0
    reputation: float = 50.0
    demand_hours: int = 0


@dataclass(frozen=True, slots=True)
class PartnershipState:
    body: Body = Body(1, "partnership", ())
    votes: tuple[Motion, ...] = ()
    next_vote_id: int = 1
    claims: tuple[Case, ...] = ()


class Reputation:
    name = "reputation"

    def validate(self, effect: Effect) -> Effect:
        return clamp_param(effect, "points", -10.0, 10.0)

    def apply(self, state: CoreState, effect: Effect) -> CoreState:
        pr = state.sub(Practice)
        points = float(dict(effect.params)["points"])
        return state.with_sub(replace(pr, reputation=min(max(pr.reputation + points, 0.0), 100.0)))


class FirmKpis:
    key = "firm"

    def kpis(self, state: CoreState, entity_id: int) -> dict[str, KpiValue]:
        pr = state.sub(Practice)
        return {
            "wip_cents": pr.wip_cents,
            "billed_cents": pr.billed_cents,
            "reputation": pr.reputation,
        }


class BillingArea:
    key = "billing"

    def month(self, ctx: AreaContext) -> AreaOutcome:
        pr = ctx.state.sub(Practice)
        share = 6_000 + int(ctx.quality * 3_000)  # bp of WIP the owner bills
        billed = pct_of(pr.wip_cents, share)
        entry = (
            (
                LedgerEntry.transfer(
                    turn=ctx.turn,
                    entity_id=FIRM,
                    memo="bills",
                    debit=RECEIVABLES,
                    credit=WIP,
                    amount=billed,
                ),
            )
            if billed
            else ()
        )
        pr = replace(pr, wip_cents=pr.wip_cents - billed, billed_cents=pr.billed_cents + billed)
        return AreaOutcome(ctx.state.with_sub(pr), entry)


def _noop(ctx: TurnContext) -> TurnContext:
    return ctx


def knowledge_progress(ctx: TurnContext) -> TurnContext:
    hours = int(ctx.rng.stream(ctx.turn, "demand", 0, 0).integers(800, 1_200))
    return ctx.with_state(ctx.state.with_sub(replace(ctx.state.sub(Practice), demand_hours=hours)))


def work_and_billing(ctx: TurnContext) -> TurnContext:
    pr = ctx.state.sub(Practice)
    value = pr.demand_hours * 25_000  # $250 an hour
    ctx = ctx.post(
        LedgerEntry.transfer(
            turn=ctx.turn, entity_id=FIRM, memo="work", debit=WIP, credit=FEES, amount=value
        )
    )
    ctx = ctx.with_state(ctx.state.with_sub(replace(pr, wip_cents=pr.wip_cents + value)))
    out = run_areas(
        ctx.state, (BillingArea(),), {(FIRM, "billing"): 0.7}, ctx.rng, "auto_quality", spread=0.15
    )
    ctx = ctx.with_state(out.state).post(*out.entries)
    # clients pay half of receivables from money held on account
    due = account_balance(ctx.balances, FIRM, RECEIVABLES) // 2
    held = account_balance(ctx.balances, FIRM, CLIENT_BANK)
    paid = min(due, held)
    if paid > 0:
        t = bridge_transfer(
            CHART,
            "bill_paid",
            turn=ctx.turn,
            entity_id=FIRM,
            memo="paid from client money",
            amount=paid,
            link=f"paid-{ctx.turn}",
        )
        ctx = ctx.post(t.sent, t.received)
    deposit = LedgerEntry.transfer(
        turn=ctx.turn,
        entity_id=FIRM,
        memo="client deposit",
        debit=CLIENT_BANK,
        credit=OWED_TO_CLIENTS,
        amount=20_000_000,
        book="client_money",
    )
    return ctx.post(deposit)


def payroll_and_operating_costs(ctx: TurnContext) -> TurnContext:
    return ctx.post(
        LedgerEntry.transfer(
            turn=ctx.turn,
            entity_id=FIRM,
            memo="payroll",
            debit=SALARIES,
            credit=CASH,
            amount=12_000_000,
        )
    )


def stage_checks(ctx: TurnContext) -> TurnContext:
    ps = ctx.state.sub(PartnershipState)
    rng, turn = ctx.rng, ctx.turn
    body = ps.body
    rep = ctx.state.sub(Practice).reputation
    for m in body.members:
        body = with_confidence(body, m.person_id, (rep - 50.0) / 10.0)
    votes = list(ps.votes)
    vid = ps.next_vote_id
    if turn % 6 == 5:  # a comp round each half-year, adopted at two thirds of points
        motion = Motion(vid, body.id, "comp_round", None, 6_667, turn)
        votes.append(
            tally(
                body,
                motion,
                lambda m: (m.confidence - 50.0) / 50.0,
                lambda pid: ballot_noise(rng, turn, "vote", vid, pid, 0.5),
            )
        )
        vid += 1
    claims = list(ps.claims)
    state = ctx.state
    effects = ctx.data
    assert isinstance(effects, EffectRegistry)
    if turn in (2, 11) and not any(c.open for c in claims):
        claims.append(
            open_case(
                CLAIM,
                case_id=len(claims) + 1,
                entity_id=FIRM,
                subject_id=7,
                turn=turn,
                true_odds_bp=5_500,
                gen=_claim_gen(ctx, len(claims) + 1),
            )
        )
    out = []
    for c in claims:
        if c.open and c.opened_turn != turn:
            if c.stage_index == 1 and not c.responses:
                c = respond(CLAIM, c, "contest", turn)
            c = advance_case(CLAIM, c, turn, _claim_gen(ctx, c.id))
            if not c.open:
                state = effects.apply(state, CLAIM.outcome(c.outcome or "").effects)
        out.append(c)
    ps = replace(
        state.sub(PartnershipState),
        body=body,
        votes=tuple(votes),
        next_vote_id=vid,
        claims=tuple(out),
    )
    return ctx.with_state(state.with_sub(ps))


def _claim_gen(ctx: TurnContext, claim_id: int):  # type: ignore[no-untyped-def]
    return ctx.rng.stream(ctx.turn, "risk_case", claim_id)


def people_updates(ctx: TurnContext) -> TurnContext:
    """The founder's drawings into the personal book (a separate book: its own entry)."""
    return ctx.post(
        LedgerEntry.transfer(
            turn=ctx.turn,
            entity_id=FIRM,
            memo="drawings",
            debit=PERSONAL_CASH,
            credit=PERSONAL_EQUITY,
            amount=1_500_000,
            book="personal",
        )
    )


# PT's PHASES tuple, ptk/sim/turn.py at 0329497, one per slot.
PT_ORDER: Final = (
    "apply_player_decisions",
    "delegate_and_rival_decisions",
    "knowledge_progress",
    "intake_and_staffing",
    "work_and_billing",
    "payroll_and_operating_costs",
    "financing",
    "people_updates",
    "market_and_macro_update",
    "stage_checks",
    "snapshot_and_month_end_report",
    "event_director_requests",
)
_BODIES = {
    "knowledge_progress": knowledge_progress,
    "work_and_billing": work_and_billing,
    "payroll_and_operating_costs": payroll_and_operating_costs,
    "people_updates": people_updates,
    "stage_checks": stage_checks,
}
SLOT_OF: Final = dict(
    zip(
        PT_ORDER,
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
PHASES = tuple((SLOT_OF[n], n, _BODIES.get(n, _noop), (), ()) for n in reversed(PT_ORDER))


def setup(state: CoreState, rng: RngFactory) -> tuple[CoreState, LedgerBalances]:
    del rng
    members = tuple(Member(pid, pts, 55.0) for pid, pts in ((1, 40), (2, 30), (3, 20), (4, 10)))
    state = state.with_sub(PartnershipState(body=Body(1, "partnership", members, leader_id=1)))
    return state, {(FIRM, CASH, "USD"): 500_000_000, (FIRM, CAPITAL, "USD"): -500_000_000}


SPECS = (
    SubStateSpec("practice", Practice, Practice()),
    SubStateSpec("partnership", PartnershipState, PartnershipState()),
)


def consumer() -> Consumer:
    return Consumer(
        game=GAME,
        start_ym=(2005, 1),
        start_turn=0,
        streams=STREAMS,
        chart=CHART,
        specs=SPECS,
        phases=PHASES,
        kpis=(FirmKpis(),),
        effects=EffectRegistry((Reputation(),)),
        entity_ids=(FIRM,),
        setup=setup,
        decisions=lambda turn: None,
    )
