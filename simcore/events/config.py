"""Events balance: shared YAML schemas and the terms the machinery reads (TST ADR-0008).

`TriggerBalance` (one trigger's thresholds) and `ColleaguesBalance` (colleague relationships)
are lifted from PT `ptk/sim/events/data.py` unchanged; a game's balance types its own keys
with them. The director's and the caps' terms are `Protocol`s: a game's events balance model
fits them without inheriting (PT's `EventsBalance` does as it is). Cooldowns on the party and
project slots are the game's choice (`SlotCooldowns`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from pydantic import Field

from simcore.people.config import Span, StrictModel


class TriggerBalance(StrictModel):
    """One trigger's thresholds; unused fields stay None."""

    below: float | None = None
    span: float | None = Field(default=None, gt=0)
    at_most: float | None = None
    at_least: float | None = None
    strength: float | None = None
    top_fraction: float | None = Field(default=None, gt=0, le=1)
    tenure_months: int | None = Field(default=None, ge=0)
    months: int | None = Field(default=None, ge=1)
    chance: float | None = Field(default=None, ge=0, le=1)
    ratio: float | None = Field(default=None, gt=0)
    age: int | None = Field(default=None, ge=0)
    min_cents: int | None = Field(default=None, ge=0)


class ColleaguesBalance(StrictModel):
    """Relationships between colleagues who work together (TST 16.7)."""

    start_base: float
    start_per_temperament: float = Field(ge=0)
    start_clamp: Span
    drift: float = Field(ge=0, le=1)
    tag_push: dict[str, float]
    label_bounds: tuple[float, float, float, float]
    range: Span


class CapTerms(Protocol):
    """Effect caps (TST 16.3, 23.2): each sized effect's cap per severity, how long a modifier
    of a severity may run, and the share of the cost cap a money gain may reach."""

    @property
    def cash_gain_share(self) -> float: ...

    def cap(self, effect: str, severity: str) -> float: ...

    def max_months(self, severity: str) -> int: ...


class DirectorTerms(CapTerms, Protocol):
    """The director's terms (TST 16.1): the chances of 0, 1, 2 ... events a month, the factor
    on a category used last month, template and person cooldowns, the gap between critical
    events, where major starts, the light-tone chance (bp), the storyline limit, and each
    trigger's fixed strength (`fixed`)."""

    @property
    def count_weights(self) -> tuple[float, ...]: ...
    @property
    def category_repeat_factor(self) -> float: ...
    @property
    def template_cooldown_turns(self) -> int: ...
    @property
    def person_cooldown_turns(self) -> int: ...
    @property
    def critical_gap_turns(self) -> int: ...
    @property
    def major_from(self) -> float: ...
    @property
    def light_tone_chance_bp(self) -> int: ...
    @property
    def max_storylines(self) -> int: ...

    def fixed(self, trigger: str) -> float: ...


@dataclass(frozen=True, slots=True)
class SlotCooldowns:
    """Months an event about a party or a project blocks another about the same one (0: no
    cooldown). PT: its own cooldowns on both slots."""

    party: int = 0
    project: int = 0
