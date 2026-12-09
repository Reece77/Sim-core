"""Shared YAML schemas for share markets (TST ADR-0008; lifted from TST's
`tst/sim/markets_public/config.py`, the classes the formulas read, unchanged in meaning).

A game's `Balance` types its own keys with these classes, or with subclasses that add its own
fields (Pydantic models are extended by subclassing).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Bounds(_Frozen):
    """[lo, hi], written as a two-item list in YAML."""

    lo: float
    hi: float

    @model_validator(mode="before")
    @classmethod
    def _from_list(cls, value: object) -> object:
        if isinstance(value, list | tuple) and len(value) == 2:  # tunable-exempt: a pair
            return {"lo": value[0], "hi": value[1]}
        return value

    @model_validator(mode="after")
    def _check(self) -> Bounds:
        if self.lo > self.hi:
            raise ValueError("bounds' lo must not exceed hi")
        return self

    def clamp(self, x: float) -> float:
        return max(self.lo, min(self.hi, x))


class MultipleBalance(_Frozen):
    """The run-rate multiple m = clamp(base + growth g + margin m_op - rate (r - pivot), bounds)
    x climate (TST 25.3)."""

    base: float
    growth: float
    margin: float
    rate: float
    rate_pivot: float
    bounds: Bounds


class DemandBalance(_Frozen):
    """Book demand d = clamp(N(mean + climate x (v - 1), sd), bounds) (TST 25.2 step 4)."""

    mean: float = Field(gt=0)
    climate: float = Field(ge=0)
    sd: float = Field(gt=0)
    bounds: Bounds


class FirstDayBalance(_Frozen):
    """r = clamp(demand x (d - 1) - ambition x (a - 1) / step, bounds) (TST 25.2 step 5)."""

    demand: float = Field(ge=0)
    ambition: float = Field(ge=0)
    step: float = Field(gt=0)
    bounds: Bounds


class SentimentBalance(_Frozen):
    """S' = 1 + phi (S - 1) + sd z, clamped (TST 25.3)."""

    phi: float = Field(ge=0, lt=1)
    sd: float = Field(ge=0)
    bounds: Bounds


class AnalystsBalance(_Frozen):
    """Coverage and ratings (TST 25.3)."""

    min: int = Field(ge=1)
    max: int = Field(ge=1)
    base_cap_cents: int = Field(gt=0)  # market cap at which coverage starts adding analysts
    buy_above: float = Field(gt=0)
    sell_below: float = Field(gt=0)


class EarningsBalance(_Frozen):
    """A report's surprise and the price's jump (TST 25.4)."""

    revenue_weight: float = Field(ge=0)
    margin_weight: float = Field(ge=0)
    jump: Bounds
    miss_below: float = Field(le=0)
    beat_from: float


class DealBalance(_Frozen):
    """Prices away from the market (new in 0.7; TST's buyback and secondary terms, and a
    take-private's premium): bp over or under the market price."""

    buyback_premium_bp: int = Field(ge=0)  # a buyback pays this over the price
    placing_discount_bp: int = Field(ge=0)  # a placing of new shares sells this under it
    take_private: Bounds  # a take-private's premium over the price, a share (0.3 is 30%)
