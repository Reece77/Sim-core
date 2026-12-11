"""1.0 (SC-0022; docs/tasks/sim-core-1.0.md, S1-S9): the points settled before the freeze.

Each is additive or a typing widening and moves no result; the fixture consumers' golden files
and `tests/determinism/` stay unchanged (their own tests). Plaza's reports: PL-M5a-effects.md and
PL-M7-core-interfaces.md; TST M67r-A decision 21 for S9."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field, fields
from pathlib import Path

import pytest
from mypy import api

from simcore.interfaces import (
    Checked,
    Effect,
    EffectRegistry,
    clamp_param,
    clamped_params,
    require_param,
)
from simcore.kernel.errors import HiddenValueError, InvalidEffectError
from simcore.kernel.hidden import HIDDEN_METADATA, check_public, hidden_names, view
from simcore_testing.money_guard import declared_float_methods, declared_floats, scan

# --- S1: Effect.source ---------------------------------------------------------------------


def test_source_is_last_and_defaults_to_empty() -> None:
    assert [f.name for f in fields(Effect)] == ["type", "target", "params", "source"]
    e = Effect.of("add_heat", 3, points_bp=10)
    assert e.source == ""
    assert e == Effect("add_heat", 3, (("points_bp", 10),))  # positional construction unchanged


def test_a_param_may_still_be_called_source() -> None:
    e = Effect.of("add_heat", 3, source="press", points_bp=10).with_source("raid:7")
    assert e.param("source") == "press"
    assert e.source == "raid:7"
    assert e.param("missing") is None


def test_clamp_param_keeps_the_source() -> None:
    e = Effect.of("shift", 1, delta_bp=900).with_source("war:2")
    out = clamp_param(e, "delta_bp", -500, 500)
    assert out.source == "war:2"
    assert out.param("delta_bp") == 500


# --- S2: require_param -------------------------------------------------------------------


def test_require_param_by_kind() -> None:
    e = Effect.of("x", 1, n=3, f=2.5, s="press", b=True)
    assert require_param(e, "n", int) == 3
    assert require_param(e, "f", float) == 2.5
    assert require_param(e, "n", float) == 3.0
    assert isinstance(require_param(e, "n", float), float)
    assert require_param(e, "s", str) == "press"


@pytest.mark.parametrize(
    ("name", "kind"),
    [("f", int), ("b", int), ("s", int), ("b", float), ("s", float), ("n", str), ("gone", int)],
)
def test_require_param_refuses(name: str, kind: type) -> None:
    e = Effect.of("x", 1, n=3, f=2.5, s="press", b=True)
    with pytest.raises(InvalidEffectError):
        require_param(e, name, kind)


def test_require_param_refuses_an_unknown_kind() -> None:
    with pytest.raises(InvalidEffectError):
        require_param(Effect.of("x", 1, n=3), "n", bytes)  # type: ignore[type-var]


# --- S3: the clamp signal ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Shift:
    """A frozen dataclass effect type (S5: its `name` field satisfies the protocol)."""

    name: str = "shift"
    bound: int = 500

    def validate(self, effect: Effect) -> Effect:
        require_param(effect, "delta_bp", int)
        return clamp_param(effect, "delta_bp", -self.bound, self.bound)

    def apply(self, state: dict[int, int], effect: Effect) -> dict[int, int]:
        out = dict(state)
        out[effect.target] = out.get(effect.target, 0) + require_param(effect, "delta_bp", int)
        return out


def test_check_names_the_clamped_params() -> None:
    reg = EffectRegistry([Shift()])
    inside = reg.check(Effect.of("shift", 1, delta_bp=100))
    assert inside == Checked(Effect.of("shift", 1, delta_bp=100), ())
    assert not inside.was_clamped
    outside = reg.check(Effect.of("shift", 1, delta_bp=-900).with_source("raid"))
    assert outside.clamped == ("delta_bp",)
    assert outside.was_clamped
    assert outside.effect == reg.validate(Effect.of("shift", 1, delta_bp=-900).with_source("raid"))
    assert outside.effect.source == "raid"


def test_clamped_params_sees_kind_and_presence() -> None:
    a = Effect.of("x", 1, v=2, w=1)
    assert clamped_params(a, Effect.of("x", 1, v=2.0, w=1)) == ("v",)  # int became float
    assert clamped_params(a, Effect.of("x", 1, v=2)) == ("w",)  # dropped
    assert clamped_params(a, Effect.of("x", 1, v=2, w=1, z=0)) == ("z",)  # added


def test_apply_is_unchanged_and_takes_any_root() -> None:
    reg = EffectRegistry([Shift()])
    state = reg.apply(
        {1: 0}, [Effect.of("shift", 1, delta_bp=900), Effect.of("shift", 1, delta_bp=-50)]
    )
    assert state == {1: 450}


# --- S5 and S6: protocols under mypy --strict ---------------------------------------------

PROTOCOLS = textwrap.dedent(
    """
    from collections.abc import Iterable, Mapping
    from dataclasses import dataclass
    from typing import Any

    from simcore.interfaces import (
        AreaContext, AreaOutcome, AreaRule, Effect, EffectRegistry, EffectType, KpiProvider,
        KpiValue, LedgerKpiProvider, WorkItem, WorkSource, run_areas, gather_work,
    )
    from simcore.kernel.ledger import LedgerBalances
    from simcore.kernel.rng import RngFactory
    from simcore.state import CoreState


    @dataclass(frozen=True, slots=True)
    class Rule:
        key: str
        def month(self, ctx: AreaContext) -> AreaOutcome:
            return AreaOutcome(ctx.state)


    @dataclass(frozen=True, slots=True)
    class Kpis:
        key: str
        def kpis(self, state: CoreState, entity_id: int) -> Mapping[str, KpiValue]:
            return {}


    @dataclass(frozen=True, slots=True)
    class Cash:
        key: str
        def ledger_kpis(
            self, state: CoreState, entity_id: int, balances: LedgerBalances
        ) -> Mapping[str, KpiValue]:
            return {}


    @dataclass(frozen=True, slots=True)
    class Type:
        name: str
        def validate(self, effect: Effect) -> Effect:
            return effect
        def apply(self, state: CoreState, effect: Effect) -> CoreState:
            return state


    @dataclass(frozen=True, slots=True)
    class Source:
        key: str
        def work(self, state: CoreState, entity_id: int) -> Iterable[WorkItem]:
            return ()


    class PlainRule:  # a plain attribute still satisfies a read-only member
        def __init__(self) -> None:
            self.key = "plain"
        def month(self, ctx: AreaContext) -> AreaOutcome:
            return AreaOutcome(ctx.state)


    a: AreaRule = Rule("r")
    b: AreaRule = PlainRule()
    k: KpiProvider = Kpis("k")
    c: LedgerKpiProvider = Cash("c")
    t: EffectType = Type("t")
    w: WorkSource = Source("w")


    def turn(state: CoreState, rng: RngFactory) -> CoreState:
        after: CoreState = EffectRegistry([t]).apply(state, [])
        out = run_areas(after, [a, b], {}, rng, "misc", spread=0.1)
        gather_work(state, [w], 1)
        kept: CoreState = out.state
        return kept


    def holdings(state: CoreState, rng: RngFactory) -> CoreState:
        # Plaza's rivals_holdings: a function returning the outcome's state, under
        # warn_return_any (the 1.0 candidate that typed it Any failed exactly here).
        return run_areas(state, [a], {}, rng, "misc", spread=0.1).state


    class Reads:
        key = "reads"
        def month(self, ctx: AreaContext) -> AreaOutcome:
            return AreaOutcome(ctx.state.with_turn(ctx.turn))
    """
)


def test_protocols_accept_frozen_dataclasses_under_mypy_strict(tmp_path: Path) -> None:
    module = tmp_path / "protocols_fixture.py"
    module.write_text(PROTOCOLS, encoding="utf-8")
    out, err, status = api.run(["--strict", "--no-incremental", str(module)])
    assert status == 0, out + err


# --- S8: both hidden spellings are one marker ---------------------------------------------


@dataclass(frozen=True, slots=True)
class Spelled:
    a: float = field(metadata=HIDDEN_METADATA)
    b: int = 0


def test_field_with_hidden_metadata_is_hidden() -> None:
    assert hidden_names(Spelled) == frozenset({"a"})
    with pytest.raises(HiddenValueError):
        check_public(Spelled(1.0))
    with pytest.raises(HiddenValueError):

        @view(source=Spelled)
        @dataclass(frozen=True, slots=True)
        class Leaky:
            a: float


# --- S9: the money guard and float methods ------------------------------------------------


def test_a_float_method_named_max_does_not_make_the_builtin_float(tmp_path: Path) -> None:
    pkg = tmp_path / "sim"
    pkg.mkdir()
    (pkg / "terms.py").write_text(
        "from typing import Protocol\n"
        "class Bounds(Protocol):\n"
        "    @property\n"
        "    def max(self) -> float: ...\n"
        "    def base(self) -> float: ...\n"
        "def rate() -> float:\n"
        "    return 0.5\n",
        encoding="utf-8",
    )
    (pkg / "x.py").write_text(
        "def f(price_cents: int, cost_cents: int, terms: object) -> None:\n"
        "    a = price_cents * max(1, cost_cents)\n"
        "    b = price_cents * terms.base()\n"
        "    c = price_cents * rate()\n",
        encoding="utf-8",
    )
    files = sorted(pkg.glob("*.py"))
    assert declared_floats(files)[1] == frozenset({"rate"})
    assert declared_float_methods(files) == frozenset({"max", "base"})
    assert [h.line for h in scan(pkg)] == [3, 4]
