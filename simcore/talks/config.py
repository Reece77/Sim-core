"""Shared YAML schemas for conversations (TST ADR-0008; generalised from TST's
`tst/sim/talks/config.py` and `tst/sim/meetings/config.py`). Model definitions only.

A game's `Balance` types its own keys with these classes, or with subclasses that add its own
fields. A kind's moves are a closed set that always includes `neutral`, which is what any move
the engine cannot accept becomes.
"""

from __future__ import annotations

from typing import Final

from pydantic import BaseModel, ConfigDict, Field, model_validator

NEUTRAL: Final = "neutral"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Band(_Frozen):
    """[lo, hi], written as a two-item list in YAML."""

    lo: float
    hi: float

    @model_validator(mode="before")
    @classmethod
    def _from_list(cls, value: object) -> object:
        if isinstance(value, list | tuple) and len(value) == 2:  # tunable-exempt: a pair
            return {"lo": value[0], "hi": value[1]}
        return value

    @model_validator(mode="after")
    def _check(self) -> Band:
        if self.lo > self.hi:
            raise ValueError("a band's lo must not exceed its hi")
        return self

    def clamp(self, x: float) -> float:
        return max(self.lo, min(self.hi, x))


class Output(_Frozen):
    """One thing a conversation moves: its value at a full-strength total (+1), and the most
    one conversation moves it either way."""

    points: float
    step: float = Field(gt=0)


class MoveRules(_Frozen):
    """A kind's closed move set and the checks on it.

    - `moves`: the closed set, `neutral` included;
    - `requires`: move -> a flag the prompt (or the conversation) must carry for the move to
      count (an offer the engine can make, a name the answer may use);
    - `cites`: moves that must cite one of the prompt's facts by index;
    - `exclusive`: groups of which at most one move counts in one answer.
    """

    moves: tuple[str, ...]
    requires: dict[str, str] = Field(default_factory=dict)
    cites: tuple[str, ...] = ()
    exclusive: tuple[tuple[str, ...], ...] = ()

    @model_validator(mode="after")
    def _check_rules(self) -> MoveRules:
        if NEUTRAL not in self.moves:
            raise ValueError(f"a kind's moves must include {NEUTRAL!r}")
        if len(set(self.moves)) != len(self.moves):
            raise ValueError("a kind's moves are distinct")
        named = {*self.requires, *self.cites, *(m for g in self.exclusive for m in g)}
        if not named <= set(self.moves):
            raise ValueError(f"rules name moves outside the set: {sorted(named - set(self.moves))}")
        if NEUTRAL in named:
            raise ValueError(f"{NEUTRAL!r} needs no rule")
        return self


def _check_table(name: str, table: dict[str, float], moves: tuple[str, ...], whole: bool) -> None:
    keys = set(table)
    if whole and keys != set(moves):
        raise ValueError(f"{name} needs exactly {list(moves)}")
    if not keys <= set(moves):
        raise ValueError(f"{name} names moves outside the set: {sorted(keys - set(moves))}")
    if any(not -1 <= v <= 1 for v in table.values()):
        raise ValueError(f"{name}: effects lie in [-1, 1]")


class TalkKind(MoveRules):
    """One kind of two-sided talk (TST 61): its published effects (move -> strength in -1..1),
    per-topic tables where they differ, the personality factor's weights by move, how many
    prompts it takes, and what it moves."""

    effects: dict[str, float]
    topic_effects: dict[str, dict[str, float]] = Field(default_factory=dict)
    trait_weights: dict[str, tuple[str, float]] = Field(default_factory=dict)
    prompts: Band  # prompts a talk takes, drawn (whole numbers)
    outputs: dict[str, Output]

    @model_validator(mode="after")
    def _check_kind(self) -> TalkKind:
        _check_table("effects", self.effects, self.moves, whole=True)
        for topic, table in self.topic_effects.items():
            _check_table(f"topic_effects[{topic!r}]", table, self.moves, whole=False)
        if not set(self.trait_weights) <= set(self.moves):
            raise ValueError("trait_weights name moves outside the set")
        if not self.outputs:
            raise ValueError("a kind moves at least one output")
        if self.prompts.lo < 1 or self.prompts.lo != int(self.prompts.lo):
            raise ValueError("prompts' band is whole numbers from 1")
        if self.prompts.hi != int(self.prompts.hi):
            raise ValueError("prompts' band is whole numbers from 1")
        return self


class TalksConfig(_Frozen):
    """The talks' shared tunables and their kinds, by name."""

    skill: Band  # the speaker's factor at attribute 1 and at the attribute maximum (0.8-1.2)
    trait_band: Band  # a personality factor's bounds
    receptiveness: Band  # the other side's drawn factor at each prompt
    delegate_noise: float = Field(ge=0, le=1)  # a delegate's draw: +- this x the skill band
    max_moves: int = Field(ge=1)  # moves one answer counts at most
    kinds: dict[str, TalkKind]


class MeetingKind(MoveRules):
    """One kind of meeting (TST 59): several parties, each with hidden priorities over the
    kind's topics; an answer moves the asking party fully and the others by `spill`."""

    topics: tuple[str, ...]
    effects: dict[str, float]  # move -> strength on an ordinary item
    problem_effects: dict[str, float]  # move -> strength on an item about a real problem
    item_points: float = Field(gt=0)  # points a full-strength answer moves the asker
    spill: float = Field(ge=0, le=1)  # share of an answer's effect the other parties feel
    step: float = Field(gt=0)  # most one party's value moves in one meeting
    priority_weight: float = Field(ge=0, le=1)  # how much a party's weight on a topic counts
    items: Band  # agenda items a meeting takes, drawn (whole numbers)

    @model_validator(mode="after")
    def _check_kind(self) -> MeetingKind:
        _check_table("effects", self.effects, self.moves, whole=True)
        _check_table("problem_effects", self.problem_effects, self.moves, whole=True)
        if not self.topics or len(set(self.topics)) != len(self.topics):
            raise ValueError("a meeting kind has distinct topics")
        if self.items.lo < 1 or self.items.lo != int(self.items.lo):
            raise ValueError("items' band is whole numbers from 1")
        if self.items.hi != int(self.items.hi):
            raise ValueError("items' band is whole numbers from 1")
        return self


class MeetingsConfig(_Frozen):
    skill: Band  # the speaker's factor (as TalksConfig.skill)
    impression: float = Field(default=0.0, ge=0)  # x (factor - 1) on every answer (TST 59.4)
    receptiveness: Band  # each party's drawn factor at one meeting
    priority_noise: float = Field(ge=0, lt=1)  # a draw moves a priority weight by +- this share
    max_moves: int = Field(ge=1)
    kinds: dict[str, MeetingKind]
