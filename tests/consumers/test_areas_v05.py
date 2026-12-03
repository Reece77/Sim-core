"""0.5: `AreaContext.data` (SC-0019; Plaza's PL-M3a report, note 2), exercised by all three
fixture consumers: a rule reads the game's data from its context instead of closing over it,
the machinery draws exactly as before, and a game that passes no data sees None."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from simcore.interfaces import AreaContext, AreaOutcome, run_areas
from simcore.kernel.money import pct_of
from simcore.state import state_digest
from tests.consumers import harness, plaza_like, pt_like, tst_like

# Each consumer's own data section and its own area stream (tst_like has no automated area of
# its own, so it uses one of its game streams for the fixture's).
GAMES = {
    pt_like.GAME: (pt_like, "auto_quality", pt_like.FIRM),
    tst_like.GAME: (tst_like, "market", tst_like.CO),
    plaza_like.GAME: (plaza_like, "plaza_quality", plaza_like.ORG),
}


@dataclass(frozen=True)
class AreaData:
    """A game's balance section for an area: the share of a base the owner's month earns."""

    base_cents: int
    share_bp_at_full: int


class Earner:
    """A rule written once for every game: it reads its numbers from `ctx.data`."""

    key = "earner"

    def __init__(self) -> None:
        self.seen: list[tuple[int, float, int]] = []

    def month(self, ctx: AreaContext) -> AreaOutcome:
        assert isinstance(ctx.data, AreaData)
        earned = pct_of(ctx.data.base_cents, int(ctx.quality * ctx.data.share_bp_at_full))
        self.seen.append((ctx.entity_id, ctx.quality, earned))
        return AreaOutcome(ctx.state)


class Blind:
    key = "earner"

    def __init__(self) -> None:
        self.seen: list[tuple[int, float, object]] = []

    def month(self, ctx: AreaContext) -> AreaOutcome:
        self.seen.append((ctx.entity_id, ctx.quality, ctx.data))
        return AreaOutcome(ctx.state)


@pytest.mark.parametrize("game", sorted(GAMES))
def test_a_rule_reads_the_games_data_and_draws_as_before(game: str) -> None:
    module, stream, entity = GAMES[game]
    state, _, rng = harness.new_game(module.consumer(), 3)
    data = AreaData(base_cents=1_000_00, share_bp_at_full=5_000)
    owners = {(entity, "earner"): 0.6}
    with_data, without = Earner(), Blind()
    run_areas(state, (with_data,), owners, rng, stream, spread=0.2, data=data)
    run_areas(state, (without,), owners, rng, stream, spread=0.2)
    ((eid, q, earned),) = with_data.seen
    assert (eid, q) == without.seen[0][:2]  # data draws nothing
    assert without.seen[0][2] is None  # no data passed: None
    assert earned == pct_of(data.base_cents, int(q * data.share_bp_at_full))


@pytest.mark.parametrize(
    "module,rule,owner,stream",
    [
        (pt_like, pt_like.BillingArea, (pt_like.FIRM, "billing"), "auto_quality"),
        (plaza_like, plaza_like.Collection, (plaza_like.ORG, "collection"), "plaza_quality"),
    ],
)
def test_an_existing_rule_ignores_data_and_its_month_is_unchanged(
    module: object, rule: type, owner: tuple[int, str], stream: str
) -> None:
    state, _, rng = harness.new_game(module.consumer(), 5)  # type: ignore[attr-defined]
    a = run_areas(state, (rule(),), {owner: 0.7}, rng, stream, spread=0.15)
    b = run_areas(state, (rule(),), {owner: 0.7}, rng, stream, spread=0.15, data=object())
    assert state_digest(a.state) == state_digest(b.state) and a.entries == b.entries
