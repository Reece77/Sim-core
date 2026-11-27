"""Guards 7 and 8 (plan section 6): the phase registry and the sub-states (SC-0003, SC-0005)."""

from __future__ import annotations

import itertools
from dataclasses import dataclass

import pytest

from simcore.kernel.errors import PhaseOrderError, SubStateError
from simcore.state import (
    CoreState,
    SaveMeta,
    SubStateRegistry,
    SubStateSpec,
    decode_state,
    encode_state,
    state_digest,
)
from simcore.turn import SLOTS, PhaseRegistry, TurnContext


def _fn(ctx: TurnContext) -> TurnContext:
    return ctx


REGS = [
    ("people", "b", (), ()),
    ("people", "a", ("c",), ()),
    ("people", "c", (), ()),
    ("decisions", "z", (), ()),
    ("people", "d", (), ("a",)),
    ("world", "w", ("a",), ()),
]


def test_twelve_slots_in_adr_0006_order() -> None:
    assert len(SLOTS) == 12
    assert SLOTS[0] == "decisions" and SLOTS[-1] == "requests"


def test_the_order_is_the_same_for_any_registration_order() -> None:
    orders = set()
    for perm in itertools.permutations(REGS):
        reg = PhaseRegistry()
        for slot, name, after, before in perm:
            reg.register(slot, name, _fn, after=after, before=before)
        orders.add(reg.describe())
    assert orders == {("decisions.z", "people.b", "people.c", "people.d", "people.a", "world.w")}


@pytest.mark.parametrize(
    ("regs", "message"),
    [
        ([("nowhere", "a", (), ())], "unknown slot"),
        ([("people", "a", (), ()), ("people", "a", (), ())], "already registered"),
        ([("people", "a", ("b",), ()), ("people", "b", ("a",), ())], "cycle"),
        ([("people", "a", ("ghost",), ())], "unknown phase"),
        ([("people", "a", ("w",), ()), ("world", "w", (), ())], "later slot"),
    ],
)
def test_bad_registrations_fail(
    regs: list[tuple[str, str, tuple[str, ...], tuple[str, ...]]], message: str
) -> None:
    reg = PhaseRegistry()
    with pytest.raises(PhaseOrderError, match=message):
        for slot, name, after, before in regs:
            reg.register(slot, name, _fn, after=after, before=before)
        reg.freeze()


def test_the_order_freezes() -> None:
    reg = PhaseRegistry()
    reg.register("people", "a", _fn)
    reg.freeze()
    with pytest.raises(PhaseOrderError, match="frozen"):
        reg.register("people", "b", _fn)


@dataclass(frozen=True, slots=True)
class Alpha:
    xs: tuple[int, ...] = ()
    rate: float = 0.1


@dataclass(frozen=True, slots=True)
class Beta:
    name: str | None = None
    table: tuple[tuple[str, int], ...] = ()


@dataclass
class Mutable:
    x: int = 0


META = SaveMeta("s", 1, "test", (2010, 1))


def registry() -> SubStateRegistry:
    return SubStateRegistry(
        [SubStateSpec("alpha", Alpha, Alpha()), SubStateSpec("beta", Beta, Beta(), 2)]
    )


def test_typed_access_replacement_and_the_digest() -> None:
    state = registry().new_state(META)
    assert state.sub(Alpha) == Alpha()
    moved = state.with_sub(Alpha((1, 2), 0.3))
    assert state.sub(Alpha) == Alpha()  # the input is untouched
    assert moved.sub(Alpha).xs == (1, 2)
    assert state_digest(moved) != state_digest(state)
    assert state_digest(moved) == state_digest(
        registry().new_state(META).with_sub(Alpha((1, 2), 0.3))
    )


def test_round_trip_through_the_save_contract() -> None:
    state = registry().new_state(META).with_sub(Beta("x", (("a", 1),))).with_sub(Alpha((3,), 1 / 3))
    back = decode_state(registry(), encode_state(state))
    assert back.subs == state.subs and back.meta == state.meta and back.turn == state.turn
    assert state_digest(back) == state_digest(state)


def test_a_save_missing_or_adding_a_sub_state_fails_to_load() -> None:
    data = encode_state(registry().new_state(META))
    subs = dict(data["subs"])  # type: ignore[arg-type]
    del subs["beta"]
    with pytest.raises(SubStateError, match="missing"):
        decode_state(registry(), {**data, "subs": subs})
    with pytest.raises(SubStateError, match="unregistered"):
        decode_state(registry(), {**data, "subs": {**data["subs"], "gamma": {}}})  # type: ignore[dict-item]
    old = {**data["subs"], "beta": {"version": 1, "value": {}}}  # type: ignore[dict-item]
    with pytest.raises(SubStateError, match="schema version"):
        decode_state(registry(), {**data, "subs": old})


def test_sub_state_specs_are_checked() -> None:
    with pytest.raises(SubStateError, match="frozen"):
        SubStateSpec("m", Mutable, Mutable())
    with pytest.raises(SubStateError, match="snake"):
        SubStateSpec("Bad Key", Alpha, Alpha())
    with pytest.raises(SubStateError, match="empty value"):
        SubStateSpec("a", Alpha, Beta())
    reg = registry()
    with pytest.raises(SubStateError, match="already"):
        reg.register(SubStateSpec("alpha", Beta, Beta()))
    reg.new_state(META)
    with pytest.raises(SubStateError, match="frozen"):
        reg.register(SubStateSpec("gamma", Mutable, Mutable()))  # frozen before it is checked


def test_an_unregistered_type_is_refused() -> None:
    state: CoreState = registry().new_state(META)
    with pytest.raises(SubStateError, match="not registered"):
        state.with_sub(Mutable())
