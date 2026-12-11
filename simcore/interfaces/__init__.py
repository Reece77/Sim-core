"""The extension points a game implements (plan 2.1 and 2.4 item 5; SC-0006).

Frozen at 1.0 (SC-0022): a 1.x minor may add to these, never change them incompatibly, and
no protocol here ever gains a member before 2.0. `Hooks` is experimental (outside the freeze,
`simcore._experimental`). Each is exercised by all three fixture consumers in tests.

1.0: every protocol's `key` or `name` is a read-only property, so a frozen dataclass's field
satisfies it under `mypy --strict` (PL-M7 decision 3). The protocols' state arguments are the
game's state root, a `CoreState` or its own `RootState` (SC-0016), typed `Any`;
`EffectRegistry.apply` returns the root it is given. The areas (`AreaContext`, `AreaOutcome`,
`run_areas`) stay typed on `CoreState`, as `TurnContext` does (SC-0022 decision 7).

- `KpiProvider`: named month-end numbers per entity; `build_snapshot` merges providers.
  `LedgerKpiProvider` (0.4) reads the month's closing balances as well (the ledger is not
  part of the state), passed to `build_snapshot(..., balances=...)`.
- `EffectType`: a named, validated and clamped change to state (event choices, case
  outcomes, LLM proposals all go through one, so nothing untrusted writes state). By rule
  (SC-0022), an effect moves no money and writes no log: `apply` returns the state only, and
  a cost or a report is the caller's, posted beside the effects (PL-M5b and PL-M7).
  Params are flat scalars; one change spread over several targets is several effects. 1.0:
  `Effect.source` names the cause for an explanation, `require_param` checks a param's kind,
  and `EffectRegistry.check` says which params the type clamped.
- `AreaRule`: an automated area an owner runs each month at a quality the machinery draws
  from a stream the game passes in (PT's automation areas). 0.5: `run_areas(..., data=...)`
  hands the game's data to every rule on `AreaContext.data`.
- `WorkSource`: the items of value an entity takes in this month (PT's fees for work,
  PL's area tax, TST's contracts), as sorted items.
- `Hooks` (experimental): a named single provider for a cross-system call.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, Protocol, runtime_checkable

from simcore.kernel.errors import InvalidEffectError, RegistryError
from simcore.kernel.ledger import LedgerBalances, LedgerEntry
from simcore.kernel.log import LogItem
from simcore.kernel.rng import RngFactory
from simcore.state import CoreState, StateRoot

# A KPI is a number or None (SC-0022). A band or a level is stored as its index, and the game
# names it when it shows it (PL-M7d decision 7).
type KpiValue = int | float | None

# --- KPIs and the month-end snapshot ------------------------------------------------------


@runtime_checkable
class KpiProvider(Protocol):
    """0.4: `state` is the game's state root, a `CoreState` or the game's own `RootState`
    (SC-0016), so an implementation may type it as its own root."""

    @property
    def key(self) -> str: ...

    def kpis(self, state: Any, entity_id: int) -> Mapping[str, KpiValue]: ...


@runtime_checkable
class LedgerKpiProvider(Protocol):
    """A provider whose KPIs read the closing balances (cash, receivables, equity): the
    month's balances after every entry, which `build_snapshot` is given by the game (0.4)."""

    @property
    def key(self) -> str: ...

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
    """A proposed change: its type, its target's id and flat scalar params (sorted by name).

    `source` (1.0) names the cause in the game's words (a raid, a war, an event's id), for an
    explanation of what moved a value; "" when the caller names none. The machinery never reads
    it, and validation keeps it. Set it with `with_source`, so a param may still be called
    `source` in `Effect.of`."""

    type: str
    target: int
    params: tuple[tuple[str, ParamValue], ...] = ()  # sorted by name
    source: str = ""

    @classmethod
    def of(cls, type: str, target: int, **params: ParamValue) -> Effect:
        return cls(type, target, tuple(sorted(params.items())))

    def with_source(self, source: str) -> Effect:
        """This effect, naming `source` as its cause (1.0)."""
        return replace(self, source=source)

    def param(self, name: str) -> ParamValue | None:
        """The param's value, or None when it is absent (1.0)."""
        return dict(self.params).get(name)


@runtime_checkable
class EffectType(Protocol):
    """A named change a game registers. `validate` clamps or refuses; `apply` returns the new
    state root only (by rule, an effect moves no money and writes no log: SC-0022)."""

    @property
    def name(self) -> str: ...

    def validate(self, effect: Effect) -> Effect:
        """Return the effect clamped to its bounds, or raise InvalidEffectError."""
        ...

    def apply(self, state: Any, effect: Effect) -> Any: ...


@dataclass(frozen=True, slots=True)
class Checked:
    """A validated effect and the names of the params its type changed (clamped), sorted (1.0).
    Empty `clamped` means the effect applies as proposed."""

    effect: Effect
    clamped: tuple[str, ...] = ()

    @property
    def was_clamped(self) -> bool:
        return bool(self.clamped)


