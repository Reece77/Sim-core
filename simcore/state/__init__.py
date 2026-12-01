"""Composable game state: registered sub-states on a core state (plan 2.4 item 1; SC-0003).

A game's state is a `CoreState`: save metadata, the turn, and one value per registered
sub-state, held in a mapping sorted by key. A sub-state is a frozen dataclass declared with a
`SubStateSpec` (key, type, empty value, schema version). Access is typed (`state.sub(T)`),
replacement returns a new state, and every sub-state contributes to the state digest through
the canonical encoding that is also its save mapper contract (`encode_state`/`decode_state`).

In 0.1 the core owns no entity sub-states itself; people, employments and reveals join it in
0.2 (SC-2), when PT's people spine moves in.

0.4 (SC-0016): a game may keep its own root dataclass and make it a state root instead of
holding a `CoreState`: `RootState` gives a frozen root `sub`, `with_sub` and `with_turn` over
its own fields, one per registered sub-state (the field is named by the sub-state's key), and
`StateRoot` is the protocol both satisfy. The root's class and field order are the game's, so
a digest that hashes the root by class and fields does not move.
"""

from __future__ import annotations

import dataclasses
import typing
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, ClassVar, Protocol, Self, TypeVar, cast, runtime_checkable

from simcore.kernel.errors import SubStateError
from simcore.state.codec import Json, decode, digest_of, encode

S = TypeVar("S")


@dataclass(frozen=True, slots=True)
class SaveMeta:
    name: str
    master_seed: int
    game: str  # the consuming game's id (its own short name, or a test consumer's)
    start_ym: tuple[int, int]  # the month of turn 0
    start_turn: int = 0  # the first turn played (negative for a start before turn 0)
    status: str = "active"


@dataclass(frozen=True, slots=True)
class SubStateSpec:
    key: str
    type: type
    empty: object
    version: int = 1

    def __post_init__(self) -> None:
        if not self.key or not self.key.replace("_", "").isalnum() or self.key != self.key.lower():
            raise SubStateError(f"sub-state key {self.key!r} must be lower_snake_case")
        params = getattr(self.type, "__dataclass_params__", None)
        if params is None or not params.frozen:
            raise SubStateError(f"sub-state {self.key}: {self.type.__name__} must be frozen")
        if type(self.empty) is not self.type:
            raise SubStateError(f"sub-state {self.key}: empty value must be a {self.type}")
        if self.version < 1:
            raise SubStateError(f"sub-state {self.key}: version must be >= 1")


class SubStateRegistry:
    """The sub-states one game registers at start-up. Frozen once a state is built."""

    def __init__(self, specs: Iterable[SubStateSpec] = ()) -> None:
        self._specs: dict[str, SubStateSpec] = {}
        self._by_type: dict[type, SubStateSpec] = {}
        self._frozen = False
        for spec in specs:
            self.register(spec)

    def register(self, spec: SubStateSpec) -> SubStateSpec:
        if self._frozen:
            raise SubStateError("the registry is frozen")
        if spec.key in self._specs:
            raise SubStateError(f"sub-state {spec.key!r} is already registered")
        if spec.type in self._by_type:
            raise SubStateError(f"type {spec.type.__name__} is already registered")
        encode(spec.empty)  # refuse an unencodable type now, not at the first save
        self._specs[spec.key] = spec
        self._by_type[spec.type] = spec
        return spec

    def freeze(self) -> SubStateRegistry:
        self._frozen = True
        return self

    @property
    def specs(self) -> tuple[SubStateSpec, ...]:
        return tuple(self._specs[k] for k in sorted(self._specs))

    def spec_for(self, kind: type | str) -> SubStateSpec:
        spec = self._specs.get(kind) if isinstance(kind, str) else self._by_type.get(kind)
        if spec is None:
            raise SubStateError(f"sub-state {kind!r} is not registered")
        return spec

    def new_state(self, meta: SaveMeta, turn: int | None = None) -> CoreState:
        self.freeze()
        subs = {s.key: s.empty for s in self.specs}
        return CoreState(meta, meta.start_turn if turn is None else turn, _frozen_map(subs), self)


def _frozen_map(values: Mapping[str, object]) -> Mapping[str, object]:
    return MappingProxyType(dict(sorted(values.items())))


@dataclass(frozen=True, slots=True)
class CoreState:
    meta: SaveMeta
    turn: int  # the next turn to be played
    subs: Mapping[str, object]
    registry: SubStateRegistry = dataclasses.field(compare=False, repr=False)

    def sub(self, kind: type[S]) -> S:
        spec = self.registry.spec_for(kind)
        return cast(S, self.subs[spec.key])

    def with_sub(self, value: object) -> CoreState:
        spec = self.registry.spec_for(type(value))
        updated = dict(self.subs)
        updated[spec.key] = value
        return dataclasses.replace(self, subs=MappingProxyType(updated))

    def with_turn(self, turn: int) -> CoreState:
        return dataclasses.replace(self, turn=turn)

    def with_meta(self, **changes: Any) -> CoreState:
        return dataclasses.replace(self, meta=dataclasses.replace(self.meta, **changes))


