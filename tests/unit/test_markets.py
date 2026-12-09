"""0.7 (SC-0021): `simcore.markets`. The lifted formulas give Tech Startup Tycoon's numbers
exactly (pinned from TST `markets_public/formulas.py` at its M13 values), the register keeps
shares and money whole, and the month step and offering draw once from the stream passed in."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pytest

from simcore.kernel.rng import RngFactory, StreamTable
from simcore.markets import formulas as f
from simcore.markets import register as reg
from simcore.markets.config import (
    AnalystsBalance,
    Bounds,
    DemandBalance,
    FirstDayBalance,
    MultipleBalance,
    SentimentBalance,
)
from simcore.markets.offering import Terms, price_offering
from simcore.markets.quote import Quote, jumped, month_step, value_of

MB = MultipleBalance(
    base=2, growth=18, margin=5, rate=1.5, rate_pivot=2, bounds=Bounds(lo=1, hi=30)
)
DB = DemandBalance(mean=1.0, climate=0.6, sd=0.2, bounds=Bounds(lo=0.3, hi=3.0))
FB = FirstDayBalance(demand=0.25, ambition=0.15, step=0.15, bounds=Bounds(lo=-0.3, hi=0.8))
SB = SentimentBalance(phi=0.9, sd=0.06, bounds=Bounds(lo=0.5, hi=1.8))
RANKS = ("owners", "person", "investor", "public")


@pytest.mark.parametrize(
    ("args", "m", "value"),
    [
        ((0.3, 0.2, 3.5, 1.0), 6.149999999999999, 75925925235),
        ((0.05, 0.35, 1.0, 1.2), 7.38, 91111110282),
        ((1.5, -0.1, 6.0, 0.8), 18.0, 222222220200),
        ((0.0, 0.0, 2.0, 1.0), 2.0, 24691357800),
    ],
)
def test_the_multiple_and_value_are_tsts(
    args: tuple[float, float, float, float], m: float, value: int
) -> None:
    assert f.multiple(*args, MB) == m
    assert f.fundamental_value_cents(123_456_789_00, m) == value


@pytest.mark.parametrize(
    ("z", "climate", "demand", "first_day", "sentiment"),
    [
        (-1.3, 0.9, 0.68, -0.15000000000000005, 1.1019999999999999),
        (0.4, 1.1, 1.1400000000000001, -0.03500000000000003, 1.204),
        (2.9, 1.5, 1.88, 0.1499999999999999, 1.3539999999999999),
    ],
)
def test_demand_first_day_and_sentiment_are_tsts(
    z: float, climate: float, demand: float, first_day: float, sentiment: float
) -> None:
    assert f.book_demand(z, climate, DB) == demand
    assert f.first_day_return(demand, 1.07, FB) == first_day
    assert f.sentiment_step(1.2, z, SB) == sentiment


def test_prices_are_tsts() -> None:
    assert f.offer_price_cents(9_876_543_210_00, 12_345_678, 1.05, 1.1, 0.0) == 92_400
    assert f.offer_price_cents(5_000_000_00, 1_000_000, 0.95, 0.9, 0.1) == 385
    assert f.share_price_cents(9_876_543_210_00, 12_345_678, 1.37) == 109_600
    assert f.share_price_cents(1, 3, 0.5) == 1
    assert f.new_shares(1_000_000, 0.15) == 176_471


def test_analysts_ratings_and_deal_prices() -> None:
    ab = AnalystsBalance(
        min=3, max=8, base_cap_cents=100_000_000_00, buy_above=1.15, sell_below=0.9
    )
    assert f.analyst_count(50_000_000_00, ab) == 3
    assert f.analyst_count(400_000_000_00, ab) == 5
    assert f.analyst_count(10**15, ab) == 8
    assert (f.rating(120, 100, ab), f.rating(100, 100, ab), f.rating(80, 100, ab)) == (
        "buy",
        "hold",
        "sell",
    )
    assert f.premium_price_cents(1_000, 3_000) == 1_300
    assert f.discount_price_cents(1_000, 500) == 950
    assert f.discount_price_cents(1, 9_999) == 1
    b = Bounds(lo=0.2, hi=0.5)
    assert f.take_private_premium(0.0, b) == pytest.approx(0.35)
    assert f.take_private_premium(9.0, b) == 0.5
    assert f.earnings_multiple(1_000, 100) == 10.0 and f.earnings_multiple(1_000, -5) == 0.0
    assert f.revenue_multiple(300, 100) == 3.0 and f.revenue_multiple(300, 0) == 0.0


def test_the_register_issues_transfers_cancels_and_splits() -> None:
    r: reg.Register = ()
    r = reg.issue(r, "person", 2, 600, RANKS)
    r = reg.issue(r, "person", 1, 400, RANKS)
    assert [h.holder_id for h in r] == [1, 2] and reg.total(r) == 1_000
    r = reg.transfer(r, ("person", 2), ("investor", 9), 250, RANKS)
    assert reg.held(r, "investor", 9) == 250 and reg.total(r) == 1_000
    assert reg.share_bp(r, "investor") == 2_500
    r = reg.cancel(r, "person", 1, 400, RANKS)
    assert reg.held(r, "person", 1) == 0 and reg.total(r) == 600
    parts = reg.split_by_shares(r, 1_001)
    assert sum(c for _, c in parts) == 1_001
    with pytest.raises(reg.RegisterError):
        reg.transfer(r, ("person", 2), ("public", 0), 10_000, RANKS)
    with pytest.raises(reg.RegisterError):
        reg.issue(r, "alien", 1, 1, RANKS)


@dataclass(frozen=True)
class Results:
    run_rate_cents: int
    growth: float
    margin: float


def _gen(seed: int, turn: int) -> np.random.Generator:
    return RngFactory(seed, StreamTable.build({"listing": 40})).stream(turn, "listing", 1)


def test_the_month_step_is_seeded_and_draws_once() -> None:
    q = Quote(
        entity_id=1, listed_turn=0, shares=1_000_000, listing_price_cents=500, price_cents=500
    )
    fundamentals = Results(200_000_000_00, 0.1, 0.25)
    a = month_step(q, fundamentals, 3.0, 1.0, _gen(7, 1), MB, SB)
    b = month_step(q, fundamentals, 3.0, 1.0, _gen(7, 1), MB, SB)
    assert a == b
    g = _gen(7, 1)
    z = float(g.standard_normal())
    assert a.sentiment == f.sentiment_step(1.0, z, SB)
    assert a.value_cents == value_of(fundamentals, 3.0, 1.0, MB)
    assert a.price_cents == f.share_price_cents(a.value_cents, a.shares, a.sentiment)
    assert a.history == (a.price_cents,)
    up = jumped(a, 0.2, SB)
    assert up.price_cents >= a.price_cents


def test_an_offering_is_priced_from_one_draw() -> None:
    t = Terms(
        value_cents=500_000_000_00,
        shares_before=10_000_000,
        share_sold=0.25,
        quality=1.0,
        ambition=1.0,
        fee=0.06,
    )
    o = price_offering(t, 1.0, _gen(3, 12), DB, FB)
    assert o == price_offering(t, 1.0, _gen(3, 12), DB, FB)
    assert o.new_shares == f.new_shares(10_000_000, 0.25)
    assert o.gross_cents == o.price_cents * o.new_shares
    assert o.net_cents == o.gross_cents - f.fee_cents(o.gross_cents, 0.06)
    assert DB.bounds.lo <= o.demand <= DB.bounds.hi