def clamped_params(proposed: Effect, validated: Effect) -> tuple[str, ...]:
    """The params whose value or kind differs between `proposed` and `validated`, or that only
    one of them has, sorted (1.0)."""
    before, after = dict(proposed.params), dict(validated.params)
    return tuple(
        sorted(
            name
            for name in before.keys() | after.keys()
            if name not in before
            or name not in after
            or type(before[name]) is not type(after[name])
            or before[name] != after[name]
        )
    )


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

    def check(self, effect: Effect) -> Checked:
        """Validate `effect` and say which params its type clamped (1.0, PL-M5a and PL-M7's
        point 5): a caller that must report the value actually applied reads `checked.effect`,
        and one that must say an LLM proposal was clamped reads `checked.clamped`."""
        validated = self.validate(effect)
        return Checked(validated, clamped_params(effect, validated))

    def apply[S](self, state: S, effects: Iterable[Effect]) -> S:
        """Validate (clamp) then apply each effect in order, on the game's state root."""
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
    return replace(effect, params=tuple(sorted(params.items())))  # 1.0: keeps `source`


def require_param[K: (int, float, str)](effect: Effect, name: str, kind: type[K]) -> K:
    """The param `name` as `kind` (`int`, `float` or `str`), or InvalidEffectError when it is
    missing or of another kind (1.0, PL-M5a and PL-M7's point 3). `int` refuses a bool and a
    float; `float` accepts an int and returns it as a float; `str` takes a str only."""
    if kind not in (int, float, str):
        raise InvalidEffectError(f"effect {effect.type}: unsupported param kind {kind!r}")
    value = dict(effect.params).get(name)
    if value is None:
        raise InvalidEffectError(f"effect {effect.type}: {name} is missing")
    if kind is str:
        if isinstance(value, str):
            return kind(value)
    elif not isinstance(value, bool | str):
        if kind is int and isinstance(value, int):
            return kind(value)
        if kind is float:
            return kind(value)
    raise InvalidEffectError(f"effect {effect.type}: {name} must be {kind.__name__}")


# --- Automated areas ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AreaContext:
    """One owned area's month as a rule sees it.

    `data` (0.5) is whatever the game passed to `run_areas(..., data=...)`: its loaded data
    or balance section, typed by the rule (`cast` or `isinstance`). It is None when the game
    passed none. A rule may still close over its data in its constructor instead, as
    `WorkSource` implementations do (PL-M3a's interface report, note 2); both are supported.

    `state` stays typed `CoreState` in 1.x, as `TurnContext` does (SC-0022 decision 7): a rule
    reads it, so widening it to `Any` would break a game's `mypy --strict` (the 1.0 exit
    test). At run time any state root works; a game with its own root casts."""

    state: CoreState
    entity_id: int
    turn: int
    quality: float  # the owner's month, 0..1, drawn by the machinery
    data: object = None


@dataclass(frozen=True, slots=True)
class AreaOutcome:
    state: CoreState  # typed as `AreaContext.state` is (SC-0022 decision 7)
    entries: tuple[LedgerEntry, ...] = ()
    log: tuple[LogItem, ...] = ()


@runtime_checkable
class AreaRule(Protocol):
    """An automated area's month. 1.0: `key` is read-only, so a frozen dataclass is a rule."""

    @property
    def key(self) -> str: ...

    def month(self, ctx: AreaContext) -> AreaOutcome: ...


def run_areas(
    state: CoreState,
    rules: Iterable[AreaRule],
    owners: Mapping[tuple[int, str], float],
    rng: RngFactory,
    stream: str,
    *,
    spread: float,
    data: object = None,
) -> AreaOutcome:
    """Each owned area's month, in (area key, entity id) order. The owner's quality is their
    skill share (0..1, from `owners`) plus normal noise of sd `spread`, clamped to 0..1, drawn
    from the game's `stream` keyed (area index, entity id) so no area's draw depends on
    another's (PT's `auto_quality` keying). `data` reaches each rule as `AreaContext.data`
    (0.5); it is not read by the machinery and draws nothing.

    The stream is this call site's own (SC-0022): the keys (rule index, entity id) may meet
    another call site's keys on the same stream, so give `run_areas` a stream name of its own
    (PL-M7 decision 2)."""
    by_key = sorted(rules, key=lambda r: r.key)
    entries: list[LedgerEntry] = []
    logs: list[LogItem] = []
    for index, rule in enumerate(by_key):
        for (eid, key), skill in sorted(owners.items()):
            if key != rule.key:
                continue
            gen = rng.stream(state.turn, stream, index, eid)
            q = min(max(skill + float(gen.normal(0.0, spread)), 0.0), 1.0)
            out = rule.month(AreaContext(state, eid, state.turn, q, data))
            state = out.state
            entries.extend(out.entries)
            logs.extend(out.log)
    return AreaOutcome(state, tuple(entries), tuple(logs))


# --- Work ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WorkItem:
    """One item of value an entity takes in this month: fees for work (PT), an area's
    tax (PL), a contract's revenue (TST). `units` is the source's own measure of the item
    (tenths of an hour, shifts, loads), or 1 for an item that has none, such as a tax."""

    source: str
    key: int  # the item's id within its source
    units: int  # the source's unit, an integer; 1 when the item has no measure
    value_cents: int


@runtime_checkable
class WorkSource(Protocol):
    """A source of the items of value an entity takes in this month (fees, tax,
    contracts), by entity. A source that needs the game's data takes it in its constructor.
    1.0: `key` is read-only; `state` is the game's state root."""

    @property
    def key(self) -> str: ...

    def work(self, state: Any, entity_id: int) -> Iterable[WorkItem]: ...


def gather_work(
    state: StateRoot, sources: Iterable[WorkSource], entity_id: int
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
    """One provider per named hook, set once at start-up. Experimental (SC-0022): outside the
    1.0 freeze until a game calls it."""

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
