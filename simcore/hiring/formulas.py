"""Pure formulas for offers, morale and resignations (TST formulas.md 7, 9, 10; lifted from
PT `ptk/sim/hiring/formulas.py`, unchanged): the offer score has a prestige term and counts
interests the candidate's area favours; morale has pay, interest, hours, prospects and bonus
fairness terms; resignation has the lifer floor, burnout, bonus timing and the market's pull.

No randomness: callers draw from their own stream (TST ADR-0013) and pass the result in. The
balance sections are read through the Protocols below, which a game's own models satisfy.
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction
from typing import Literal, Protocol

from simcore.hiring.models import PayPolicy
from simcore.kernel import dmath
from simcore.kernel.calendar import MONTHS_PER_YEAR
from simcore.kernel.money import BP_DENOMINATOR, Cents, pct_of, round_half_even, times
from simcore.kernel.scale import ATTR_MAX, ATTR_NEUTRAL, clamp_morale

type HintBand = Literal["likely", "uncertain", "unlikely"]


class OfferTerms(Protocol):
    @property
    def w_salary(self) -> float: ...
    @property
    def w_fit(self) -> float: ...
    @property
    def w_risk(self) -> float: ...
    @property
    def k(self) -> float: ...
    @property
    def threshold(self) -> float: ...


class Band(Protocol):
    @property
    def lo(self) -> float: ...
    @property
    def hi(self) -> float: ...


class HiringTerms(Protocol):
    @property
    def lowball_ratio(self) -> float: ...
    @property
    def hint_bands(self) -> Band: ...
    @property
    def pitch_per_recruiting(self) -> float: ...


class MoraleTerms(Protocol):
    @property
    def target_base(self) -> float: ...
    @property
    def rate(self) -> float: ...
    @property
    def noise_scale(self) -> float: ...
    @property
    def pay_slope(self) -> float: ...
    @property
    def pay_min(self) -> float: ...
    @property
    def pay_max(self) -> float: ...
    @property
    def interest_per_match(self) -> float: ...
    @property
    def hours_over_from(self) -> float: ...
    @property
    def hours_over_slope(self) -> float: ...
    @property
    def hours_idle_below(self) -> float: ...
    @property
    def hours_idle(self) -> float: ...
    @property
    def prospects_levels(self) -> Sequence[str]: ...
    @property
    def prospects_no_sponsor(self) -> float: ...
    @property
    def prospects_sponsor(self) -> float: ...
    @property
    def bonus_slope(self) -> float: ...
    @property
    def bonus_min(self) -> float: ...
    @property
    def bonus_max(self) -> float: ...


class ResignTerms(Protocol):
    @property
    def base_bp(self) -> float: ...
    @property
    def morale_floor(self) -> float: ...
    @property
    def morale_divisor(self) -> float: ...
    @property
    def loyalty_divisor(self) -> float: ...
    @property
    def job_hopper_mult(self) -> float: ...
    @property
    def burnout_mult(self) -> float: ...
    @property
    def lifer_loyalty_floor(self) -> float: ...
    @property
    def cap_bp(self) -> float: ...
    @property
    def lateral_market_pull(self) -> float: ...  # PT names it with its own word


# --- Section 7: offers ----------------------------------------------------------------------


def offer_score(
    *,
    ratio: float,
    matching_interests: int,
    risk_appetite: float,
    offer: OfferTerms,
    prestige: float = 0.0,
    pitch: float = 0.0,
) -> float:
    """w_salary (R - 1) + w_fit F + prestige - w_risk (10 - risk_appetite) / 10 + pitch."""
    return (
        offer.w_salary * (ratio - 1)
        + offer.w_fit * matching_interests
        + prestige
        - offer.w_risk * (ATTR_NEUTRAL - risk_appetite) / ATTR_NEUTRAL
        + pitch
    )


def acceptance_probability(score: float, offer: OfferTerms) -> float:
    """p = 1 / (1 + exp(-k (score - threshold)))."""
    return 1 / (1 + dmath.exp(-offer.k * (score - offer.threshold)))


def pitch(recruiting: float, hiring: HiringTerms) -> float:
    """The offer maker's pitch: pitch_per_recruiting x (recruiting - 10) (TST 7, M2)."""
    return hiring.pitch_per_recruiting * (recruiting - ATTR_NEUTRAL)


def is_lowball(ratio: float, hiring: HiringTerms) -> bool:
    """Offers below lowball_ratio of the ask are always declined."""
    return ratio < hiring.lowball_ratio


def hint_band(score: float, hiring: HiringTerms) -> HintBand:
    if score >= hiring.hint_bands.hi:
        return "likely"
    if score < hiring.hint_bands.lo:
        return "unlikely"
    return "uncertain"


# --- Section 8: payroll ---------------------------------------------------------------------


