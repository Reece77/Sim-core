"""1.0 (SC-0022; S1-S3): `Effect.source`, `require_param` and `EffectRegistry.check`, exercised
by all three fixture consumers' own effect types, unchanged: a source survives validation, a
clamp is reported by name, and applying the checked effect gives the same state as `apply`."""

from __future__ import annotations

import pytest

from simcore.interfaces import Effect, EffectRegistry, require_param
from simcore.state import state_digest
from tests.consumers import harness, plaza_like, pt_like, tst_like

# Each consumer's registry, an effect inside its bounds and one outside them.
CASES = {
    pt_like.GAME: (
        pt_like,
        Effect.of("reputation", pt_like.FIRM, points=4.0),
        Effect.of("reputation", pt_like.FIRM, points=40.0),
    ),
    tst_like.GAME: (
        tst_like,
        Effect.of("brand", tst_like.CO, points=-5.0),
        Effect.of("brand", tst_like.CO, points=-90.0),
    ),
    plaza_like.GAME: (
        plaza_like,
        Effect.of("add_heat", 1, scope="person", points=300),
        Effect.of("add_heat", 1, scope="person", points=9_000),
    ),
}


@pytest.mark.parametrize("game", sorted(CASES))
def test_check_reports_the_clamp_and_keeps_the_source(game: str) -> None:
    module, inside, outside = CASES[game]
    registry = module.consumer().effects
    assert isinstance(registry, EffectRegistry)
    ok = registry.check(inside.with_source("event:12"))
    assert ok.clamped == () and ok.effect.source == "event:12"
    hit = registry.check(outside.with_source("war:3"))
    assert hit.clamped == ("points",) and hit.effect.source == "war:3"
    assert hit.effect == registry.validate(outside.with_source("war:3"))
    kind = type(dict(outside.params)["points"])
    assert abs(require_param(hit.effect, "points", kind)) < abs(
        require_param(outside, "points", kind)
    )


@pytest.mark.parametrize("game", sorted(CASES))
def test_a_sourced_effect_applies_exactly_as_an_unsourced_one(game: str) -> None:
    module, inside, outside = CASES[game]
    registry = module.consumer().effects
    state, _, _ = harness.new_game(module.consumer(), 7)
    if game == plaza_like.GAME:
        state = state.with_sub(state.sub(plaza_like.HeatState).add("person", 1, 0))
    plain = registry.apply(state, [inside, outside])
    sourced = registry.apply(state, [inside.with_source("a"), outside.with_source("b")])
    assert state_digest(plain) == state_digest(sourced)
