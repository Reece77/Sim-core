"""Seats as game data, and the seat score and effect (TST formulas.md 18.3, 18.8, 24; 0.4).

Lifted from PT `ptk/sim/firmorg/seat_data.py` and `seats.py` (ported from TST's executives):
the seat schema is general (a key, labels, the stage it opens at, who may sit and how many
slots it has, in the game's words; the skill weights of its score; its authority's
guardrails; the pitch kinds its holder may make). Which seats exist, who may sit, how slots
are counted and what an effect does are each game's data and rules: a game subclasses
`SeatDef` to narrow `who`, `slots` and `pitches` to its own literals or to add fields.

The seat score `s` = sum of weight x the holder's TRUE attribute (a skill, else a personality
trait), and `e = clamp((s - mid) / span, lo, hi)`; a vacant seat's `e` is the game's
`vacant_effect`. Only the engine reads `s` and `e`: a view shows a fit band from the
DISPLAYED score (the revealed midpoints), never `s` (TST 18.8, 24.4).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Final, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

from simcore.kernel.errors import InvalidActionError, UnknownSeatError
from simcore.kernel.scale import ATTR_NEUTRAL
from simcore.people.models import Person, RevealState
from simcore.people.reveal import revealed_range

KEY_PATTERN: Final = r"^[a-z][a-z0-9_]*$"
WEIGHT_TOLERANCE: Final = 1e-6  # tunable-exempt: float sum check
type FitBand = Literal["weak", "fair", "good", "strong", "unknown"]
FIT_BANDS: Final[tuple[FitBand, ...]] = ("weak", "fair", "good", "strong")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Guardrail(_Strict):
    """A limit the player sets on a seat's authority: an integer in [min, max]."""

    key: str = Field(pattern=KEY_PATTERN)
    label: str = Field(min_length=1)
    default: int
    min: int
    max: int

    @model_validator(mode="after")
    def _range(self) -> Guardrail:
        if not self.min <= self.default <= self.max:
            raise ValueError(f"guardrail {self.key}: default outside [min, max]")
        return self


class AuthorityDef(_Strict):
    does: str  # what the holder does under authority; "" = the seat has none to give
    guardrails: tuple[Guardrail, ...] = ()


class SeatSchema(_Strict):
    key: str = Field(pattern=KEY_PATTERN)
    label: str = Field(min_length=1)
    short: str = Field(min_length=1)
    stage: int = Field(ge=0)  # the entity stage the seat opens at
    who: str  # the game's eligibility class
    slots: str  # the game's slot rule (one, per unit, committee ...)
    weights: dict[str, float]  # attribute key -> weight; positive, adding up to 1
    effect: str
    authority: AuthorityDef
    pitches: tuple[str, ...] = ()  # the game's pitch kinds this seat's holder may make

    @model_validator(mode="after")
    def _weights(self) -> SeatSchema:
        if abs(sum(self.weights.values()) - 1.0) > WEIGHT_TOLERANCE:
            raise ValueError(f"seat {self.key}: weights must add up to 1")
        if any(w <= 0 for w in self.weights.values()):
            raise ValueError(f"seat {self.key}: weights must be positive")
        return self

    @property
    def has_authority(self) -> bool:
        return bool(self.authority.does)

    def guardrail(self, key: str) -> Guardrail:
        for g in self.authority.guardrails:
            if g.key == key:
                return g
        raise KeyError(f"seat {self.key} has no guardrail {key!r}")


class SeatsSchema(_Strict):
    """A game's seats, in its order (which is each seat's index: its streams' key)."""

    seats: tuple[SeatSchema, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> SeatsSchema:
        keys = [s.key for s in self.seats]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate seat keys")
        return self


def seat_position(seats: Iterable[SeatSchema], key: str) -> int:
    """The seat's position in the game's seat data (a stream key)."""
    for i, s in enumerate(seats):
        if s.key == key:
            return i
    raise UnknownSeatError(f"no seat {key!r}")


def find_seat[D: SeatSchema](seats: Iterable[D], key: str) -> D:
    for s in seats:
        if s.key == key:
            return s
    raise UnknownSeatError(f"no seat {key!r}")


# --- Scores and effects -----------------------------------------------------------------------


class SeatScoreTerms(Protocol):
    """The seats' balance section, as far as the score and effect read it."""

    @property
    def vacant_effect(self) -> float: ...
    @property
    def score_mid(self) -> float: ...
    @property
    def score_span(self) -> float: ...
    @property
    def effect_range(self) -> tuple[float, float]: ...
    @property
    def fit_bands(self) -> tuple[float, ...]: ...


def attribute(person: Person, key: str) -> float:
    """A skill, else a personality trait (TRUE values)."""
    return person.skills[key] if key in person.skills else person.personality[key]


def weighted_score(person: Person, weights: Mapping[str, float]) -> float:
    """s from TRUE attributes: engine-only, never shown (TST 18.8)."""
    return sum(w * attribute(person, k) for k, w in weights.items())


def shown_score(
    person: Person, reveal: RevealState | None, weights: Mapping[str, float], unknown: float
) -> float:
    """s from an observer's displayed ranges' midpoints (`unknown` when it knows nothing)."""
    if reveal is None:
        return unknown
    total = 0.0
    for key, w in weights.items():
        lo, hi = revealed_range(person, reveal, key)
        total += w * (lo + hi) / 2
    return total


def shown_midpoint(person: Person, reveal: RevealState | None, key: str) -> float:
    """The midpoint of an observer's displayed range for one attribute (the scale's neutral
    point when it knows nothing)."""
    if reveal is None:
        return float(ATTR_NEUTRAL)
    lo, hi = revealed_range(person, reveal, key)
    return (lo + hi) / 2


def fit_band_of(score: float, bands: tuple[float, ...]) -> FitBand:
    """weak, then fair, good and strong from each of the three edges up."""
    band: FitBand = "weak"
    for edge, name in zip(bands, FIT_BANDS[1:], strict=True):
        if score >= edge:
            band = name
    return band


def score_effect(score: float, terms: SeatScoreTerms) -> float:
    """e = clamp((s - mid) / span, lo, hi) (TST 18.3: (s - 10) / 8 within [-0.5, 1])."""
    lo, hi = terms.effect_range
    return min(hi, max(lo, (score - terms.score_mid) / terms.score_span))


def committee_effect(values: list[float], min_members: int, vacant: float) -> float:
    """A committee's e: its members' mean, each member missing up to `min_members` counted
    vacant; 0 for a committee with no members and no minimum."""
    missing = max(0, min_members - len(values))
    values = [*values, *([vacant] * missing)]
    return sum(values) / len(values) if values else 0.0


# --- The player's grant ----------------------------------------------------------------------


def merged_guardrails(
    seat: SeatSchema,
    current: tuple[tuple[str, int], ...] | None,
    requested: Iterable[tuple[str, int]],
) -> tuple[tuple[str, int], ...]:
    """The guardrails after a change: each requested key must be the seat's and within its
    range (else `InvalidActionError`, nothing changes); keys not requested keep `current`."""
    rails: dict[str, int] = {}
    for key, value in requested:
        try:
            g = seat.guardrail(key)
        except KeyError as exc:
            raise InvalidActionError(str(exc)) from exc
        if not g.min <= value <= g.max:
            raise InvalidActionError(f"{g.label} must be {g.min} to {g.max}")
        rails[key] = value
    if current is not None:
        rails = {**dict(current), **rails}
    return tuple(sorted(rails.items()))
