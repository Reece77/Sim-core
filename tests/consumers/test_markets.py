"""0.7 (SC-0021): `simcore.markets`'s extension point, the `Fundamentals` protocol, exercised
by all three fixture consumers. Each supplies its own results in its own words (TST: recurring
revenue; PT: a year's fees; Plaza: a year's takings), draws the month's step on one of its own
streams, and pays a dividend over its own share register; the step draws once, prices never
fall below one unit and the dividend's parts sum to the pool."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from simcore.kernel.rng import RngFactory
from simcore.markets import register as reg
from simcore.markets.config import Bounds, MultipleBalance, SentimentBalance
from simcore.markets.quote import Fundamentals, Quote, month_step
from tests.consumers import plaza_like, pt_like, tst_like

MB = MultipleBalance(
    base=2, growth=18, margin=5, rate=1.5, rate_pivot=2, bounds=Bounds(lo=1, hi=30)
)
SB = SentimentBalance(phi=0.9, sd=0.06, bounds=Bounds(lo=0.5, hi=1.8))


@dataclass(frozen=True)
class Recurring:  # TST: ARR
    arr_cents: int
    yoy: float
    op_margin: float

    @property
    def run_rate_cents(self) -> int:
        return self.arr_cents

    @property
    def growth(self) -> float:
        return self.yoy

    @property
    def margin(self) -> float:
        return self.op_margin


@dataclass(frozen=True)
class Fees:  # PT: the last twelve months' fees and profit
    fees_12m: int
    fees_prior_12m: int
    profit_12m: int

    @property
    def run_rate_cents(self) -> int:
        return self.fees_12m

    @property
    def growth(self) -> float:
        # money-exact: ratio
        return self.fees_12m / self.fees_prior_12m - 1 if self.fees_prior_12m else 0.0

    @property
    def margin(self) -> float:
        # money-exact: ratio
        return self.profit_12m / self.fees_12m if self.fees_12m else 0.0


@dataclass(frozen=True)
class Takings:  # Plaza: a year's takings, flat
    takings: int

    @property
    def run_rate_cents(self) -> int:
        return self.takings

    @property
    def growth(self) -> float:
        return 0.0

    @property
    def margin(self) -> float:
        return 0.3


GAMES: dict[str, tuple[object, str, Fundamentals, tuple[str, ...]]] = {
    tst_like.GAME: (tst_like, "market", Recurring(50_000_000_00, 0.4, 0.1), ("pool", "person")),
    pt_like.GAME: (
        pt_like,
        "demand",
        Fees(80_000_000_00, 72_000_000_00, 24_000_000_00),
        ("owners", "person", "investor", "public"),
    ),
    plaza_like.GAME: (plaza_like, "plaza_heat", Takings(9_000_000_00), ("org", "member")),
}


@pytest.mark.parametrize("game", sorted(GAMES))
def test_each_game_prices_its_own_fundamentals(game: str) -> None:
    module, stream, fundamentals, ranks = GAMES[game]
    rng = RngFactory(11, module.STREAMS)  # type: ignore[attr-defined]
    q = Quote(
        entity_id=1, listed_turn=0, shares=10_000_000, listing_price_cents=100, price_cents=100
    )
    prices = []
    for turn in range(1, 25):
        q = month_step(q, fundamentals, 3.0, 1.0, rng.stream(turn, stream, 1), MB, SB)
        prices.append(q.price_cents)
    again = Quote(
        entity_id=1, listed_turn=0, shares=10_000_000, listing_price_cents=100, price_cents=100
    )
    for turn in range(1, 25):
        again = month_step(again, fundamentals, 3.0, 1.0, rng.stream(turn, stream, 1), MB, SB)
    assert again == q and min(prices) >= 1 and len(q.history) == 24
    register: reg.Register = ()
    for i, kind in enumerate(ranks):
        register = reg.issue(register, kind, i, 1_000 * (i + 1), ranks)
    pool = q.price_cents * 7
    assert sum(c for _, c in reg.split_by_shares(register, pool)) == pool
