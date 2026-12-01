"""The extension points a game implements (plan 2.1 and 2.4 item 5; SC-0006).

0.x interfaces: changeable in a minor release until the third game's PL-M3a milestone runs
on them, then frozen at 1.0. Each is exercised by all three fixture consumers in tests.

- `KpiProvider`: named month-end numbers per entity; `build_snapshot` merges providers.
  `LedgerKpiProvider` (0.4) reads the month's closing balances as well (the ledger is not
  part of the state), passed to `build_snapshot(..., balances=...)`.
- `EffectType`: a named, validated and clamped change to state (event choices, case
  outcomes, LLM proposals all go through one, so nothing untrusted writes state).
- `AreaRule`: an automated area an owner runs each month at a quality the machinery draws
  from a stream the game passes in (PT's automation areas).
- `WorkSource`: the work an entity can take on this month, as sorted items.
- `Hooks`: a named single provider for a cross-system call (PT's `delegate_hiring`).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from simcore.kernel.errors import InvalidEffectError, RegistryError
from simcore.kernel.ledger import LedgerBalances, LedgerEntry
from simcore.kernel.log import LogItem
from simcore.kernel.rng import RngFactory

if TYPE_CHECKING:
    from simcore.state import CoreState, StateRoot

type KpiValue = int | float | None

# --- KPIs and the month-end snapshot ------------------------------------------------------


@runtime_checkable
class KpiProvider(Protocol):
    """0.4: `state` is the game's state root, a `CoreState` or the game's own `RootState`
    (SC-0016), so an implementation may type it as its own root."""

    key: str

    def kpis(self, state: Any, entity_id: int) -> Mapping[str, KpiValue]: ...


@runtime_checkable
class LedgerKpiProvider(Protocol):
    """A provider whose KPIs read the closing balances (cash, receivables, equity): the
    month's balances after every entry, which `build_snapshot` is given by the game (0.4)."""

    key: str

    def ledger_kpis(
        self, state: Any, entity_id: int, balances: LedgerBalances
    ) -> Mapping[str, KpiValue]: ...


type AnyKpiProvider = KpiProvider | LedgerKpiProvider


@dataclass(frozen=True, slots=True)
class EntitySnapshot:
    entity_id: int
    kpis: tuple[tuple[str, KpiValue], ...]  # sorted by name

    def get(self, name: str) -> KpiValue:
        return dict(self.kpis)[name]


@dataclass(frozen=True, slots=True)
class Snapshot:
    turn: int
    entities: tuple[EntitySnapshot, ...]  # sorted by entity id


def build_snapshot(
    state: StateRoot,
    providers: Iterable[AnyKpiProvider],
    entity_ids: Iterable[int],
    *,
    balances: LedgerBalances | None = None,
) -> Snapshot:
    """Every provider's KPIs for each entity; two providers naming one KPI is an error. A
    `LedgerKpiProvider` reads `balances` (the closing balances), which must then be given."""
    ordered = sorted(providers, key=lambda p: p.key)
    rows = []
    for eid in sorted(set(entity_ids)):
        merged: dict[str, KpiValue] = {}
        for provider in ordered:
            for name, value in _provider_kpis(provider, state, eid, balances).items():
                if name in merged:
                    raise RegistryError(f"KPI {name!r} is provided twice")
                if isinstance(value, bool):
                    raise RegistryError(f"KPI {name!r} must be a number or None")
                merged[name] = value
        rows.append(EntitySnapshot(eid, tuple(sorted(merged.items()))))
    return Snapshot(state.turn, tuple(rows))


def _provider_kpis(
    provider: AnyKpiProvider, state: StateRoot, entity_id: int, balances: LedgerBalances | None
) -> Mapping[str, KpiValue]:
    if isinstance(provider, LedgerKpiProvider):
        if balances is None:
            raise RegistryError(f"KPI provider {provider.key!r} needs the closing balances")
        return provider.ledger_kpis(state, entity_id, balances)
    return provider.kpis(state, entity_id)


# --- Effects ----------------------------------------------------------------------------

type ParamValue = int | float | str


@dataclass(frozen=True, slots=True)
class Effect:
    type: str
    target: int
    params: tuple[tuple[str, ParamValue], ...] = ()  # sorted by name

    @classmethod
    def of(cls, type: str, target: int, **params: ParamValue) -> Effect:
        return cls(type, target, tuple(sorted(params.items())))


@runtime_checkable
class EffectType(Protocol):
    name: str

    def validate(self, effect: Effect) -> Effect:
        """Return the effect clamped to its bounds, or raise InvalidEffectError."""
        ...

    def apply(self, state: CoreState, effect: Effect) -> CoreState: ...


