"""Pricing an offering of new shares (TST formulas.md 25.2 steps 3-5; lifted from TST's
`tst/sim/markets_public/ipo.py` pricing arithmetic): new shares for a share sold, the offer
price from fair value, the lead manager's quality and the issuer's ambition, the book's demand
(one draw from the caller's stream), the first day's return, the gross and the fee.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from simcore.kernel.money import times
from simcore.markets import formulas as f
from simcore.markets.config import DemandBalance, FirstDayBalance


@dataclass(frozen=True, slots=True)
class Terms:
    value_cents: int  # fair value before the offering (V_f)
    shares_before: int
    share_sold: float  # of the enlarged count
    quality: float  # the lead manager's (TST 0.9-1.1)
    ambition: float  # the issuer's (above 1 prices higher)
    fee: float  # the lead manager's fee, a share of the gross
    dual_discount: float = 0.0


@dataclass(frozen=True, slots=True)
class Offering:
    new_shares: int
    price_cents: int
    demand: float  # hidden from the player: shown only in words
    first_day_return: float
    close_cents: int  # the first day's closing price
    gross_cents: int
    fee_cents: int

    @property
    def net_cents(self) -> int:
        return self.gross_cents - self.fee_cents


def price_offering(
    terms: Terms,
    climate: float,
    gen: np.random.Generator,
    db: DemandBalance,
    fb: FirstDayBalance,
) -> Offering:
    new = f.new_shares(terms.shares_before, terms.share_sold)
    after = terms.shares_before + new
    price = f.offer_price_cents(
        terms.value_cents, after, terms.quality, terms.ambition, terms.dual_discount
    )
    demand = f.book_demand(float(gen.standard_normal()), climate, db)
    fair = f.per_share_cents(terms.value_cents, after)
    ambition = price / fair if fair > 0 else 1.0  # money-exact: ratio
    r = f.first_day_return(demand, ambition, fb)
    close = max(1, times(price, 1 + r))
    gross = price * new
    return Offering(new, price, demand, r, close, gross, f.fee_cents(gross, terms.fee))