@runtime_checkable
class StateRoot(Protocol):
    """What the core's machinery needs of a game state: `CoreState` and any `RootState`."""

    @property
    def turn(self) -> int: ...

    def sub(self, kind: type[S]) -> S: ...

    def with_sub(self, value: object) -> Self: ...

    def with_turn(self, turn: int) -> Self: ...


class RootState:
    """A mixin making a game's own frozen root dataclass a state root (0.4; SC-0016).

    The subclass declares `__substates__: ClassVar[SubStateRegistry] = ...`; each registered
    sub-state is the root's field named by its key, of its type. `check_root` checks that at
    start-up. The mixin adds no field and no slot, so the root's own fields, their order and
    the class's name are what a digest sees, exactly as before."""

    __slots__ = ()
    __substates__: ClassVar[SubStateRegistry]

    def sub(self, kind: type[S]) -> S:
        spec = type(self).__substates__.spec_for(kind)
        return cast(S, getattr(self, spec.key))

    def with_sub(self, value: object) -> Self:
        spec = type(self).__substates__.spec_for(type(value))
        return cast(Self, dataclasses.replace(cast(Any, self), **{spec.key: value}))

    def with_turn(self, turn: int) -> Self:
        return cast(Self, dataclasses.replace(cast(Any, self), turn=turn))


def check_root(cls: type) -> None:
    """Refuse a root class that is not a frozen dataclass with an int `turn` and one field per
    registered sub-state (named by its key, annotated with its type)."""
    params = getattr(cls, "__dataclass_params__", None)
    if params is None or not params.frozen:
        raise SubStateError(f"state root {cls.__name__} must be a frozen dataclass")
    registry = getattr(cls, "__substates__", None)
    if not isinstance(registry, SubStateRegistry):
        raise SubStateError(f"state root {cls.__name__} declares no __substates__ registry")
    fields = {f.name: f for f in dataclasses.fields(cls)}
    if "turn" not in fields:
        raise SubStateError(f"state root {cls.__name__} has no turn field")
    hints = typing.get_type_hints(cls)
    if hints.get("turn") is not int:
        raise SubStateError(f"state root {cls.__name__}: turn must be an int")
    for spec in registry.specs:
        if spec.key not in fields:
            raise SubStateError(f"state root {cls.__name__} has no field {spec.key!r}")
        if hints.get(spec.key) is not spec.type:
            raise SubStateError(
                f"state root {cls.__name__}: field {spec.key} is not a {spec.type.__name__}"
            )


def root_digest(root: object) -> str:
    """sha256 over the canonical encoding of a game's root (any encodable dataclass)."""
    return digest_of(encode(root))


def root_sub_digests(root: RootState) -> dict[str, str]:
    """Each registered sub-state's digest on a `RootState`, to say which one moved."""
    return {s.key: digest_of(encode(getattr(root, s.key))) for s in type(root).__substates__.specs}


def encode_state(state: CoreState) -> dict[str, Json]:
    """The save mapper contract: everything a game persists, as canonical JSON-safe data."""
    return {
        "meta": encode(state.meta),
        "turn": state.turn,
        "subs": {
            spec.key: {"version": spec.version, "value": encode(state.subs[spec.key])}
            for spec in state.registry.specs
        },
    }


def decode_state(registry: SubStateRegistry, data: Mapping[str, Json]) -> CoreState:
    """Rebuild a state; a save missing a registered sub-state (or carrying an unknown one, or
    one at another schema version) fails to load."""
    registry.freeze()
    raw = data.get("subs")
    if not isinstance(raw, dict):
        raise SubStateError("save has no sub-states")
    keys = {s.key for s in registry.specs}
    missing, extra = keys - set(raw), set(raw) - keys
    if missing:
        raise SubStateError(f"save is missing sub-states {sorted(missing)}")
    if extra:
        raise SubStateError(f"save has unregistered sub-states {sorted(extra)}")
    subs: dict[str, object] = {}
    for spec in registry.specs:
        entry = raw[spec.key]
        if not isinstance(entry, dict) or entry.get("version") != spec.version:
            raise SubStateError(f"sub-state {spec.key}: saved at another schema version")
        subs[spec.key] = decode(spec.type, entry["value"])
    meta = decode(SaveMeta, data["meta"])
    turn = data["turn"]
    if not isinstance(turn, int):
        raise SubStateError("save turn must be an int")
    return CoreState(meta, turn, _frozen_map(subs), registry)


def state_digest(state: CoreState) -> str:
    """sha256 over the canonical encoding: equal states give equal digests across processes."""
    return digest_of(encode_state(state))


def sub_digests(state: CoreState) -> dict[str, str]:
    """Each sub-state's own digest, to say which one moved when a state digest differs."""
    return {s.key: digest_of(encode(state.subs[s.key])) for s in state.registry.specs}


__all__ = [
    "CoreState",
    "RootState",
    "SaveMeta",
    "StateRoot",
    "SubStateRegistry",
    "SubStateSpec",
    "check_root",
    "decode_state",
    "encode_state",
    "root_digest",
    "root_sub_digests",
    "state_digest",
    "sub_digests",
]
