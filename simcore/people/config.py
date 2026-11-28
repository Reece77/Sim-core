"""Data schemas and the shapes of the game data the people modules read (TST ADR-0008).

The Pydantic sections here are shared YAML schemas: a game's balance file holds them under its
own keys and the game's `Balance` model types those keys with these classes (lifted from PT's
`ptk/sim/data_models.py`, unchanged). What the people modules read of a game's own data (its
roles, levels and keys) is declared as `Protocol`s, so any game's models fit without
inheriting from sim-core's.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

KEY_PATTERN: Final = r"^[a-z][a-z0-9_]*$"

# Knowledge actions that narrow revealed ranges (TST formulas.md 4; the first six).
REVEAL_ACTIONS: Final = (
    "job_post_screen",
    "network_intro",
    "interview",
    "reference_check",
    "scouting_month",
    "employed_month",
)


class StrictModel(BaseModel):
    """Frozen, and unknown keys are an error (TST ADR-0008)."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Span(StrictModel):
    """An inclusive [min, max] pair, written in YAML as a two-item list."""

    lo: float
    hi: float

    @model_validator(mode="before")
    @classmethod
    def _from_list(cls, value: object) -> object:
        if isinstance(value, list | tuple):
            if len(value) != 2:  # tunable-exempt: a pair
                raise ValueError("expected [min, max]")
            return {"lo": value[0], "hi": value[-1]}
        return value

    @model_validator(mode="after")
    def _ordered(self) -> Span:
        if self.lo > self.hi:
            raise ValueError(f"min {self.lo} is greater than max {self.hi}")
        return self


class AgeBand(StrictModel):
    from_age: int = Field(ge=0)
    value: float


def check_bands(bands: tuple[AgeBand, ...], name: str) -> None:
    if not bands or bands[0].from_age != 0:
        raise ValueError(f"{name}: the first band must start at from_age 0")
    ages = [b.from_age for b in bands]
    if ages != sorted(set(ages)):
        raise ValueError(f"{name}: from_age values must be strictly increasing")


def band_value(bands: tuple[AgeBand, ...], age: int) -> float:
    """Value of the last band whose from_age <= age."""
    value = bands[0].value
    for band in bands:
        if age >= band.from_age:
            value = band.value
    return value


class LevelCA(StrictModel):
    mean: float
    sd: float = Field(ge=0)


class SkillNoise(StrictModel):
    primary: float = Field(ge=0)
    secondary: float = Field(ge=0)


class LearnBalance(StrictModel):
    reference_share: float = Field(gt=0, le=1)
    clamp: Span


class GrowthBalance(StrictModel):
    rate: float = Field(ge=0)
    age_factor: tuple[AgeBand, ...]
    decline: tuple[AgeBand, ...]
    noise_rel_sd: float = Field(ge=0)
    learn: LearnBalance

    @model_validator(mode="after")
    def _check(self) -> GrowthBalance:
        check_bands(self.age_factor, "age_factor")
        check_bands(self.decline, "decline")
        return self


class FamiliarityBalance(StrictModel):
    per_100h: float = Field(ge=0)
    taper_from: float = Field(ge=1, lt=20)
    decay_per_month: float = Field(ge=0)
    floor_below_peak: float = Field(ge=0)
    factor_at_one: float = Field(gt=0, le=1)
    full_at: float = Field(gt=1, le=20)


class StrainBalance(StrictModel):
    load: float = Field(ge=0)
    comfort_base: float = Field(gt=0)
    comfort_per_stamina: float = Field(ge=0)
    stamina_neutral: float
    risk_base: float = Field(ge=0)
    risk_divisor: float = Field(gt=0)
    grinder_load: float = Field(ge=0)
    recover: float = Field(ge=0)
    holiday: float = Field(ge=0)
    sabbatical: float = Field(ge=0)
    burnout_at: float = Field(gt=0, le=100)
    burnout_exit: float = Field(ge=0)
    burnout_capacity: float = Field(gt=0, le=1)
    burnout_effect_months: int = Field(ge=0)
    founder_start: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _check(self) -> StrainBalance:
        if self.burnout_exit >= self.burnout_at:
            raise ValueError("strain.burnout_exit must be below burnout_at")
        return self


class InitialHalfWidth(StrictModel):
    skill: float = Field(ge=0)
    personality: float = Field(ge=0)
    pa: float = Field(ge=0)
    familiarity: float = Field(ge=0)


