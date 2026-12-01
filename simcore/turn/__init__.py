"""The turn pipeline: twelve fixed slots and a registry of phases (plan 2.4 item 1; SC-0005).

TST ADR-0006 fixed twelve phases and both games hand-wire them in `turn.py`. Here the twelve
are *slots*; a game registers phases into them with `(slot, name, fn, after=..., before=...)`.
Inside a slot the order is a topological sort of the after/before constraints with the
phase name as the tie-break, so neither registration order nor import order can change it.
The order is frozen once (`freeze()`), printed by `describe()`, and guarded by a test.

Each phase is a pure `TurnContext -> TurnContext` (TST ADR-0012). The context carries the
state, the decisions, the RNG factory, the game's balance and data objects, the chart of
books with the running balances, the entries and log so far, and `scratch`: per-turn values
one phase leaves for a later one, keyed by name (PT's `work`, `unserved`, ...).
"""

from __future__ import annotations

import heapq
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Final

from simcore.interfaces import AnyKpiProvider, Snapshot, build_snapshot
from simcore.kernel.errors import PhaseOrderError
from simcore.kernel.ledger import SINGLE_BOOK, Chart, LedgerBalances, LedgerEntry, apply_entries
from simcore.kernel.log import LogItem
from simcore.kernel.rng import RngFactory
from simcore.state import CoreState

# The twelve slots, in order, with TST's (ADR-0006) and PT's phase names for each.
SLOTS: Final = (
    "decisions",  # apply_player_decisions (both)
    "actors",  # rival_decisions (TST) / delegate_and_rival_decisions (PT)
    "progress",  # research_progress / knowledge_progress
    "operations",  # production_and_capacity / intake_and_staffing
    "revenue",  # sales_revenue_churn / work_and_billing
    "costs",  # payroll_and_operating_costs (both)
    "financing",  # financing (both)
    "people",  # people_updates (both)
    "world",  # market_and_macro_update (both)
    "checks",  # stage_checks (both)
    "report",  # snapshot_and_month_end_report (both)
    "requests",  # event_director_requests (both)
)


@dataclass(frozen=True, slots=True)
class TurnContext:
    state: CoreState
    decisions: object
    rng: RngFactory
    balance: object  # the game's validated balance config
    data: object  # the game's validated data
    chart: Chart
    opening_balances: LedgerBalances
    balances: LedgerBalances
    entries: tuple[LedgerEntry, ...] = ()
    log_items: tuple[LogItem, ...] = ()
    snapshot: Snapshot | None = None
    scratch: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))
    start: CoreState | None = None  # the state the turn began from

    @property
    def turn(self) -> int:
        return self.state.turn

    def post(self, *entries: LedgerEntry) -> TurnContext:
        return replace(
            self,
            entries=self.entries + entries,
            balances=apply_entries(self.balances, entries, self.chart),
        )

    def log(self, *items: LogItem) -> TurnContext:
        return replace(self, log_items=self.log_items + items)

    def put(self, key: str, value: object) -> TurnContext:
        updated = dict(self.scratch)
        updated[key] = value
        return replace(self, scratch=MappingProxyType(updated))

    def get(self, key: str, default: object = None) -> object:
        return self.scratch.get(key, default)

    def with_state(self, state: CoreState) -> TurnContext:
        return replace(self, state=state)


type Phase = Callable[[TurnContext], TurnContext]


@dataclass(frozen=True, slots=True)
class PhaseSpec:
    slot: str
    name: str
    fn: Phase
    after: tuple[str, ...] = ()
    before: tuple[str, ...] = ()


class PhaseRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, PhaseSpec] = {}
        self._order: tuple[PhaseSpec, ...] | None = None

    def register(
        self,
        slot: str,
        name: str,
        fn: Phase,
        *,
        after: Iterable[str] = (),
        before: Iterable[str] = (),
    ) -> None:
        if self._order is not None:
            raise PhaseOrderError("the phase order is frozen")
        if slot not in SLOTS:
            raise PhaseOrderError(f"unknown slot {slot!r}; slots are {', '.join(SLOTS)}")
        if name in self._specs:
            raise PhaseOrderError(f"phase {name!r} is already registered")
        self._specs[name] = PhaseSpec(slot, name, fn, tuple(after), tuple(before))

    def freeze(self) -> tuple[PhaseSpec, ...]:
        if self._order is None:
            self._order = _order(self._specs)
        return self._order

    @property
    def order(self) -> tuple[PhaseSpec, ...]:
        return self.freeze()

    def describe(self) -> tuple[str, ...]:
        """`slot.name` per phase in run order (the printed order the guard test compares)."""
        return tuple(f"{p.slot}.{p.name}" for p in self.freeze())


