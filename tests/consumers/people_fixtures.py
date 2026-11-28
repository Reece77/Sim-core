"""The people modules' data for the three fixture consumers (0.2): each game's roles, levels
and areas, in the shapes `simcore.people.config` declares (Protocols), built from plain
dataclasses here, as a game's own Pydantic models would be.

- `pt_like`: lawyers with practices as areas, class-year levels that step up in September,
  a law school tier and partners' portability (PT's balance numbers);
- `tst_like`: one engineering role, no areas (familiarity is empty), no tier;
- `plaza_like`: crews with territories as areas and a portable boss level.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from simcore.people.config import (
    AgeBand,
    FamiliarityBalance,
    GrowthBalance,
    LevelCA,
    NamePool,
    RevealBalance,
    SkillNoise,
    Span,
    StrainBalance,
    Tag,
)

SKILLS = ("craft", "judgment_of_talent", "stamina", "negotiation", "leadership", "technology")
PERSONALITY = ("professionalism", "ambition", "loyalty", "temperament")
HIDDEN = ("burnout_risk", "integrity")
INTERESTS = ("golf", "music", "running", "travel")
WORK_STYLES = ("steady", "intense")


@dataclass(frozen=True)
class Role:
    key: str
    kind: str
    primary: tuple[str, ...]
    secondary: tuple[str, ...]
    work_style_weights: Mapping[str, float] = field(
        default_factory=lambda: {"steady": 1.0, "intense": 1.0}
    )
    interest_weights: Mapping[str, float] = field(default_factory=dict)

    @property
    def skills(self) -> tuple[str, ...]:
        return self.primary + self.secondary


@dataclass(frozen=True)
class Level:
    kind: str
    ca: LevelCA
    age: Span
    capacity_hours: int
    home_familiarity: Span | None = None
    next_level: str | None = None


def _span(lo: float, hi: float) -> Span:
    return Span(lo=lo, hi=hi)


def _bands(*pairs: tuple[int, float]) -> tuple[AgeBand, ...]:
    return tuple(AgeBand(from_age=a, value=v) for a, v in pairs)


@dataclass(frozen=True)
class PeopleSection:
    levels: Mapping[str, Level]
    ca_clip: Span = field(default_factory=lambda: _span(30, 190))
    skill_noise_sd: SkillNoise = field(
        default_factory=lambda: SkillNoise(primary=1.5, secondary=2.0)
    )
    secondary_offset: float = 3.0
    other_skill_range: Span = field(default_factory=lambda: _span(1, 8))
    ca_tolerance: float = 2.0
    pa_gap_mean: tuple[AgeBand, ...] = _bands((0, 45), (25, 30), (30, 18), (35, 8), (45, 2))
    pa_gap_sd: float = 15.0
    personality_mean: float = 10.5
    personality_sd: float = 3.5
    interest_count: Span = field(default_factory=lambda: _span(2, 3))
    max_tags: int = 2
    other_familiarity: Span = field(default_factory=lambda: _span(1, 6))
    portability_bp: Span = field(default_factory=lambda: _span(2000, 8000))
    class_year_month: int = 9
    initial_strain: Span = field(default_factory=lambda: _span(10, 30))


GROWTH = GrowthBalance.model_validate(
    {
        "rate": 0.12,
        "age_factor": [{"from_age": 0, "value": 1.3}, {"from_age": 30, "value": 0.7}],
        "decline": [{"from_age": 0, "value": 0.0}, {"from_age": 50, "value": 0.005}],
        "noise_rel_sd": 0.25,
        "learn": {"reference_share": 0.6, "clamp": [0.5, 1.4]},
    }
)
FAMILIARITY = FamiliarityBalance(
    per_100h=0.4, taper_from=15, decay_per_month=0.05, floor_below_peak=3, factor_at_one=0.7,
    full_at=15,
)  # fmt: skip
REVEAL = RevealBalance.model_validate(
    {
        "initial_hw": {"skill": 5.0, "personality": 7.0, "pa": 66.0, "familiarity": 1.5},
        "strength": {
            "job_post_screen": 0.2, "network_intro": 0.3, "interview": 0.35,
            "reference_check": 0.3, "scouting_month": 0.25, "employed_month": 0.08,
        },
        "pa_strength": {
            "job_post_screen": 0.05, "network_intro": 0.3, "interview": 0.2,
            "reference_check": 0.3, "scouting_month": 0.6, "employed_month": 0.08,
        },
        "scout_base": 0.5, "scout_divisor": 40, "pa_scout_divisor": 16,
        "pa_scout_clamp": [0.1, 1.0], "founder_pa_hw": 40, "pa_phrase_bounds": [70, 100, 130, 160],
    }
)  # fmt: skip
STRAIN = StrainBalance(
    load=60, comfort_base=1.0, comfort_per_stamina=0.01, stamina_neutral=10, risk_base=0.5,
    risk_divisor=20, grinder_load=0.7, recover=8, holiday=25, sabbatical=40, burnout_at=80,
    burnout_exit=40, burnout_capacity=0.7, burnout_effect_months=6, founder_start=20,
)  # fmt: skip
TAGS = (
    Tag.model_validate(
        {
            "key": "grinder", "label": "Grinder", "base_bp": 1500, "excludes": [],
            "boost": {"multiplier": 2, "when": [{"attr": "ambition", "op": ">=", "value": 14}]},
            "reveal_text": "works long hours", "effect_note": "strain builds slower",
        }
    ),
    Tag.model_validate(
        {
            "key": "leaker", "label": "Leaker", "base_bp": 800, "excludes": [], "negative": True,
            "boost": {"multiplier": 2, "when": [{"attr": "loyalty", "op": "<=", "value": 6}]},
            "reveal_text": "talks too much", "effect_note": "",
        }
    ),
)  # fmt: skip


@dataclass(frozen=True)
class Config:
    people: PeopleSection
    growth: GrowthBalance = GROWTH
    familiarity: FamiliarityBalance = FAMILIARITY
    reveal: RevealBalance = REVEAL
    strain: StrainBalance = STRAIN


@dataclass(frozen=True)
class Data:
    roles: Sequence[Role]
    area_keys: tuple[str, ...]
    familiarity_main_draws: int = 99
    skill_keys: tuple[str, ...] = SKILLS
    personality_keys: tuple[str, ...] = PERSONALITY
    hidden_keys: tuple[str, ...] = HIDDEN
    interest_keys: tuple[str, ...] = INTERESTS
    work_style_keys: tuple[str, ...] = WORK_STYLES
    tags: tuple[Tag, ...] = TAGS
    names: Mapping[str, NamePool] = field(
        default_factory=lambda: {
            "pool": NamePool(first=("Ada", "Ben", "Cy", "Di"), last=("Ng", "Ortiz", "Park"))
        }
    )

    def role(self, key: str) -> Role:
        return next(r for r in self.roles if r.key == key)


@dataclass(frozen=True)
class Shape:
    """A consumer's people: data, config, which role and level to generate, its areas and
    whether the role draws a tier and the level a portability."""

    game: str
    data: Data
    config: Config
    role: str
    levels: tuple[str, ...]
    tiered: bool
    portable_levels: frozenset[str]
    extra: dict[str, Any] = field(default_factory=dict)


def _lvl(kind: str, mean: float, ages: tuple[int, int], home: tuple[float, float] | None,
         nxt: str | None = None) -> Level:  # fmt: skip
    return Level(
        kind=kind,
        ca=LevelCA(mean=mean, sd=12),
        age=_span(*ages),
        capacity_hours=2200,
        home_familiarity=None if home is None else _span(*home),
        next_level=nxt,
    )


PT_LIKE = Shape(
    game="pt_like",
    data=Data(
        roles=(Role("corporate", "lawyer", ("craft", "negotiation"), ("leadership",)),),
        area_keys=("corporate", "litigation", "tax"),
        familiarity_main_draws=2,  # the third practice was "appended": a jumped sub-stream
    ),
    config=Config(
        people=PeopleSection(
            levels={
                "associate_1": _lvl("lawyer", 80, (24, 29), (10, 11), "associate_2"),
                "associate_2": _lvl("lawyer", 90, (25, 30), (11, 12)),
                "partner": _lvl("lawyer", 150, (36, 64), (14, 16)),
            }
        )
    ),
    role="corporate",
    levels=("associate_1", "partner"),
    tiered=True,
    portable_levels=frozenset({"partner"}),
)
TST_LIKE = Shape(
    game="tst_like",
    data=Data(
        roles=(Role("engineer", "staff", ("craft", "technology"), ("stamina",)),), area_keys=()
    ),
    config=Config(people=PeopleSection(levels={"ic": _lvl("staff", 90, (22, 45), None)})),
    role="engineer",
    levels=("ic",),
    tiered=False,
    portable_levels=frozenset(),
)
PLAZA_LIKE = Shape(
    game="plaza_like",
    data=Data(
        roles=(Role("crew", "member", ("craft", "negotiation"), ("stamina", "leadership")),),
        area_keys=("north", "harbour", "market"),
    ),
    config=Config(
        people=PeopleSection(
            levels={
                "runner": _lvl("member", 60, (17, 25), (8, 12), "lieutenant"),
                "lieutenant": _lvl("member", 110, (24, 40), (12, 15)),
            }
        )
    ),
    role="crew",
    levels=("runner", "lieutenant"),
    tiered=False,
    portable_levels=frozenset({"lieutenant"}),
)
SHAPES = (PT_LIKE, TST_LIKE, PLAZA_LIKE)
