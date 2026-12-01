"""Event formulas (TST formulas.md 16.1-16.3, 23.2): trigger strengths, candidate weights,
severity, effect and modifier caps.

Lifted from PT `ptk/sim/events/formulas.py` (ported from TST's); changed: which effects are
money, valueless or never negative is the game's catalog (PT: `cash_delta`, its valueless and
non-negative lists); the money base (PT: max(cash, 3 x monthly fees)) takes the game's revenue
figure. Money is clamped exactly and rounded once (SC-0004).
"""

from __future__ import annotations

import math
from fractions import Fraction

from simcore.events.catalog import EventCatalog
from simcore.events.config import CapTerms, TriggerBalance
from simcore.events.models import Severity
from simcore.kernel.money import BP_DENOMINATOR, Cents, exact


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def below_strength(value: float, cfg: TriggerBalance) -> float | None:
    """Strength of a "below" trigger: (below - value) / span, None when it does not hold."""
    if cfg.below is None or cfg.span is None or value >= cfg.below:
        return None
    return clamp01((cfg.below - value) / cfg.span)


def above_strength(value: float, cfg: TriggerBalance) -> float | None:
    """Strength of an "at least" trigger: (value - at_least) / span, None below it."""
    if cfg.at_least is None or value < cfg.at_least:
        return None
    if cfg.span is None:
        return clamp01(float(cfg.strength or 0.0))
    return clamp01((value - cfg.at_least) / cfg.span)


def candidate_weight(
    template_weight: float,
    strength: float,
    *,
    category_used_last_month: bool,
    blocked: bool,
    repeat_factor: float,
) -> float:
    """16.1: template weight x trigger strength x the repeat factor if its category was used
    last month, x 0 if the template or anyone or anything it names is cooling down."""
    if blocked:
        return 0.0
    factor = repeat_factor if category_used_last_month else 1.0
    return template_weight * strength * factor


def severity_for(
    strength: float,
    allowed: tuple[Severity, ...],
    *,
    critical_ok: bool,
    major_from: float,
) -> Severity | None:
    """16.1: minor below major_from, major from it; critical only for a critical template
    whose trigger allows it and with no critical event in the gap. None: the template
    cannot run (it is critical-only and critical is not allowed)."""
    if "critical" in allowed and critical_ok:
        return "critical"
    wanted: Severity = "major" if strength >= major_from else "minor"
    if wanted in allowed:
        return wanted
    usable = [s for s in allowed if s != "critical"]
    return usable[0] if usable else None


def cash_base_cents(cash: Cents, monthly_revenue: Cents, revenue_months: float) -> Cents:
    """16.3: money effects are capped in bp of max(cash, revenue_months x monthly revenue)."""
    return max(cash, round(exact(revenue_months) * monthly_revenue), 0)


def money_cap(
    effect: str, severity: Severity, caps: CapTerms, cash_base: Cents, *, gain: bool
) -> Fraction:
    """A money effect's cap in minor units, exactly: bp of the base, gains at the gain share of
    the cost cap (16.3)."""
    cost_cap = cash_base * exact(caps.cap(effect, severity)) / BP_DENOMINATOR
    return cost_cap * exact(caps.cash_gain_share) if gain else cost_cap


def effect_cap(
    catalog: EventCatalog,
    effect: str,
    severity: Severity,
    caps: CapTerms,
    cash_base: Cents,
    *,
    gain: bool,
) -> float:
    """The largest size of an effect (16.3); money in minor units. For display and prompts
    only: money is clamped with `money_cap`'s exact value."""
    if catalog.is_valueless(effect):
        return 0.0
    if catalog.is_money(effect):
        return float(money_cap(effect, severity, caps, cash_base, gain=gain))
    return caps.cap(effect, severity)


def _clamped_minor(
    effect: str, value: Fraction, severity: Severity, caps: CapTerms, base: Cents
) -> float:
    """Money clamped to its cap and rounded half-to-even once, as whole minor units."""
    cap = money_cap(effect, severity, caps, base, gain=value > 0)
    units = round(max(-cap, min(cap, value)))
    # rounding must not carry a value past its cap (a cap under one unit: PT-M4's fix)
    whole = math.floor(cap)
    return float(max(-whole, min(whole, units)))


def clamp_effect(
    catalog: EventCatalog,
    effect: str,
    value: float,
    severity: Severity,
    caps: CapTerms,
    cash_base: Cents,
) -> float:
    """A value clamped to its cap (16.3); non-negative effects are never negative, and money
    is rounded to whole minor units (exactly)."""
    if catalog.is_valueless(effect):
        return 0.0
    if catalog.is_money(effect):
        return _clamped_minor(effect, exact(value), severity, caps, cash_base)
    cap = effect_cap(catalog, effect, severity, caps, cash_base, gain=value > 0)
    low = 0.0 if catalog.is_non_negative(effect) else -cap
    return max(low, min(cap, value))


def share_value(
    catalog: EventCatalog,
    effect: str,
    share: float,
    severity: Severity,
    caps: CapTerms,
    cash_base: Cents,
) -> float:
    """A template effect's value: its share of the cap (16.4). Money: share x cap exactly,
    rounded once."""
    if catalog.is_money(effect):
        cap = money_cap(effect, severity, caps, cash_base, gain=share > 0)
        return _clamped_minor(effect, exact(share) * cap, severity, caps, cash_base)
    return clamp_effect(
        catalog,
        effect,
        share * effect_cap(catalog, effect, severity, caps, cash_base, gain=share > 0),
        severity,
        caps,
        cash_base,
    )


def clamp_modifier(
    value_pct: float, months: int, severity: Severity, caps: CapTerms, effect: str = "modifier"
) -> tuple[float, int]:
    """A modifier's value and months held to the severity's caps (23.2)."""
    cap = caps.cap(effect, severity)
    return max(-cap, min(cap, value_pct)), max(1, min(caps.max_months(severity), months))
