"""Strain and burnout for every person (lifted from PT `ptk/sim/people/strain.py`; PT ADR
PT-0006 section 3).

Strain is TST 32.1's founder stress generalised to everyone. A generated person starts with a
strain drawn from the game's stream (PT's `strain`) keyed by person id; founders start at
strain.founder_start.
"""

from __future__ import annotations

from typing import Final

from simcore.kernel.calendar import MONTHS_PER_YEAR
from simcore.kernel.fastcopy import replace
from simcore.kernel.rng import RngFactory
from simcore.people.config import PeopleConfig
from simcore.people.formulas import clamp_strain, strain_delta
from simcore.people.models import Person, WorkMonth

TENTHS_PER_HOUR: Final = 10  # tunable-exempt: hours are integer tenths (PT ADR PT-0005)
REAL_STRAIN_MARGIN: Final = 1.0  # tunable-exempt: a real person's strain stays below burnout


def initial_strain(
    rng: RngFactory, turn: int, person_id: int, balance: PeopleConfig, stream: str
) -> float:
    """Uniform in people.initial_strain (the game's `stream`, key `(person_id,)`)."""
    span = balance.people.initial_strain
    return float(rng.stream(turn, stream, person_id).uniform(span.lo, span.hi))


def monthly_capacity_tenths(person: Person, balance: PeopleConfig) -> float:
    """The level's yearly capacity in tenths, a twelfth a month, times 0.7 in burnout."""
    level = balance.people.levels[person.level]
    capacity = level.capacity_hours * TENTHS_PER_HOUR / MONTHS_PER_YEAR
    return capacity * (balance.strain.burnout_capacity if person.burnt_out else 1.0)


def strain_month(
    person: Person, turn: int, work: WorkMonth, balance: PeopleConfig, gain_factor: float = 1.0
) -> Person:
    """One month of strain and burnout. Burnout starts at strain.burnout_at and lasts until
    strain falls below strain.burnout_exit; a founder is no different. `gain_factor`: event
    modifiers on how fast strain builds scale a month's gain."""
    cfg = balance.strain
    delta = strain_delta(
        hours_tenths=work.total_tenths,
        capacity_tenths=monthly_capacity_tenths(person, balance),
        stamina=person.skills["stamina"],
        burnout_risk=person.hidden["burnout_risk"],
        grinder="grinder" in person.tags,
        rest=work.rest,
        strain=cfg,
    )
    if delta > 0:
        delta *= gain_factor
    value = clamp_strain(person.strain + delta)
    if person.real:  # PT ADR PT-0013: no burnout collapse for a real person
        value = min(value, cfg.burnout_at - REAL_STRAIN_MARGIN)
    since, last = person.burnout_since, person.last_burnout_turn
    if since is None and value >= cfg.burnout_at:
        since = last = turn
    elif since is not None and value < cfg.burnout_exit:
        since = None
    return replace(person, strain=value, burnout_since=since, last_burnout_turn=last)


def burnout_effects_active(person: Person, turn: int, balance: PeopleConfig) -> bool:
    """Whether the latest burnout's effects (PT: doubled error and resignation chances) still
    hold: for burnout_effect_months from its start."""
    last = person.last_burnout_turn
    return last is not None and turn - last < balance.strain.burnout_effect_months
