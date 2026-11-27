"""Guard 11 (plan section 6): the consumer contracts, and Plaza's five requirements (plan 2.4),
each exercised by the stub third consumer, `plaza_like`."""

from __future__ import annotations

import itertools
from dataclasses import replace

import pytest

from simcore.cases import case_view
from simcore.interfaces import Effect, gather_work
from simcore.kernel.errors import BookError, HiddenValueError
from simcore.kernel.ledger import LedgerEntry, LedgerLine, account_balance
from simcore.state import decode_state, encode_state, state_digest
from simcore.turn import advance_turn
from simcore_llm.prompts import PublicFacts
from tests.consumers import harness, plaza_like, pt_like, tst_like
from tests.consumers.plaza_like import (
    CHART,
    DIRTY_CASH,
    INVESTIGATION,
    ORG,
    CouncillorView,
    HeatState,
    Plaza,
    PlazaTaxes,
    TerritoryState,
    UnderworldState,
)

CONSUMERS = {m.GAME: m.consumer for m in (pt_like, tst_like, plaza_like)}


@pytest.mark.parametrize("game", sorted(CONSUMERS))
def test_24_turns_twice_give_identical_digests(game: str) -> None:
    consumer = CONSUMERS[game]()
    assert harness.play(consumer, 9, 24) == harness.play(consumer, 9, 24)


@pytest.mark.parametrize("game", sorted(CONSUMERS))
@pytest.mark.parametrize("shuffle", [1, 2, 3])
def test_registration_order_changes_nothing(game: str, shuffle: int) -> None:
    consumer = CONSUMERS[game]()
    assert harness.registry(consumer, shuffle).describe() == harness.registry(consumer).describe()
    assert harness.play(consumer, 4, 12, shuffle=shuffle) == harness.play(consumer, 4, 12)


@pytest.mark.parametrize("game", sorted(CONSUMERS))
def test_seeds_differ(game: str) -> None:
    consumer = CONSUMERS[game]()
    assert (
        harness.play(consumer, 1, 12)[-1]["digest"] != harness.play(consumer, 2, 12)[-1]["digest"]
    )


def test_pt_order_reproduces_pt_turn_py() -> None:
    """SC-2's acceptance shape: PT's phases registered in reverse land in PT's hand order."""
    names = [d.split(".")[1] for d in harness.registry(pt_like.consumer()).describe()]
    assert names == list(pt_like.PT_ORDER)


def test_tst_order_reproduces_tst_turn_py() -> None:
    names = [d.split(".")[1] for d in harness.registry(tst_like.consumer()).describe()]
    assert names == list(tst_like.TST_ORDER)


def test_tst_like_runs_negative_turns() -> None:
    records = harness.play(tst_like.consumer(), 3, 30)
    assert records[0]["turn"] == -24 and records[-1]["turn"] == 5


def test_every_state_round_trips_and_resumes() -> None:
    """A save after any turn reloads to the same digest and plays on identically."""
    for game, make in sorted(CONSUMERS.items()):
        consumer = make()
        reg = harness.registry(consumer)
        state, balances, rng = harness.new_game(consumer, 6)
        for _ in range(8):
            r = advance_turn(
                reg,
                state,
                consumer.decisions(state.turn),
                rng,
                data=consumer.effects,
                chart=consumer.chart,
                balances=balances,
                kpis=consumer.kpis,
                entity_ids=consumer.entity_ids,
            )
            reloaded = decode_state(state.registry, encode_state(r.new_state))
            assert state_digest(reloaded) == state_digest(r.new_state), game
            state, balances = reloaded, r.balances
        assert state_digest(state) == harness.play(consumer, 6, 8)[-1]["digest"], game


# --- Plaza requirement 1: phase registry and composable sub-states ------------------------


