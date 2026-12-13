"""Bounds (TST 59 and 61: "totals are clamped to each kind's step"). The engine clamps every
output when a conversation ends; a game re-checks an outcome with `checked` before it applies
it, so an outcome that did not come from the engine cannot move anything further than the
data allows.
"""

from __future__ import annotations

from typing import Final

from simcore.kernel.errors import InvalidDataError
from simcore.talks.config import MeetingKind, TalkKind
from simcore.talks.models import Outcome

POINT_DIGITS: Final = 4  # tunable-exempt: stored precision of an outcome's values


def clamp(v: float, bound: float) -> float:
    """v within [-bound, bound]."""
    return max(-bound, min(bound, v))


def bounded(v: float, bound: float) -> float:
    """v rounded to the stored precision, then clamped, so the stored value never exceeds its
    bound."""
    return clamp(round(v, POINT_DIGITS), bound)


def limits(kind: TalkKind) -> dict[str, float]:
    """Each output's step."""
    return {name: o.step for name, o in kind.outputs.items()}


def checked(outcome: Outcome, kind: TalkKind) -> Outcome:
    """The outcome, if every value names one of the kind's outputs and lies within its step and
    every used move is in the kind's set; otherwise InvalidDataError."""
    steps = limits(kind)
    for name, v in outcome.values:
        if name not in steps:
            raise InvalidDataError(f"outcome names an unknown output {name!r}")
        if not abs(v) <= steps[name]:
            raise InvalidDataError(f"outcome's {name} {v} is outside +-{steps[name]}")
    for move, n in outcome.used:
        if move not in kind.moves or n < 0:
            raise InvalidDataError(f"outcome uses an unknown move {move!r}")
    return outcome


def checked_deltas(deltas: tuple[tuple[int, float], ...], kind: MeetingKind) -> None:
    """A meeting's per-party changes lie within its step; otherwise InvalidDataError."""
    for party, v in deltas:
        if not abs(v) <= kind.step:
            raise InvalidDataError(f"party {party}'s change {v} is outside +-{kind.step}")
