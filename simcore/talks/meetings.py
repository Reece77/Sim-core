"""The meeting pattern (generalised from TST's `tst/sim/meetings/`, TST formulas 59.1).

A meeting has several parties; each agenda item is asked by one of them and is about one of the
kind's topics. Each party has hidden priority weights over the topics (summing to 1) and a hidden
receptiveness, drawn when the meeting opens. An answer's strength (the published table, or the
problem table for an item about a real problem) is scaled by the speaker's factor and moves the
asking party fully and every other party by `spill`, each x their relevance (1 +
priority_weight x (topics x weight - 1)) x their receptiveness. Each party's total is clamped to
the kind's step.

Draws, on a generator the caller passes in, in this order: the number of items, then for each
party its priority weights' noise (one draw a topic), then each party's receptiveness.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np

from simcore.kernel.errors import InvalidDataError
from simcore.kernel.hidden import hidden_field, view
from simcore.talks.bounds import bounded, clamp
from simcore.talks.config import MeetingKind, MeetingsConfig
from simcore.talks.engine import check
from simcore.talks.models import Move, TalkRuleError, TalkStatus
from simcore.talks.opening import draw_count, draw_factors


@dataclass(frozen=True, slots=True)
class Item:
    """One agenda item, asked by `party` (an index into `Meeting.parties`)."""

    n: int
    party: int
    topic: str
    title: str
    text: str
    facts: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    problem: bool = False


@dataclass(frozen=True, slots=True)
class MeetingHidden:
    """HIDDEN: each party's priority weights over the kind's topics, its receptiveness this
    meeting, and the speaker's factor."""

    priorities: tuple[tuple[float, ...], ...] = hidden_field()
    receptiveness: tuple[float, ...] = hidden_field()
    skill: float = hidden_field()


@dataclass(frozen=True, slots=True)
class MeetingAnswer:
    n: int
    claimed: tuple[Move, ...]
    moves: tuple[Move, ...]
    strength: float  # -1..1, the published table's, before any scaling


@dataclass(frozen=True, slots=True)
class MeetingOutcome:
    """Each party's change (by the game's party id), within the kind's step; the moves used."""

    deltas: tuple[tuple[int, float], ...]
    used: tuple[tuple[str, int], ...]

    def delta(self, party: int) -> float:
        return dict(self.deltas).get(party, 0.0)


@dataclass(frozen=True, slots=True)
class Meeting:
    """`parties` are the game's ids for the other side's members, in the order items and the
    hidden draws index them."""

    kind: str
    key: tuple[int, ...]
    opened_turn: int
    parties: tuple[int, ...]
    items: tuple[Item, ...]
    hidden: MeetingHidden
    flags: tuple[str, ...] = ()
    answers: tuple[MeetingAnswer, ...] = ()
    status: TalkStatus = "open"
    outcome: MeetingOutcome | None = None

    @property
    def next_item(self) -> Item | None:
        n = len(self.answers)
        return self.items[n] if n < len(self.items) else None


@view(source=Meeting)
@dataclass(frozen=True, slots=True)
class MeetingView:
    """A meeting as an API or a prompt may see it: everything but the hidden draws."""

    kind: str
    key: tuple[int, ...]
    opened_turn: int
    parties: tuple[int, ...]
    items: tuple[Item, ...]
    flags: tuple[str, ...]
    answers: tuple[MeetingAnswer, ...]
    status: TalkStatus
    outcome: MeetingOutcome | None

    @classmethod
    def of(cls, m: Meeting) -> MeetingView:
        return cls(
            m.kind,
            m.key,
            m.opened_turn,
            m.parties,
            m.items,
            m.flags,
            m.answers,
            m.status,
            m.outcome,
        )


def relevance(meeting: Meeting, kind: MeetingKind, party: int, item: Item) -> float:
    w = meeting.hidden.priorities[party][kind.topics.index(item.topic)]
    return 1 + kind.priority_weight * (len(kind.topics) * w - 1)


def strength_public(kind: MeetingKind, item: Item, moves: tuple[Move, ...]) -> float:
    """The moves' fixed effects from the published table only: what a party's shown reaction
    is worded from."""
    t = kind.problem_effects if item.problem else kind.effects
    return clamp(sum(t[m.kind] for m in moves), 1.0)


def scaled(meeting: Meeting, strength: float, cfg: MeetingsConfig) -> float:
    """The speaker's factor: x factor on a gain, x (lo + hi - factor) on a loss, plus the
    impression the speaker makes, impression x (factor - 1)."""
    f = meeting.hidden.skill
    out = strength * f if strength >= 0 else strength * (cfg.skill.lo + cfg.skill.hi - f)
    return out + cfg.impression * (f - 1)


