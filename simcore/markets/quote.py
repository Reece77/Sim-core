"""A listed entity's share price (TST formulas.md 25.3; lifted from TST's
`tst/sim/markets_public/public.py` month step and `models.py`'s `PublicCompany`, reduced to
what any game's listing needs): the price follows the fundamental value per share times a
hidden sentiment that moves as an AR(1).

The game supplies the fundamentals (`Fundamentals`), the base rate and the climate, and passes
the stream the step draws from: one standard normal a month.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol

import numpy as np

from simcore.kernel.hidden import hidden_field
from simcore.markets import formulas as f
from simcore.markets.config import MultipleBalance, SentimentBalance

HISTORY_MONTHS = 120  # tunable-exempt: month-end prices kept (ten years)


class Fundamentals(Protocol):
    """What the market reads of a listed entity's results each month."""

    @property
    def run_rate_cents(self) -> int:
        """Revenue a year at the current rate (TST: ARR; a services business: the last twelve
        months' fees)."""
        ...

    @property
    def growth(self) -> float:
        """Year-on-year growth of the run rate, a share (0.1 is 10%)."""
        ...

    @property
    def margin(self) -> float:
        """Operating margin, a share."""
        ...


@dataclass(frozen=True, slots=True)
class Quote:
    entity_id: int
    listed_turn: int
    shares: int  # in issue
    listing_price_cents: int
    price_cents: int  # at the last month end
    sentiment: float = hidden_field(default=1.0)  # hidden (TST 25.8)
    value_cents: int = hidden_field(default=0)  # hidden: V_f at the last month end
    history: tuple[int, ...] = ()  # month-end prices, oldest first, the last HISTORY_MONTHS

    @property
    def market_cap_cents(self) -> int:
        return self.price_cents * self.shares


def value_of(
    fundamentals: Fundamentals, base_rate_pct: float, climate: float, mb: MultipleBalance
) -> int:
    m = f.multiple(fundamentals.growth, fundamentals.margin, base_rate_pct, climate, mb)
    return f.fundamental_value_cents(fundamentals.run_rate_cents, m)


def month_step(
    quote: Quote,
    fundamentals: Fundamentals,
    base_rate_pct: float,
    climate: float,
    gen: np.random.Generator,
    mb: MultipleBalance,
    sb: SentimentBalance,
) -> Quote:
    """One month: sentiment moves (one draw from `gen`), value is re-read, the price is
    V_f / shares x S."""
    sentiment = f.sentiment_step(quote.sentiment, float(gen.standard_normal()), sb)
    value = value_of(fundamentals, base_rate_pct, climate, mb)
    price = f.share_price_cents(value, quote.shares, sentiment)
    return replace(
        quote,
        sentiment=sentiment,
        value_cents=value,
        price_cents=price,
        history=(*quote.history, price)[-HISTORY_MONTHS:],
    )


def jumped(quote: Quote, jump: float, sb: SentimentBalance) -> Quote:
    """An earnings jump: sentiment x (1 + jump), clamped, and the price with it (25.4)."""
    sentiment = sb.bounds.clamp(quote.sentiment * (1 + jump))
    price = f.share_price_cents(quote.value_cents, quote.shares, sentiment)
    return replace(quote, sentiment=sentiment, price_cents=price)


def with_shares(quote: Quote, shares: int) -> Quote:
    """New shares in issue (a placing, a buyback): the price per share follows the value."""
    price = f.share_price_cents(quote.value_cents, shares, quote.sentiment)
    return replace(
        quote, shares=shares, price_cents=price if quote.value_cents else quote.price_cents
    )
