"""Frozen people models (TST ADR-0002, ADR-0007). Return new objects; never mutate.

Lifted from PT `ptk/sim/people/models.py` (itself ported from TST's), with the game's nouns
made general: a person's familiarity is per area (the game names its areas), employment is
with an entity, an observer is an entity, and the fields PT added keep their places and
values under general names (`tier`, `admissions`, `founding_member`). Field order is part of
every consumer's state digest, so it never changes.

True values live here and are used by the sim. What an observer knows is a separate
`RevealState` per (observer, person); a game's API only ever sees ranges built from it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Final, Literal, Self

from simcore.kernel.calendar import age_at
from simcore.kernel.hidden import HIDDEN_KEY, hidden_field
from simcore.kernel.scale import ATTR_MAX, ATTR_MIN
from simcore.people.config import PeopleData, RoleLike
from simcore.people.formulas import current_ability as _ca

PA_KEY: Final = "potential_ability"  # reveal record key for potential ability
FAM_PREFIX: Final = "fam:"  # reveal record keys for familiarity: "fam:<area>"

type EmploymentStatus = Literal["active", "notice", "ended"]
type Rest = Literal["none", "holiday", "sabbatical"]
type EndReason = str  # the game's reasons ("resigned", "retired", ...)


def fam_key(area: str) -> str:
    return f"{FAM_PREFIX}{area}"


@dataclass(frozen=True, slots=True)
class AttrSet:
    """An ordered, immutable set of named 1-20 attributes.

    Order follows the data file (skills, personality, areas), which fixes
    the order of random draws (ADR-0013). Every value is clamped on construction.
    """

    items: tuple[tuple[str, float], ...]

    def __post_init__(self) -> None:
        lo, hi = ATTR_MIN, ATTR_MAX
        object.__setattr__(
            self,
            "items",
            tuple((k, hi if v > hi else lo if v < lo else v) for k, v in self.items),
        )

    @classmethod
    def build(cls, keys: Iterable[str], values: Mapping[str, float]) -> Self:
        return cls(tuple((k, values[k]) for k in keys))

    def __getitem__(self, key: str) -> float:
        for k, v in self.items:
            if k == key:
                return v
        raise KeyError(key)

    def __contains__(self, key: object) -> bool:
        return any(k == key for k, _ in self.items)

    def keys(self) -> tuple[str, ...]:
        return tuple(k for k, _ in self.items)

    def as_dict(self) -> dict[str, float]:
        return dict(self.items)

    def updated(self, changes: Mapping[str, float]) -> Self:
        """A copy with some values replaced (clamped). PT-M18 (T12): only the changed values
        are clamped (the others already were, on construction); same values as before."""
        lo, hi = ATTR_MIN, ATTR_MAX
        items = []
        for k, v in self.items:
            if k in changes:
                v = changes[k]
                v = hi if v > hi else lo if v < lo else v
            items.append((k, v))
        out = object.__new__(type(self))
        object.__setattr__(out, "items", tuple(items))
        return out


@dataclass(frozen=True, slots=True)
class Skills(AttrSet):
    pass


@dataclass(frozen=True, slots=True)
class Personality(AttrSet):
    pass


@dataclass(frozen=True, slots=True)
class HiddenTraits(AttrSet):
    pass


@dataclass(frozen=True, slots=True)
class Familiarity(AttrSet):
    """Familiarity 1-20 per area (PT ADR PT-0006 section 2)."""


@dataclass(frozen=True, slots=True)
class Person:
    id: int
    first_name: str
    last_name: str
    birth_turn: int
    role: str  # the game's roles key
    level: str  # the game's levels key
    skills: Skills
    personality: Personality
    # SC-0008: hidden true values are marked for views and prompt facts:
    # `hidden_field(default=...)`, or `field(metadata={HIDDEN_KEY: True})` for a field with no
    # default (mypy reads only `field()` as leaving a field without one).
    hidden: HiddenTraits = field(metadata={HIDDEN_KEY: True})
    potential_ability: float = field(metadata={HIDDEN_KEY: True})  # hidden, 10-200, never changes
    familiarity: Familiarity
    familiarity_peak: Familiarity  # highest reached: decay stops below it
    interests: tuple[str, ...]
    work_style: str
    # true behavior tags (hidden until revealed per observer)
    tags: tuple[str, ...] = field(metadata={HIDDEN_KEY: True})
    tier: str | None  # a drawn background tier, for roles that draw one
    admissions: tuple[str, ...]  # the game's admission keys, sorted
    city: str
    strain: float = 0.0  # 0-100
    burnout_since: int | None = None  # turn the current burnout began; None = not burnt out
    last_burnout_turn: int | None = None  # start of the latest burnout (its 6-month effects)
    book_cents: int = 0  # business the person brings a year (the game's money)
    portability_bp: int | None = hidden_field(
        default=None
    )  # hidden: share of the book that follows them
    is_founder: bool = False  # the player's own founder
    founding_member: bool = False  # anyone who founded the player's entity
    background: str | None = None  # the game's backgrounds key, founders only
    real: bool = False  # a real person: no negative tags or events

    def age(self, turn: int) -> int:
        return age_at(turn, self.birth_turn)

    @property
    def burnt_out(self) -> bool:
        return self.burnout_since is not None


@dataclass(frozen=True, slots=True)
class RevealRecord:
    """What one observer knows about one attribute: half-width and centre offset."""

    hw: float
    offset: float
    last_updated_turn: int


@dataclass(frozen=True, slots=True)
class RevealState:
    """Everything one observer knows about one person (TST ADR-0007)."""

    observer_id: int
    person_id: int
    # skills, personality, PA_KEY, then familiarity ("fam:<area>")
    attributes: tuple[tuple[str, RevealRecord], ...]
    profile_revealed_turn: int | None  # interests and work style shown from this turn
    revealed_tags: tuple[tuple[str, int], ...]  # (tag, revealed_turn)

    def record(self, attribute: str) -> RevealRecord:
        for key, rec in self.attributes:
            if key == attribute:
                return rec
        raise KeyError(attribute)


@dataclass(frozen=True, slots=True)
class Employment:
    id: int
    person_id: int
    entity_id: int
    start_turn: int
    end_turn: int | None = None
    status: EmploymentStatus = "active"
    end_reason: EndReason | None = None
    salary_cents: int = 0  # a year; 0 for anyone paid from profit

    @property
    def counts_as_staff(self) -> bool:
        """Active and notice employments are on the books (headcount, growth)."""
        return self.status != "ended"


@dataclass(frozen=True, slots=True)
class WorkMonth:
    """One person's month of work (hours in integer tenths, PT ADR PT-0005): hours worked in
    each area, how many of all hours were substantive work at or slightly above the person's
    level (learn(h), PT ADR PT-0006 section 4), hours outside any area and whether the month
    was a holiday or a sabbatical; of the area hours, unpaid ones and those credited to a
    target (PT's pro bono)."""

    person_id: int
    area_tenths: tuple[tuple[str, int], ...] = ()  # (area, tenths), in areas order
    substantive_tenths: int = 0
    other_tenths: int = 0
    rest: Rest = "none"
    pro_bono_tenths: int = 0  # of area_tenths, unpaid
    credited_tenths: int = 0  # of pro_bono_tenths, credited toward the hours target

    @property
    def total_tenths(self) -> int:
        return sum(t for _, t in self.area_tenths) + self.other_tenths

    def tenths_in(self, area: str) -> int:
        return sum(t for p, t in self.area_tenths if p == area)


# --- Current ability ------------------------------------------------------------------------


def role_ability(skills: Skills, role: RoleLike) -> float:
    return _ca(skills.as_dict(), role.primary, role.secondary)


def current_ability(person: Person, data: PeopleData) -> float:
    """CA for a person against their role (TST formulas.md 1)."""
    return role_ability(person.skills, data.role(person.role))
