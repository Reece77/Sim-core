"""Governing bodies (plan 2.4 item 4; SC-0007). Seeds: PT's governance package (votes with
seeded noise per member, thresholds in basis points, the MP's election and removal) and
TST `tst/sim/finance/board.py` (a board's confidence in the CEO and its removal).

A `Body` has members with exact weights (integers or, from 0.2, `Fraction`s: points, shares,
seats; PT's lockstep points step by 2.5 and a promise may add any amount) and each member's
confidence in the leader (0..100). A `Motion` passes when the yes weight reaches its
threshold of the votes cast. Each member's ballot is their utility plus noise; the noise is
drawn per (motion, member) from a stream the game passes in, so a tally does not depend on
member order. Removing the leader starts a succession that always yields a leader or a
defined vacancy. Compensation, capital and tribute rules stay each game's.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Final, Literal

from simcore.kernel.errors import InvalidMotionError
from simcore.kernel.money import BP_DENOMINATOR
from simcore.kernel.rng import RngFactory

CONFIDENCE_MIN: Final = 0.0
CONFIDENCE_MAX: Final = 100.0
CONFIDENCE_NEUTRAL: Final = 50.0

type MotionStatus = Literal["open", "passed", "failed"]
type Weight = int | Fraction  # exact: a float's points become `Fraction(points)` exactly


@dataclass(frozen=True, slots=True)
class Member:
    person_id: int
    weight: Weight  # votes it carries: 1 each, points, shares
    confidence: float = CONFIDENCE_NEUTRAL  # in the leader, 0..100


@dataclass(frozen=True, slots=True)
class Body:
    id: int
    key: str  # the game's kind of body (a board, a council, ...)
    members: tuple[Member, ...]  # sorted by person id
    leader_id: int | None = None
    vacant_since: int | None = None  # the turn the leader's seat fell vacant

    def __post_init__(self) -> None:
        ids = [m.person_id for m in self.members]
        if ids != sorted(set(ids)):
            raise InvalidMotionError(f"body {self.id}: members must be unique, sorted by id")
        for m in self.members:
            exact = isinstance(m.weight, int | Fraction) and not isinstance(m.weight, bool)
            if not exact or m.weight < 0:
                raise InvalidMotionError(f"body {self.id}: weights must be non-negative and exact")

    def member(self, person_id: int) -> Member:
        for m in self.members:
            if m.person_id == person_id:
                return m
        raise InvalidMotionError(f"{person_id} is not a member of body {self.id}")

    @property
    def total_weight(self) -> Weight:
        return sum(m.weight for m in self.members)

    def mean_confidence(self) -> float:
        """Weight-averaged confidence in the leader (neutral for an empty body)."""
        total = self.total_weight
        if total == 0:
            return CONFIDENCE_NEUTRAL
        return float(sum(m.confidence * float(m.weight) for m in self.members) / total)


@dataclass(frozen=True, slots=True)
class Motion:
    id: int
    body_id: int
    kind: str  # "remove_leader", "elect", or a game's own kind
    subject_id: int | None
    threshold_bp: int  # yes weight needed, of the weight cast
    opened_turn: int
    status: MotionStatus = "open"
    yes_weight: Weight = 0
    no_weight: Weight = 0
    ballots: tuple[tuple[int, bool], ...] = ()  # (person id, yes), sorted by person id

    def __post_init__(self) -> None:
        if not 0 < self.threshold_bp <= BP_DENOMINATOR:
            raise InvalidMotionError(f"motion {self.id}: threshold must be 1..10000 bp")


def with_confidence(body: Body, person_id: int, delta: float) -> Body:
    """A member's confidence moved by `delta`, clamped to 0..100."""
    body.member(person_id)
    members = tuple(
        replace(m, confidence=min(max(m.confidence + delta, CONFIDENCE_MIN), CONFIDENCE_MAX))
        if m.person_id == person_id
        else m
        for m in body.members
    )
    return replace(body, members=members)


def ballot_noise(
    rng: RngFactory, turn: int, stream: str, motion_id: int, person_id: int, sd: float
) -> float:
    """One member's vote noise on one motion: normal(0, sd) from the game's stream, keyed
    (motion id, person id) as PT's `vote` stream is.

    Motion ids are the game's (SC-0022): two bodies drawing on one stream keep their motions in
    separate id ranges, so one body's votes never move another's draws (PL-M7 sub-task 5)."""
    return float(rng.stream(turn, stream, motion_id, person_id).normal(0.0, sd))


def tally(
    body: Body,
    motion: Motion,
    utility: Callable[[Member], float],
    noise: Callable[[int], float],
    *,
    fixed: Mapping[int, bool] | None = None,
) -> Motion:
    """Resolve a motion. Each member votes yes when utility + noise > 0, unless `fixed`
    gives their vote (a proposer, a subject). Weights are exact, so the result is exact:
    passed when yes * 10000 >= threshold * (yes + no), and failed when nobody voted."""
    if motion.status != "open":
        raise InvalidMotionError(f"motion {motion.id} is already {motion.status}")
    if motion.body_id != body.id:
        raise InvalidMotionError(f"motion {motion.id} is not before body {body.id}")
    yes: Weight = 0
    no: Weight = 0
    ballots: list[tuple[int, bool]] = []
    for m in body.members:  # sorted by id; each draw is keyed by the member, not the order
        if fixed is not None and m.person_id in fixed:
            ok = fixed[m.person_id]
        else:
            ok = utility(m) + noise(m.person_id) > 0
        ballots.append((m.person_id, ok))
        if ok:
            yes += m.weight
        else:
            no += m.weight
    cast = yes + no
    passed = cast > 0 and yes * BP_DENOMINATOR >= motion.threshold_bp * cast
    return replace(
        motion,
        status="passed" if passed else "failed",
        yes_weight=yes,
        no_weight=no,
        ballots=tuple(ballots),
    )


def confidence_utility(weight: float) -> Callable[[Member], float]:
    """The utility of keeping the leader: weight x (confidence - 50) / 50 (PT's election)."""

    def utility(m: Member) -> float:
        return weight * (m.confidence - CONFIDENCE_NEUTRAL) / CONFIDENCE_NEUTRAL

    return utility


def remove_leader(body: Body, motion: Motion, turn: int) -> Body:
    """Apply a passed removal motion: the seat falls vacant."""
    if motion.kind != "remove_leader" or motion.status != "passed":
        raise InvalidMotionError(f"motion {motion.id} is not a passed removal")
    return replace(body, leader_id=None, vacant_since=turn)


def succeed(
    body: Body,
    turn: int,
    rating: Callable[[int], float],
    *,
    eligible: Iterable[int] | None = None,
) -> Body:
    """Fill a vacant seat with the best-rated eligible member (ties to the lower person id).
    With nobody eligible the seat stays a defined vacancy (`leader_id` None, `vacant_since`
    set): a body never ends a succession in an undefined state."""
    if body.leader_id is not None:
        return body
    pool = sorted(
        set(eligible) & {m.person_id for m in body.members}
        if eligible is not None
        else {m.person_id for m in body.members}
    )
    if not pool:
        return replace(body, vacant_since=turn if body.vacant_since is None else body.vacant_since)
    best = min(pool, key=lambda pid: (-rating(pid), pid))
    members = tuple(replace(m, confidence=CONFIDENCE_NEUTRAL) for m in body.members)
    return replace(body, leader_id=best, vacant_since=None, members=members)