def test_plaza_1_registers_its_own_sub_states_and_phases() -> None:
    consumer = plaza_like.consumer()
    order = harness.registry(consumer).describe()
    assert order == (
        "decisions.apply_orders",
        "operations.collect_tax",
        "operations.run_collection",
        "revenue.launder",
        "world.heat_month",
        "world.contest",
        "checks.investigations",
        "checks.council",
    )
    state, _, _ = harness.new_game(consumer, 1)
    assert sorted(state.subs) == ["heat", "territory", "underworld"]
    assert state.sub(TerritoryState).plazas[0].holder == ORG
    records = harness.play(consumer, 1, 24)
    moved = {
        k for a, b in itertools.pairwise(records) for k in a["subs"] if a["subs"][k] != b["subs"][k]
    }
    assert moved == {"heat", "territory", "underworld"}  # every sub-state is in the digest


# --- Plaza requirement 2: the multi-book ledger ------------------------------------------


def test_plaza_2_dirty_and_clean_books_with_a_leaky_bridge() -> None:
    consumer = plaza_like.consumer()
    records = harness.play(consumer, 2, 24)
    final = records[-1]["balances"]
    laundered = -final.get("1:4100_front_revenue:USD", 0)
    sent = final.get("1:D6000_laundered:USD", 0)
    assert sent > 0 and laundered == sent - sent * 1500 // 10_000  # 15% leaked
    assert sum(v for k, v in final.items() if k.split(":")[1].startswith("D")) == 0
    assert sum(v for k, v in final.items() if not k.split(":")[1].startswith("D")) == 0
    with pytest.raises(BookError):  # dirty cash can never be spent from the clean book
        CHART.check(
            LedgerEntry(0, ORG, "x", (LedgerLine("5000_costs", 5), LedgerLine(DIRTY_CASH, -5)))
        )
    state, balances, _ = harness.new_game(consumer, 2)
    assert account_balance(balances, ORG, DIRTY_CASH) == 0
    assert sum(i.value_cents for i in gather_work(state, [PlazaTaxes()], ORG)) > 0


# --- Plaza requirement 3: generic case machinery -----------------------------------------


def test_plaza_3_investigations_run_on_the_case_machinery() -> None:
    outcomes: set[str] = set()
    responses = 0
    for seed in range(1, 9):
        consumer = plaza_like.consumer()
        reg = harness.registry(consumer)
        state, balances, rng = harness.new_game(consumer, seed)
        for _ in range(30):
            r = advance_turn(
                reg,
                state,
                consumer.decisions(state.turn),
                rng,
                data=consumer.effects,
                chart=consumer.chart,
                balances=balances,
                kpis=consumer.kpis,
                entity_ids=consumer.entity_ids,
            )
            state, balances = r.new_state, r.balances
            for c in state.sub(UnderworldState).cases:
                v = case_view(INVESTIGATION, c, state.turn)
                assert v.odds_low_bp <= c.true_odds_bp <= v.odds_high_bp
        cases = state.sub(UnderworldState).cases
        assert cases, f"seed {seed}: heat never opened an investigation"
        outcomes |= {c.outcome for c in cases if c.outcome}
        responses += sum(len(c.responses) for c in cases)
    assert {"acquitted", "convicted"} <= outcomes and responses > 0


# --- Plaza requirement 4: the governing body ---------------------------------------------


def test_plaza_4_the_council_removes_and_succeeds() -> None:
    consumer = plaza_like.consumer()
    reg = harness.registry(consumer)
    state, balances, rng = harness.new_game(consumer, 1)
    leaders = []
    for _ in range(36):
        r = advance_turn(
            reg,
            state,
            consumer.decisions(state.turn),
            rng,
            data=consumer.effects,
            chart=consumer.chart,
            balances=balances,
            kpis=consumer.kpis,
            entity_ids=consumer.entity_ids,
        )
        state, balances = r.new_state, r.balances
        body = state.sub(UnderworldState).council
        assert (body.leader_id is None) == (
            body.vacant_since is not None
        )  # leader or defined vacancy
        leaders.append(body.leader_id)
    motions = state.sub(UnderworldState).motions
    assert any(m.status == "passed" for m in motions)
    assert len(set(leaders)) > 2  # succession ran more than once
    # member order: tests/property's test_a_vote_is_the_same_for_any_member_order