def monthly_salary_cents(annual_salary_cents: Cents) -> Cents:
    """round(salary / 12), half to even, exact integer arithmetic."""
    return round_half_even(annual_salary_cents, MONTHS_PER_YEAR)


def policy_pay_cents(market_cents: Cents, policy: PayPolicy) -> Cents:
    """The market amount times the entity's pay policy (match, lag or lead; PT `pay.py`)."""
    return pct_of(market_cents, policy.pct_bp)


def prorated(amount: Cents, months: int, months_in_year: int) -> Cents:
    """amount x months / months_in_year, rounded half to even (a part-year's bonus; PT
    `pay.py`)."""
    if months >= months_in_year:
        return amount
    return times(amount, Fraction(max(months, 0), months_in_year))  # exact, one rounding


# --- Section 9: morale ----------------------------------------------------------------------


def pay_term(salary_cents: Cents, market_cents: Cents, morale: MoraleTerms) -> float:
    """clamp(60 x (salary / market - 1), -20, +15) by default; the market is the game's (PT:
    the class-year scale or a band). No market (paid from profit): 0."""
    if market_cents <= 0:
        return 0.0
    # money-exact: ratio
    raw = morale.pay_slope * (salary_cents / market_cents - 1)
    return min(max(raw, morale.pay_min), morale.pay_max)


def interest_term(matches: int, morale: MoraleTerms) -> float:
    """Interesting work: points per interest the person's area favours."""
    return morale.interest_per_match * matches


def hours_term(hours_ratio: float | None, morale: MoraleTerms) -> float:
    """W_hours = -10 x max(0, h/target - 1.1), and -5 below 0.6 by default. None (no hours
    recorded for the month): 0."""
    if hours_ratio is None:
        return 0.0
    if hours_ratio < morale.hours_idle_below:
        return morale.hours_idle
    return morale.hours_over_slope * max(0.0, hours_ratio - morale.hours_over_from)


def prospects_term(level: str, has_sponsor: bool, morale: MoraleTerms) -> float:
    """Prospects for the levels listed (PT: years 6-8): a sponsor raises them."""
    if level not in morale.prospects_levels:
        return 0.0
    return morale.prospects_sponsor if has_sponsor else morale.prospects_no_sponsor


def bonus_fairness_shock(bonus_cents: Cents, market_cents: Cents, morale: MoraleTerms) -> float:
    """December: clamp(bonus_slope x (bonus / market bonus - 1), min, max); none without a
    market bonus."""
    if market_cents <= 0:
        return 0.0
    # money-exact: ratio
    raw = morale.bonus_slope * (bonus_cents / market_cents - 1)
    return min(max(raw, morale.bonus_min), morale.bonus_max)


def morale_target(terms: float, morale: MoraleTerms) -> float:
    return morale.target_base + terms


def morale_noise_sd(temperament: float, morale: MoraleTerms) -> float:
    """noise_scale x (21 - temperament) / 20."""
    return morale.noise_scale * (ATTR_MAX + 1 - temperament) / ATTR_MAX


def morale_step(current: float, target: float, noise: float, morale: MoraleTerms) -> float:
    """morale + rate (target - morale) + noise, clamped to [0, 100]."""
    return clamp_morale(current + morale.rate * (target - current) + noise)


# --- Section 10: resignation ----------------------------------------------------------------


def resignation_bp(
    morale: float,
    loyalty: float,
    resign: ResignTerms,
    *,
    job_hopper: bool = False,
    lifer: bool = False,
    burnout: bool = False,
    month_mult: float = 1.0,
    pull: float = 1.0,
) -> float:
    """base x (1 + max(0, floor - morale) / 20) x (21 - loyalty) / 10 x (2 if job hopper)
    x (2 within a burnout's effect) x bonus timing x the lateral market's pull x the
    month's macro pull (`pull`, PT-M7), capped. A lifer's loyalty counts as at least
    lifer_loyalty_floor."""
    if lifer:
        loyalty = max(loyalty, resign.lifer_loyalty_floor)
    chance = (
        resign.base_bp
        * (1 + max(0.0, resign.morale_floor - morale) / resign.morale_divisor)
        * (ATTR_MAX + 1 - loyalty)
        / resign.loyalty_divisor
        * (resign.job_hopper_mult if job_hopper else 1)
        * (resign.burnout_mult if burnout else 1)
        * month_mult
        * resign.lateral_market_pull
        * pull
    )
    return min(chance, resign.cap_bp)


def roll_succeeds(roll: int, chance_bp: float) -> bool:
    """A roll in [0, 10000) succeeds when it is below the chance (formulas.md section 0)."""
    return roll < chance_bp


ROLL_RANGE = BP_DENOMINATOR  # rolls are integers in [0, ROLL_RANGE)
