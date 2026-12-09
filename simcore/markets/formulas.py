"""Pure share-market formulas (TST formulas.md 25; lifted from TST's
`tst/sim/markets_public/formulas.py`, each formula's arithmetic unchanged). No state, no RNG:
draws come in as numbers. New in 0.7: the deal prices at the end (`DealBalance`).
"""

from __future__ import annotations

from fractions import Fraction
from typing import Literal

from simcore.kernel import dmath
from simcore.kernel.money import exact, times
from simcore.markets.config import (
    AnalystsBalance,
    Bounds,
    DemandBalance,
    EarningsBalance,
    FirstDayBalance,
    MultipleBalance,
    SentimentBalance,
)

type Rating = Literal["buy", "hold", "sell"]
type Result = Literal["miss", "inline", "beat"]

PCT = 100  # tunable-exempt: percent in one
BP = 10_000  # tunable-exempt: basis points in one


def multiple(
    growth: float, margin: float, base_rate_pct: float, climate: float, mb: MultipleBalance
) -> float:
    """m = clamp(base + growth g + margin x m_op - rate (r_base - pivot), bounds) x v (25.3)."""
    raw = (
        mb.base
        + mb.growth * growth
        + mb.margin * margin
        - mb.rate * (base_rate_pct - mb.rate_pivot)
    )
    return mb.bounds.clamp(raw) * climate


def fundamental_value_cents(run_rate_cents: int, m: float) -> int:
    """V_f = run-rate revenue x m (25.3)."""
    return times(run_rate_cents, m)


def per_share_cents(value_cents: int, shares: int) -> int:
    return round(Fraction(value_cents, shares)) if shares > 0 else 0


def new_shares(shares_before: int, share_sold: float) -> int:
    """New shares that make `share_sold` of the enlarged count (25.2 step 3)."""
    return round(shares_before * share_sold / (1 - share_sold))


def offer_price_cents(
    value_cents: int, shares_after: int, quality: float, ambition: float, dual_discount: float
) -> int:
    """V_f x the lead manager's quality x ambition, per enlarged share; dual-class prices lower
    (25.2)."""
    per_share = Fraction(value_cents, shares_after)
    return round(per_share * exact(quality) * exact(ambition) * (1 - exact(dual_discount)))


def book_demand(z: float, climate: float, db: DemandBalance) -> float:
    """d = clamp(N(mean + climate x (v - 1), sd), bounds), with z a standard normal (25.2)."""
    return db.bounds.clamp(db.mean + db.climate * (climate - 1) + db.sd * z)


def first_day_return(d: float, ambition: float, fb: FirstDayBalance) -> float:
    """r = clamp(demand (d - 1) - ambition (a - 1) / step, bounds) (25.2 step 5), with `a` the
    final price over the fair price."""
    return fb.bounds.clamp(fb.demand * (d - 1) - fb.ambition * (ambition - 1) / fb.step)


def fee_cents(gross_cents: int, fee: float) -> int:
    return times(gross_cents, fee)


def sentiment_step(sentiment: float, z: float, sb: SentimentBalance) -> float:
    """S' = 1 + phi (S - 1) + sd z, clamped (25.3)."""
    return sb.bounds.clamp(1 + sb.phi * (sentiment - 1) + sb.sd * z)


def share_price_cents(value_cents: int, shares: int, sentiment: float) -> int:
    """P = V_f / shares x S (25.3)."""
    return max(1, round(Fraction(value_cents, shares) * exact(sentiment))) if shares > 0 else 0


def analyst_count(cap_cents: int, ab: AnalystsBalance) -> int:
    """`min` analysts, one more per doubling of market cap above base_cap, at most `max`."""
    if cap_cents <= ab.base_cap_cents:
        return ab.min
    # money-exact: ratio
    return min(ab.max, ab.min + int(dmath.log2(cap_cents / ab.base_cap_cents)))


def rating(target_cents: int, price_cents: int, ab: AnalystsBalance) -> Rating:
    """Buy above buy_above x the price, sell below sell_below, otherwise hold (25.3)."""
    # money-exact: ratio
    ratio = target_cents / price_cents if price_cents > 0 else 1.0
    if ratio > ab.buy_above:
        return "buy"
    if ratio < ab.sell_below:
        return "sell"
    return "hold"


def surprise(actual_cents: int, guided_cents: int) -> float:
    """s = actual / guided - 1 (25.4)."""
    # money-exact: ratio
    return actual_cents / guided_cents - 1 if guided_cents > 0 else 0.0


def margin_surprise_points(actual_bp: int, guided_bp: int) -> float:
    """sm = actual margin - guided margin, in percentage points (25.4)."""
    return (actual_bp - guided_bp) / PCT


def earnings_jump(s: float, sm: float, eb: EarningsBalance) -> float:
    """clamp(revenue_weight s + margin_weight sm, jump): sentiment x (1 + this) (25.4)."""
    # money-exact: ratio: weighted surprises, a share-price jump
    return eb.jump.clamp(eb.revenue_weight * s + eb.margin_weight * sm)


def result_of(s: float, eb: EarningsBalance) -> Result:
    if s < eb.miss_below:
        return "miss"
    if s >= eb.beat_from:
        return "beat"
    return "inline"


def margin_bp(op_cents: int, revenue_cents: int) -> int:
    return round(Fraction(op_cents * BP, revenue_cents)) if revenue_cents > 0 else 0


# --- new in 0.7: prices away from the market ----------------------------------------------


def premium_price_cents(price_cents: int, premium_bp: int) -> int:
    """The price plus a premium in bp (a buyback, a take-private's offer)."""
    return round(Fraction(price_cents * (BP + premium_bp), BP))


def discount_price_cents(price_cents: int, discount_bp: int) -> int:
    """The price less a discount in bp (a placing of new shares), never below one."""
    return max(1, round(Fraction(price_cents * (BP - discount_bp), BP)))


def take_private_premium(z: float, bounds: Bounds) -> float:
    """A take-private's premium over the price, a share: the bounds' midpoint plus z quarter
    spans, clamped (z a standard normal the caller draws)."""
    mid = (bounds.lo + bounds.hi) / 2
    return bounds.clamp(mid + z * (bounds.hi - bounds.lo) / 4)


def earnings_multiple(value_cents: int, earnings_cents: int) -> float:
    """Value over a year's earnings (a P/E), 0 when earnings are not positive."""
    # money-exact: ratio
    return value_cents / earnings_cents if earnings_cents > 0 else 0.0


def revenue_multiple(value_cents: int, revenue_cents: int) -> float:
    """Value over a year's revenue (a P/S), 0 without revenue."""
    # money-exact: ratio
    return value_cents / revenue_cents if revenue_cents > 0 else 0.0