def _order(specs: Mapping[str, PhaseSpec]) -> tuple[PhaseSpec, ...]:
    slot_index = {s: i for i, s in enumerate(SLOTS)}
    edges: dict[str, set[str]] = {n: set() for n in specs}  # a -> b: a runs before b
    for spec in specs.values():
        for other in spec.after:
            _edge(specs, slot_index, edges, other, spec.name)
        for other in spec.before:
            _edge(specs, slot_index, edges, spec.name, other)
    ordered: list[PhaseSpec] = []
    for slot in SLOTS:
        members = sorted(n for n, s in specs.items() if s.slot == slot)
        indegree = {n: 0 for n in members}
        for a in members:
            for b in edges[a]:
                if b in indegree:
                    indegree[b] += 1
        ready = [n for n in members if indegree[n] == 0]
        heapq.heapify(ready)
        done = 0
        while ready:
            name = heapq.heappop(ready)
            ordered.append(specs[name])
            done += 1
            for b in sorted(edges[name]):
                if b in indegree:
                    indegree[b] -= 1
                    if indegree[b] == 0:
                        heapq.heappush(ready, b)
        if done != len(members):
            stuck = sorted(n for n, d in indegree.items() if d > 0)
            raise PhaseOrderError(f"cycle in slot {slot}: {', '.join(stuck)}")
    return tuple(ordered)


def _edge(
    specs: Mapping[str, PhaseSpec],
    slot_index: Mapping[str, int],
    edges: dict[str, set[str]],
    first: str,
    then: str,
) -> None:
    for n in (first, then):
        if n not in specs:
            raise PhaseOrderError(f"unknown phase {n!r} in an ordering constraint")
    a, b = slot_index[specs[first].slot], slot_index[specs[then].slot]
    if a > b:
        raise PhaseOrderError(f"{first!r} cannot run before {then!r}: it is in a later slot")
    if a == b:
        edges[first].add(then)


@dataclass(frozen=True, slots=True)
class TurnResult:
    new_state: CoreState
    ledger_entries: tuple[LedgerEntry, ...]
    log_items: tuple[LogItem, ...]
    snapshot: Snapshot | None
    balances: LedgerBalances
    scratch: Mapping[str, object]


def advance_turn(
    phases: PhaseRegistry,
    state: CoreState,
    decisions: object,
    rng: RngFactory,
    *,
    balance: object = None,
    data: object = None,
    chart: Chart = SINGLE_BOOK,
    balances: LedgerBalances | None = None,
    kpis: Iterable[AnyKpiProvider] = (),
    entity_ids: Iterable[int] = (),
) -> TurnResult:
    """Run one turn: every registered phase in the frozen order, then the snapshot from the
    KPI providers (unless a phase already set one; a `LedgerKpiProvider` reads the closing
    balances), then the turn counter moves on. Pure: the same inputs give the same result."""
    opening = MappingProxyType(dict(balances or {}))
    ctx = TurnContext(
        state=state,
        decisions=decisions,
        rng=rng,
        balance=balance,
        data=data,
        chart=chart,
        opening_balances=opening,
        balances=opening,
        start=state,
    )
    for spec in phases.freeze():
        ctx = spec.fn(ctx)
    snapshot = ctx.snapshot
    providers = tuple(kpis)
    if snapshot is None and providers:
        snapshot = build_snapshot(ctx.state, providers, tuple(entity_ids), balances=ctx.balances)
    return TurnResult(
        new_state=ctx.state.with_turn(ctx.state.turn + 1),
        ledger_entries=ctx.entries,
        log_items=ctx.log_items,
        snapshot=snapshot,
        balances=ctx.balances,
        scratch=ctx.scratch,
    )


__all__ = [
    "SLOTS",
    "Phase",
    "PhaseRegistry",
    "PhaseSpec",
    "TurnContext",
    "TurnResult",
    "advance_turn",
]
