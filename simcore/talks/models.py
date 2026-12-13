"""Talk records (generalised from TST's `tst/sim/talks/models.py`, TST ADR-0023).

A talk is one conversation between the speaker (the player, or a delegate) and another side:
its prompts (each from facts the engine displays), the other side's hidden draws (`TalkHidden`)
and the answers. `TalkHidden` never reaches an API or a prompt: both read a talk through
`TalkView` (SC-0008).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from simcore.kernel.errors import SimError
from simcore.kernel.hidden import hidden_field, view

type TalkStatus = Literal["open", "done", "skipped"]


class TalkRuleError(SimError):
    """A move on a talk or meeting that is over, or past its last prompt."""

    code = "talk_rule"


@dataclass(frozen=True, slots=True)
class Move:
    """One move from a kind's closed set; `fact` is the prompt's fact a citing move names."""

    kind: str
    fact: int | None = None


@dataclass(frozen=True, slots=True)
class Prompt:
    """One question or agenda point. `facts` are displayed facts an answer may cite; `flags`
    are what the engine allows at this prompt (an offer it can make, a name the answer may use)
    and are checked against a kind's `requires`."""

    n: int
    topic: str
    title: str
    text: str
    facts: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TalkHidden:
    """HIDDEN: the other side's receptiveness at each prompt, drawn when the talk opens; the
    speaker's factor; the other side's personality factor by move."""

    receptiveness: tuple[float, ...] = hidden_field()
    skill: float = hidden_field()
    traits: tuple[tuple[str, float], ...] = hidden_field(default=())


@dataclass(frozen=True, slots=True)
class Answer:
    """One prompt answered: the moves as claimed and as checked, and their public strength
    (-1..1, from the published tables, before the hidden scaling)."""

    n: int
    claimed: tuple[Move, ...]
    moves: tuple[Move, ...]
    strength: float


@dataclass(frozen=True, slots=True)
class Outcome:
    """What a talk did: each output's value, within its step, sorted by name; and how often each
    move counted, sorted by move (a game reads an offer made from these counts)."""

    values: tuple[tuple[str, float], ...]
    used: tuple[tuple[str, int], ...]

    def value(self, name: str) -> float:
        return dict(self.values).get(name, 0.0)

    def count(self, move: str) -> int:
        return dict(self.used).get(move, 0)


@dataclass(frozen=True, slots=True)
class Talk:
    """`key` is the game's (its subject's ids); `flags` hold at every prompt; `gain` is a public
    multiplier on positive answers (a stance, a credibility)."""

    kind: str
    key: tuple[int, ...]
    opened_turn: int
    prompts: tuple[Prompt, ...]
    hidden: TalkHidden
    flags: tuple[str, ...] = ()
    gain: float = 1.0
    answers: tuple[Answer, ...] = ()
    status: TalkStatus = "open"
    outcome: Outcome | None = None

    @property
    def next_prompt(self) -> Prompt | None:
        n = len(self.answers)
        return self.prompts[n] if n < len(self.prompts) else None


@view(source=Talk)
@dataclass(frozen=True, slots=True)
class TalkView:
    """A talk as an API or a prompt may see it: everything but the hidden draws."""

    kind: str
    key: tuple[int, ...]
    opened_turn: int
    prompts: tuple[Prompt, ...]
    flags: tuple[str, ...]
    gain: float
    answers: tuple[Answer, ...]
    status: TalkStatus
    outcome: Outcome | None

    @classmethod
    def of(cls, talk: Talk) -> TalkView:
        return cls(
            talk.kind,
            talk.key,
            talk.opened_turn,
            talk.prompts,
            talk.flags,
            talk.gain,
            talk.answers,
            talk.status,
            talk.outcome,
        )