# --- Plaza requirement 5: interfaces tested against heat and territory -------------------


def test_plaza_5_heat_and_territory_through_the_interfaces() -> None:
    consumer = plaza_like.consumer()
    records = harness.play(consumer, 5, 24)
    kpis = records[-1]["kpis"]
    assert set(kpis["1"]) == {"org_heat", "hottest_site", "plazas_held", "mean_control_bp"}
    heats = [r["kpis"]["1"]["org_heat"] for r in records]
    assert len(set(heats)) > 5  # heat moves every month
    # slow decay: with no activity heat falls by 4% a month, never jumps
    h = HeatState().add("org", ORG, 5_000)
    trail = [h.get("org", ORG)]
    for _ in range(12):
        h = h.decayed()
        trail.append(h.get("org", ORG))
    assert all(0 < b < a and a - b <= a * 4 // 100 + 1 for a, b in itertools.pairwise(trail))
    # the effect type validates and clamps what an event or LLM proposes
    state, _, _ = harness.new_game(consumer, 5)
    out = consumer.effects.apply(state, [Effect.of("add_heat", ORG, scope="org", points=99_999)])
    assert out.sub(HeatState).get("org", ORG) == state.sub(HeatState).get("org", ORG) + 2_000
    # territory changes hands through contest, and the work source follows the holder
    held = [r["kpis"]["1"]["plazas_held"] for r in harness.play(consumer, 3, 36)]
    assert held[0] == 2
    taken = state.with_sub(state.sub(TerritoryState).put(Plaza(1, 2, 2_000, 4_000_000, 1_500)))
    assert [i.key for i in gather_work(taken, [PlazaTaxes()], ORG)] == [2]


def test_plaza_hidden_values_never_reach_a_prompt() -> None:
    """ADR-0023 section 3: plant sentinels in every hidden field and build a prompt from the
    state's public facts; no sentinel appears, and passing a hidden record is refused."""
    consumer = plaza_like.consumer()
    reg = harness.registry(consumer)
    state, balances, rng = harness.new_game(consumer, 8)
    uw = state.sub(UnderworldState)
    sentinels = (0.987654321, 0.123456789)
    state = state.with_sub(
        replace(
            uw,
            informants=tuple(replace(i, loyalty=sentinels[0]) for i in uw.informants),
            councillors=tuple(replace(c, ambition=sentinels[1]) for c in uw.councillors),
        )
    )
    while not any(c.open for c in state.sub(UnderworldState).cases):  # play on to a case
        r = advance_turn(
            reg,
            state,
            consumer.decisions(state.turn),
            rng,
            data=consumer.effects,
            chart=consumer.chart,
            balances=balances,
        )
        state, balances = r.new_state, r.balances
    uw = state.sub(UnderworldState)
    case = next(c for c in uw.cases if c.open)
    planted = replace(case, true_odds_bp=7_777)
    facts = (
        PublicFacts()
        .add("turn", state.turn)
        .add("case", case_view(INVESTIGATION, planted, state.turn))
        .add("council", [CouncillorView(c.person_id, c.seniority) for c in uw.councillors])
        .add("org_heat", state.sub(HeatState).get("org", ORG))
    )
    text = facts.render()
    for secret in ("0.987654321", "0.123456789", "7777", "7_777"):
        assert secret not in text
    with pytest.raises(HiddenValueError):
        PublicFacts().add("informant", uw.informants[0])
    with pytest.raises(HiddenValueError):
        PublicFacts().add("councillors", list(uw.councillors))
    with pytest.raises(HiddenValueError):
        PublicFacts().add("case", planted)
