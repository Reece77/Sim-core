"""Quarterly reports' requests, the quarterly meeting's mood and the committee's term vote and
election (TST formulas.md 24.3, 27.2, 14.6; 0.4).

Lifted from PT `ptk/sim/firmorg/reports.py` (ported from TST's reports and voices): the general
parts. A report's voice comes from the holder's DISPLAYED personality midpoints only (never
true values: TST ADR-0005); which seats report, a report's facts and its text request are the
game's. The meeting's mood reads the committee's mean confidence (the game's measure); the
term vote passes at the game's threshold of its voters' mean confidence; an elected
committee's members are the game's ranking, seated slot by slot.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Final, Literal

from simcore.org.seat_models import EntityLeadership, LeadershipState, put_holder

QUARTER: Final = 3  # tunable-exempt: calendar
VOICE_HIGH: Final = 13.0  # tunable-exempt: a displayed trait this high colours the voice
VOICE_LOW: Final = 8.0  # tunable-exempt: and this low
EMPTY_VOTE: Final = 100.0  # tunable-exempt: a vote with no voters passes

type Voice = Literal["blunt", "driven", "cautious", "warm", "measured"]
type Mood = Literal["missing", "behind you", "uneasy", "restless"]

OPENERS: Final[dict[Voice, str]] = {
    "blunt": "I'll keep this short.",
    "driven": "We can do more, and here is how.",
    "cautious": "A careful quarter, and I would keep it that way.",
    "warm": "Thank you all for the quarter's work.",
    "measured": "Here is where things stand.",
}


def quarter_end(month: int) -> bool:
    return month % QUARTER == 0


def voice_of(shown: Callable[[str], float]) -> Voice:
    """A voice from displayed trait midpoints (`shown(key)`): blunt, driven, cautious, warm
    or measured."""
    ambition = shown("ambition")
    temperament = shown("temperament")
    sociability = shown("sociability")
    risk = shown("risk_appetite")
    if ambition >= VOICE_HIGH and temperament <= VOICE_LOW:
        return "blunt"
    if ambition >= VOICE_HIGH:
        return "driven"
    if risk <= VOICE_LOW:
        return "cautious"
    if sociability >= VOICE_HIGH:
        return "warm"
    return "measured"


def quarter_decisions(ls: LeadershipState, person_id: int, turn: int) -> list[str]:
    """The texts of what the holder did under authority this quarter (to `turn`)."""
    since = turn - QUARTER + 1
    return [d.text for d in ls.decisions if d.person_id == person_id and d.turn >= since]


def reporting_holders[D](
    keys: Iterable[str],
    *,
    seat: Callable[[str], D],
    in_play: Callable[[D], bool],
    seated: Callable[[D], int | None],
) -> list[tuple[str, int]]:
    """(seat key, holder) of each reporting seat in play with a holder, by key."""
    out = []
    for key in sorted(keys):
        s = seat(key)
        if not in_play(s):
            continue
        pid = seated(s)
        if pid is not None:
            out.append((key, pid))
    return out


def mood(values: list[float], uneasy: float, warn: float) -> Mood:
    """The quarterly meeting's mood from the committee's confidences: behind you at or above
    `uneasy`, uneasy at or above `warn`, else restless; missing without members."""
    if not values:
        return "missing"
    mean = sum(values) / len(values)
    if mean >= uneasy:
        return "behind you"
    if mean >= warn:
        return "uneasy"
    return "restless"


def term_passes(confidences: list[float], pass_at: float) -> bool:
    """A proposed committee term passes at `pass_at` of the voters' mean confidence."""
    mean = sum(confidences) / len(confidences) if confidences else EMPTY_VOTE
    return mean >= pass_at


def settle_term(record: EntityLeadership, passed: bool) -> EntityLeadership:
    """The record after the vote on its proposed term."""
    return replace(
        record,
        committee_elected=record.committee_proposed if passed else record.committee_elected,
        committee_proposed=None,
    )


def seat_committee(
    ls: LeadershipState, entity_id: int, seat: str, chosen: list[int], size: int, turn: int
) -> LeadershipState:
    """Seat the chosen members in slots 1.. and vacate every other slot up to the largest
    slot any entity's committee has held or `size`."""
    held = max((h.slot for h in ls.holders if h.seat == seat), default=0)
    for s in range(1, max(held, size) + 1):
        ls = put_holder(ls, entity_id, seat, s, chosen[s - 1] if s <= len(chosen) else None, turn)
    return ls