def play_item(meeting: Meeting, claimed: tuple[Move, ...], cfg: MeetingsConfig) -> Meeting:
    """One answer to the next item; after the last, the meeting is done and its outcome set."""
    if meeting.status != "open":
        raise TalkRuleError(f"this meeting is over ({meeting.status})")
    item = meeting.next_item
    if item is None:
        raise TalkRuleError("the agenda is finished")
    kind = cfg.kinds[meeting.kind]
    moves = check(kind, item.facts, (*item.flags, *meeting.flags), claimed, cfg.max_moves)
    answer = MeetingAnswer(item.n, claimed, moves, strength_public(kind, item, moves))
    out = replace(meeting, answers=(*meeting.answers, answer))
    if out.next_item is None:
        out = replace(out, status="done", outcome=outcome(out, cfg))
    return out


def outcome(meeting: Meeting, cfg: MeetingsConfig) -> MeetingOutcome:
    kind = cfg.kinds[meeting.kind]
    items = {i.n: i for i in meeting.items}
    deltas = [0.0] * len(meeting.parties)
    for a in meeting.answers:
        item = items[a.n]
        s = scaled(meeting, a.strength, cfg) * kind.item_points
        for i in range(len(meeting.parties)):
            share = 1.0 if i == item.party else kind.spill
            deltas[i] += (
                s * share * relevance(meeting, kind, i, item) * meeting.hidden.receptiveness[i]
            )
    counts = Counter(m.kind for a in meeting.answers for m in a.moves)
    return MeetingOutcome(
        deltas=tuple(
            (p, bounded(d, kind.step)) for p, d in zip(meeting.parties, deltas, strict=True)
        ),
        used=tuple(sorted(counts.items())),
    )


def skip(meeting: Meeting) -> Meeting:
    """Skipping gives today's outcome: nothing the meeting would have moved moves."""
    if meeting.status != "open":
        raise TalkRuleError(f"this meeting is over ({meeting.status})")
    return replace(meeting, status="skipped", outcome=None)


def replay(meeting: Meeting, rounds: tuple[tuple[Move, ...], ...], cfg: MeetingsConfig) -> Meeting:
    for claimed in rounds:
        meeting = play_item(meeting, claimed, cfg)
    return meeting


def draw_priorities(
    gen: np.random.Generator, base: tuple[float, ...], noise: float
) -> tuple[float, ...]:
    """A party's weights this meeting: each base weight x (1 + noise x (2u - 1)), normalised to
    sum to 1; one draw a topic."""
    raw = [max(0.0, w) * (1 + noise * (2 * float(gen.random()) - 1)) for w in base]
    total = sum(raw)
    if total <= 0:
        return tuple(1 / len(base) for _ in base)
    return tuple(w / total for w in raw)


def open_meeting(
    gen: np.random.Generator,
    cfg: MeetingsConfig,
    kind: str,
    key: tuple[int, ...],
    turn: int,
    parties: Sequence[int],
    items: Sequence[Item],
    skill: float,
    base_priorities: Sequence[tuple[float, ...]],
    *,
    flags: tuple[str, ...] = (),
) -> Meeting:
    """A meeting on the first n of the game's candidate items (n drawn from the kind's band), with
    each party's priorities drawn around its base weights (the game's, from public or hidden
    traits) and its receptiveness."""
    k = cfg.kinds[kind]
    if not parties or not items:
        raise InvalidDataError("a meeting needs at least one party and one item")
    if len(base_priorities) != len(parties):
        raise InvalidDataError("a meeting needs one priority row a party")
    if any(len(row) != len(k.topics) for row in base_priorities):
        raise InvalidDataError(f"a priority row has one weight a topic ({len(k.topics)})")
    if any(not 0 <= i.party < len(parties) or i.topic not in k.topics for i in items):
        raise InvalidDataError("an item names an unknown party or topic")
    n = min(draw_count(gen, k.items), len(items))
    chosen = tuple(replace(it, n=i) for i, it in enumerate(items[:n]))
    priorities = tuple(draw_priorities(gen, tuple(b), cfg.priority_noise) for b in base_priorities)
    return Meeting(
        kind=kind,
        key=key,
        opened_turn=turn,
        parties=tuple(parties),
        items=chosen,
        hidden=MeetingHidden(
            priorities=priorities,
            receptiveness=draw_factors(gen, len(parties), cfg.receptiveness),
            skill=skill,
        ),
        flags=flags,
    )
