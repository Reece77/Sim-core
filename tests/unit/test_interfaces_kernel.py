"""The interfaces (SC-0006) and the small kernel modules (calendar, scale, log, money guard)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import BaseModel

from simcore.data import DataRegistry
from simcore.interfaces import (
    AreaContext,
    AreaOutcome,
    Effect,
    EffectRegistry,
    Hooks,
    WorkItem,
    build_snapshot,
    clamp_param,
    gather_work,
    run_areas,
)
from simcore.kernel import calendar
from simcore.kernel.errors import (
    InvalidDataError,
    InvalidDateError,
    InvalidEffectError,
    RegistryError,
)
from simcore.kernel.log import inbox_item
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.kernel.scale import clamp_attr
from simcore.state import CoreState, SaveMeta, SubStateRegistry, SubStateSpec
from simcore_testing.money_guard import scan

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True, slots=True)
class Score:
    value: int = 0


STATE: CoreState = SubStateRegistry([SubStateSpec("score", Score, Score())]).new_state(
    SaveMeta("s", 1, "t", (2010, 1))
)


class A:
    key = "a"

    def kpis(self, state: CoreState, entity_id: int) -> dict[str, int | float | None]:
        return {"x": entity_id, "y": None}


class B:
    key = "b"

    def kpis(self, state: CoreState, entity_id: int) -> dict[str, int | float | None]:
        return {"x": 1}


def test_snapshots_merge_providers_and_refuse_duplicates() -> None:
    snap = build_snapshot(STATE, [A()], [2, 1, 2])
    assert [e.entity_id for e in snap.entities] == [1, 2]
    assert snap.entities[1].kpis == (("x", 2), ("y", None))
    with pytest.raises(RegistryError, match="provided twice"):
        build_snapshot(STATE, [A(), B()], [1])


class Bump:
    name = "bump"

    def validate(self, effect: Effect) -> Effect:
        return clamp_param(effect, "by", -5, 5)

    def apply(self, state: CoreState, effect: Effect) -> CoreState:
        return state.with_sub(Score(state.sub(Score).value + int(dict(effect.params)["by"])))


def test_effects_are_validated_and_clamped_before_they_apply() -> None:
    reg = EffectRegistry([Bump()])
    out = reg.apply(STATE, [Effect.of("bump", 1, by=100), Effect.of("bump", 1, by=-2)])
    assert out.sub(Score).value == 3
    with pytest.raises(InvalidEffectError, match="unknown"):
        reg.apply(STATE, [Effect.of("nope", 1)])
    with pytest.raises(InvalidEffectError, match="number"):
        reg.apply(STATE, [Effect.of("bump", 1, by="lots")])
    with pytest.raises(RegistryError):
        reg.register(Bump())


class Area:
    def __init__(self, key: str) -> None:
        self.key = key
        self.seen: list[tuple[int, float]] = []

    def month(self, ctx: AreaContext) -> AreaOutcome:
        self.seen.append((ctx.entity_id, ctx.quality))
        return AreaOutcome(ctx.state)


def test_area_draws_do_not_depend_on_order() -> None:
    rng = RngFactory(4, StreamTable.build({"area_q": 30}))
    owners = {(1, "x"): 0.5, (2, "x"): 0.9, (1, "y"): 0.2}
    a1, a2 = Area("x"), Area("y")
    run_areas(STATE, [a2, a1], owners, rng, "area_q", spread=0.3)
    b1, b2 = Area("x"), Area("y")
    run_areas(STATE, [b1, b2], dict(reversed(list(owners.items()))), rng, "area_q", spread=0.3)
    assert a1.seen == b1.seen and a2.seen == b2.seen
    assert all(0.0 <= q <= 1.0 for _, q in a1.seen + a2.seen)


class Source:
    key = "s"

    def work(self, state: CoreState, entity_id: int) -> list[WorkItem]:
        return [WorkItem("s", 2, 10, 500), WorkItem("s", 1, 5, 250)]


def test_work_is_sorted_and_integer() -> None:
    assert [i.key for i in gather_work(STATE, [Source()], 1)] == [1, 2]

    class Bad:
        key = "b"

        def work(self, state: CoreState, entity_id: int) -> list[WorkItem]:
            return [WorkItem("b", 1, 1, 2.5)]  # type: ignore[arg-type]

    with pytest.raises(RegistryError, match="ints"):
        gather_work(STATE, [Bad()], 1)


def test_hooks_have_one_provider() -> None:
    hooks = Hooks()
    hooks.provide("h", lambda: 1)
    assert hooks.get("h")() == 1
    with pytest.raises(RegistryError):
        hooks.provide("h", lambda: 2)
    with pytest.raises(RegistryError):
        hooks.get("missing")


class Section(BaseModel):
    n: int


def test_data_registry_validates_at_start_up() -> None:
    reg = DataRegistry()
    reg.register("s", Section)
    assert reg.load({"s": {"n": 3}}).section("s", Section).n == 3
    with pytest.raises(InvalidDataError, match="missing"):
        reg.load({})
    with pytest.raises(InvalidDataError, match="data section"):
        reg.load({"s": {"n": "x"}})


def test_calendar_start_is_a_value_and_turns_may_be_negative() -> None:
    assert calendar.turn_to_ym(0) == (2010, 1)
    assert calendar.turn_to_ym(-24) == (2008, 1)
    assert calendar.turn_to_ym(13, (2005, 1)) == (2006, 2)
    assert calendar.ym_to_turn(2008, 1) == -24
    assert calendar.format_turn(-1) == "Dec 2009"
    assert calendar.start_turn_of(2008) == -24
    assert calendar.age_at(-24, -24 - 12 * 30 - 5) == 30
    with pytest.raises(InvalidDateError):
        calendar.ym_to_turn(2010, 13)


def test_clamp_and_inbox_items() -> None:
    assert clamp_attr(25.0) == 20.0 and clamp_attr(-3.0) == 1.0
    item = inbox_item(3, 1, "hello", b=2, a="x")
    assert item.params == (("a", "x"), ("b", 2)) and item.message == "a=x, b=2"


def test_no_float_money_arithmetic_in_the_core() -> None:
    """TST's money guard (M36r), run over simcore/."""
    assert [str(h) for h in scan(ROOT / "simcore")] == []


def test_the_money_scan_catches_floats(tmp_path: Path) -> None:
    pkg = tmp_path / "sim"
    pkg.mkdir()
    (pkg / "x.py").write_text(
        "def f(price_cents: int, rate: float) -> None:\n"
        "    a = round(price_cents * 0.15)\n"
        "    b = price_cents / 12\n"
        "    c = times(price_cents, rate)\n",
        encoding="utf-8",
    )
    assert [h.line for h in scan(pkg)] == [2, 3]