class EffectRegistry:
    def __init__(self, types: Iterable[EffectType] = ()) -> None:
        self._types: dict[str, EffectType] = {}
        for t in types:
            self.register(t)

    def register(self, effect_type: EffectType) -> None:
        if effect_type.name in self._types:
            raise RegistryError(f"effect type {effect_type.name!r} is already registered")
        self._types[effect_type.name] = effect_type

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._types))

    def validate(self, effect: Effect) -> Effect:
        effect_type = self._types.get(effect.type)
        if effect_type is None:
            raise InvalidEffectError(f"unknown effect type {effect.type!r}")
        return effect_type.validate(effect)

    def apply(self, state: CoreState, effects: Iterable[Effect]) -> CoreState:
        """Validate (clamp) then apply each effect in order."""
        for effect in effects:
            checked = self.validate(effect)
            state = self._types[checked.type].apply(state, checked)
        return state


def clamp_param(effect: Effect, name: str, low: float, high: float) -> Effect:
    """A copy of `effect` with numeric param `name` clamped to [low, high]; missing or
    non-numeric is an InvalidEffectError (the engine disposes, ADR-0005)."""
    params = dict(effect.params)
    value = params.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InvalidEffectError(f"effect {effect.type}: {name} must be a number")
    clamped = min(max(value, low), high)
    params[name] = type(value)(clamped) if isinstance(value, int) else float(clamped)
    return Effect(effect.type, effect.target, tuple(sorted(params.items())))


# --- Automated areas ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AreaContext:
    state: CoreState
    entity_id: int
    turn: int
    quality: float  # the owner's month, 0..1, drawn by the machinery


@dataclass(frozen=True, slots=True)
class AreaOutcome:
    state: CoreState
    entries: tuple[LedgerEntry, ...] = ()
    log: tuple[LogItem, ...] = ()


@runtime_checkable
class AreaRule(Protocol):
    key: str

    def month(self, ctx: AreaContext) -> AreaOutcome: ...


def run_areas(
    state: CoreState,
    rules: Iterable[AreaRule],
    owners: Mapping[tuple[int, str], float],
    rng: RngFactory,
    stream: str,
    *,
    spread: float,
) -> AreaOutcome:
    """Each owned area's month, in (area key, entity id) order. The owner's quality is their
    skill share (0..1, from `owners`) plus normal noise of sd `spread`, clamped to 0..1, drawn
    from the game's `stream` keyed (area index, entity id) so no area's draw depends on
    another's (PT's `auto_quality` keying)."""
    by_key = sorted(rules, key=lambda r: r.key)
    entries: list[LedgerEntry] = []
    logs: list[LogItem] = []
    for index, rule in enumerate(by_key):
        for (eid, key), skill in sorted(owners.items()):
            if key != rule.key:
                continue
            gen = rng.stream(state.turn, stream, index, eid)
            q = min(max(skill + float(gen.normal(0.0, spread)), 0.0), 1.0)
            out = rule.month(AreaContext(state, eid, state.turn, q))
            state = out.state
            entries.extend(out.entries)
            logs.extend(out.log)
    return AreaOutcome(state, tuple(entries), tuple(logs))


# --- Work ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WorkItem:
    source: str
    key: int  # the item's id within its source
    units: int  # tenths of an hour, shifts, loads: the source's unit, an integer
    value_cents: int


@runtime_checkable
class WorkSource(Protocol):
    key: str

    def work(self, state: CoreState, entity_id: int) -> Iterable[WorkItem]: ...


def gather_work(
    state: CoreState, sources: Iterable[WorkSource], entity_id: int
) -> tuple[WorkItem, ...]:
    """Every source's items for an entity, sorted by (source, key); integers only."""
    items: list[WorkItem] = []
    for source in sorted(sources, key=lambda s: s.key):
        for item in source.work(state, entity_id):
            if item.source != source.key:
                raise RegistryError(f"work item from {source.key} names source {item.source}")
            for v in (item.units, item.value_cents):
                if isinstance(v, bool) or not isinstance(v, int):
                    raise RegistryError(f"work item {item}: units and value must be ints")
            items.append(item)
    return tuple(sorted(items, key=lambda i: (i.source, i.key)))


# --- Hooks --------------------------------------------------------------------------------


@dataclass
class Hooks:
    """One provider per named hook, set once at start-up."""

    _providers: dict[str, Callable[..., object]] = field(default_factory=dict)

    def provide(self, name: str, fn: Callable[..., object]) -> None:
        if name in self._providers:
            raise RegistryError(f"hook {name!r} already has a provider")
        self._providers[name] = fn

    def get(self, name: str) -> Callable[..., object]:
        try:
            return self._providers[name]
        except KeyError:
            raise RegistryError(f"hook {name!r} has no provider") from None

    def names(self) -> Mapping[str, Callable[..., object]]:
        return MappingProxyType(dict(sorted(self._providers.items())))
