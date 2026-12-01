"""What a fixture consumer declares, and how the tests play one (plan 2.4 item 5).

A consumer is a small fake game built only on sim-core's public interfaces: its stream
table, chart of books, sub-states, phases (registered in a given order, to show the order
never depends on it), KPI providers and effect types. `play` runs it for N turns and returns
one JSON-safe record per turn: the state digest, each sub-state's digest, the snapshot's
KPIs and the ledger balances.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from simcore.interfaces import AnyKpiProvider, EffectRegistry
from simcore.kernel.ledger import Chart, LedgerBalances, apply_entries
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.state import (
    CoreState,
    SaveMeta,
    SubStateRegistry,
    SubStateSpec,
    state_digest,
    sub_digests,
)
from simcore.turn import PhaseRegistry, advance_turn

type Registration = tuple[str, str, Callable[..., Any], tuple[str, ...], tuple[str, ...]]


@dataclass(frozen=True)
class Consumer:
    game: str
    start_ym: tuple[int, int]
    start_turn: int
    streams: StreamTable
    chart: Chart
    specs: Sequence[SubStateSpec]
    phases: Sequence[Registration]  # (slot, name, fn, after, before)
    kpis: Sequence[AnyKpiProvider]
    effects: EffectRegistry
    entity_ids: tuple[int, ...]
    setup: Callable[[CoreState, RngFactory], tuple[CoreState, LedgerBalances]]
    decisions: Callable[[int], object]


def registry(consumer: Consumer, shuffle: int | None = None) -> PhaseRegistry:
    """The consumer's phases registered in their listed order, or shuffled (a test's own
    seeded shuffle: registration order must not matter)."""
    regs = list(consumer.phases)
    if shuffle is not None:
        random.Random(shuffle).shuffle(regs)  # test-only ordering, not a sim draw
    reg = PhaseRegistry()
    for slot, name, fn, after, before in regs:
        reg.register(slot, name, fn, after=after, before=before)
    reg.freeze()
    return reg


def new_game(consumer: Consumer, seed: int) -> tuple[CoreState, LedgerBalances, RngFactory]:
    subs = SubStateRegistry(consumer.specs)
    meta = SaveMeta(
        name=f"{consumer.game}-{seed}",
        master_seed=seed,
        game=consumer.game,
        start_ym=consumer.start_ym,
        start_turn=consumer.start_turn,
    )
    rng = RngFactory(seed, consumer.streams)
    state, balances = consumer.setup(subs.new_state(meta), rng)
    return state, balances, rng


def play(
    consumer: Consumer, seed: int, turns: int, *, shuffle: int | None = None
) -> list[dict[str, Any]]:
    phases = registry(consumer, shuffle)
    state, balances, rng = new_game(consumer, seed)
    records: list[dict[str, Any]] = []
    for _ in range(turns):
        result = advance_turn(
            phases,
            state,
            consumer.decisions(state.turn),
            rng,
            balance=None,
            data=consumer.effects,
            chart=consumer.chart,
            balances=balances,
            kpis=consumer.kpis,
            entity_ids=consumer.entity_ids,
        )
        assert apply_entries(balances, result.ledger_entries, consumer.chart) == dict(
            result.balances
        )
        state, balances = result.new_state, result.balances
        snap = result.snapshot
        records.append(
            {
                "turn": state.turn - 1,
                "digest": state_digest(state),
                "subs": sub_digests(state),
                "kpis": {str(e.entity_id): {k: _json(v) for k, v in e.kpis} for e in snap.entities}
                if snap
                else {},
                "balances": {
                    f"{eid}:{acct}:{cur}": v
                    for (eid, acct, cur), v in sorted(balances.items())
                    if v
                },
                "entries": len(result.ledger_entries),
                "log": [i.kind for i in result.log_items],
            }
        )
    return records


def _json(v: object) -> object:
    return float.hex(v) if isinstance(v, float) else v