class RevealBalance(StrictModel):
    initial_hw: InitialHalfWidth
    strength: dict[str, float]
    pa_strength: dict[str, float]
    scout_base: float
    scout_divisor: float = Field(gt=0)
    pa_scout_divisor: float = Field(gt=0)
    pa_scout_clamp: Span
    founder_pa_hw: float = Field(ge=0)
    pa_phrase_bounds: tuple[float, ...]

    @model_validator(mode="after")
    def _check(self) -> RevealBalance:
        for name, table in (("strength", self.strength), ("pa_strength", self.pa_strength)):
            if sorted(table) != sorted(REVEAL_ACTIONS):
                raise ValueError(f"{name} must define exactly {list(REVEAL_ACTIONS)}")
            if any(not 0 <= s <= 1 for s in table.values()):
                raise ValueError(f"{name} values must be fractions in [0, 1]")
        if list(self.pa_phrase_bounds) != sorted(self.pa_phrase_bounds):
            raise ValueError("pa_phrase_bounds must be increasing")
        return self


class TagCondition(StrictModel):
    attr: str
    op: Literal[">=", "<="]
    value: float

    def holds(self, value: float) -> bool:
        return value >= self.value if self.op == ">=" else value <= self.value


class TagBoost(StrictModel):
    multiplier: float = Field(ge=0)
    when: tuple[TagCondition, ...] = Field(min_length=1)


class Tag(StrictModel):
    key: str = Field(pattern=KEY_PATTERN)
    label: str = Field(min_length=1)
    base_bp: int = Field(ge=0)
    boost: TagBoost
    excludes: tuple[str, ...]
    reveal_text: str = Field(min_length=1)
    effect_note: str
    negative: bool = False  # never attached to a person flagged real


class NamePool(StrictModel):
    first: tuple[str, ...] = Field(min_length=1)
    last: tuple[str, ...] = Field(min_length=1)


# --- The shapes the people modules read from a game's own models -------------------------


class RoleLike(Protocol):
    """A role (a game's roles file): its skills and its draw weights."""

    @property
    def key(self) -> str: ...
    @property
    def kind(self) -> str: ...
    @property
    def primary(self) -> tuple[str, ...]: ...
    @property
    def secondary(self) -> tuple[str, ...]: ...
    @property
    def skills(self) -> tuple[str, ...]: ...
    @property
    def work_style_weights(self) -> Mapping[str, float]: ...
    @property
    def interest_weights(self) -> Mapping[str, float]: ...


class LevelLike(Protocol):
    """A level of a game's career ladder."""

    @property
    def kind(self) -> str: ...
    @property
    def ca(self) -> LevelCA: ...
    @property
    def age(self) -> Span: ...
    @property
    def capacity_hours(self) -> int: ...  # hours a year
    @property
    def home_familiarity(self) -> Span | None: ...  # None: flat familiarity, no draws
    @property
    def next_level(self) -> str | None: ...  # reached each year in the step month


class PeopleSection(Protocol):
    """The game's people balance section, as far as generation, strain and steps read it."""

    @property
    def levels(self) -> Mapping[str, LevelLike]: ...
    @property
    def ca_clip(self) -> Span: ...
    @property
    def skill_noise_sd(self) -> SkillNoise: ...
    @property
    def secondary_offset(self) -> float: ...
    @property
    def other_skill_range(self) -> Span: ...
    @property
    def ca_tolerance(self) -> float: ...
    @property
    def pa_gap_mean(self) -> tuple[AgeBand, ...]: ...
    @property
    def pa_gap_sd(self) -> float: ...
    @property
    def personality_mean(self) -> float: ...
    @property
    def personality_sd(self) -> float: ...
    @property
    def interest_count(self) -> Span: ...
    @property
    def max_tags(self) -> int: ...
    @property
    def other_familiarity(self) -> Span: ...
    @property
    def portability_bp(self) -> Span: ...
    @property
    def class_year_month(self) -> int: ...  # the month (1-12) each level steps up
    @property
    def initial_strain(self) -> Span: ...


class PeopleConfig(Protocol):
    """The balance sections the people modules read."""

    @property
    def people(self) -> PeopleSection: ...
    @property
    def growth(self) -> GrowthBalance: ...
    @property
    def familiarity(self) -> FamiliarityBalance: ...
    @property
    def reveal(self) -> RevealBalance: ...
    @property
    def strain(self) -> StrainBalance: ...


class PeopleData(Protocol):
    """The seed data the people modules read: keys in file order (the order of draws)."""

    @property
    def skill_keys(self) -> Sequence[str]: ...
    @property
    def personality_keys(self) -> Sequence[str]: ...
    @property
    def hidden_keys(self) -> Sequence[str]: ...
    @property
    def area_keys(self) -> Sequence[str]: ...  # familiarity is kept per area
    @property
    def interest_keys(self) -> Sequence[str]: ...
    @property
    def work_style_keys(self) -> Sequence[str]: ...
    @property
    def tags(self) -> Sequence[Tag]: ...
    @property
    def names(self) -> Mapping[str, NamePool]: ...
    @property
    def familiarity_main_draws(self) -> int: ...  # areas drawn from the main generator

    def role(self, key: str) -> RoleLike: ...
