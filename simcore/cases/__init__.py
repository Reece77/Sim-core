"""Generic staged cases (plan 2.4 item 3; SC-0007). Seeds: PT `ptk/sim/risk/` (claims,
discipline cases, inquiries: `stage`, `stage_until`, ranges, seeded outcomes) and TST
`tst/sim/regulation/cases.py`.

A `CaseKind` declares its stages (each with a length range in months and the responses the
player may give there), how wide the shown odds range is, how many months ahead a stage's end
is warned, and its outcomes with their effects. The machinery runs the stage clock, the draws
and the reveal:

- the true odds (basis points that the case goes the first outcome's way) are the game's,
  computed by its own formula, and are **hidden**; the player sees `CaseView`, a range that
  always contains them;
- stages run in order and never skip; a response can shift the odds or end the case at once
  (a settlement, a plea);
- every draw uses one generator per case per month, from a stream the game passes in
  (`rng.stream(turn, game_stream, case_id)` at the call site); what is drawn from it is the
  kind's **draw policy** (0.2): when a stage ends, whether the outcome goes the first way and
  where the shown range sits. `IntegerDraws` (the default) is 0.1's: integers drawn as they are
  needed, in a fixed order (at opening the range's placement, then the first stage's length;
  at a stage's end the next length; at the last stage's end the outcome). `UniformSlots` is PT's
  risk cases': one vector of uniforms a month, each decision reading its own slot.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Final, Protocol

import numpy as np

from simcore.interfaces import Effect
from simcore.kernel.errors import InvalidCaseError
from simcore.kernel.hidden import hidden_field, view
from simcore.kernel.money import BP_DENOMINATOR

ODDS_MAX: Final = BP_DENOMINATOR


@dataclass(frozen=True, slots=True)
class ResponseDef:
    name: str
    odds_shift_bp: int = 0  # added to the true odds (then clamped to 0..10000)
    ends_with: str | None = None  # an outcome name: the response closes the case at once


@dataclass(frozen=True, slots=True)
class StageDef:
    name: str
    min_months: int
    max_months: int
    responses: tuple[ResponseDef, ...] = ()


@dataclass(frozen=True, slots=True)
class OutcomeDef:
    name: str
    effects: tuple[Effect, ...] = ()


class DrawPolicy(Protocol):
    """What a case draws each month it is opened or reaches a stage's end (0.2). `month`
    turns the month's generator into the month's draws; the other calls read them."""

    def month(self, gen: np.random.Generator) -> object: ...

    def stage_until(self, stage: StageDef, turn: int, draws: object, *, opening: bool) -> int:
        """The last month of `stage`, entered at `turn` (opening: the case's first stage)."""
        ...

    def won(self, true_odds_bp: int, draws: object) -> bool:
        """Whether the case goes the first outcome's way, at the last stage's end."""
        ...

    def shown(self, band_bp: int, true_bp: int, draws: object) -> tuple[int, int]:
        """The shown range's bounds before clamping: `band_bp` wide around the truth."""
        ...


@dataclass(frozen=True, slots=True)
class IntegerDraws:
    """0.1's draws, unchanged: integers drawn lazily from the month's generator."""

    def month(self, gen: np.random.Generator) -> object:
        return gen

    def stage_until(self, stage: StageDef, turn: int, draws: object, *, opening: bool) -> int:
        assert isinstance(draws, np.random.Generator)
        length = int(draws.integers(stage.min_months, stage.max_months + 1))
        return turn + length - 1 if opening else turn + length

    def won(self, true_odds_bp: int, draws: object) -> bool:
        assert isinstance(draws, np.random.Generator)
        return int(draws.integers(0, ODDS_MAX)) < true_odds_bp

    def shown(self, band_bp: int, true_bp: int, draws: object) -> tuple[int, int]:
        assert isinstance(draws, np.random.Generator)
        below = int(draws.integers(0, band_bp + 1))
        return true_bp - below, true_bp - below + band_bp


@dataclass(frozen=True, slots=True)
class UniformSlots:
    """One vector of `size` uniforms in [0, 1) a month (`gen.random(size)`), each decision
    reading its own slot (PT's claims, discipline cases and inquiries): a stage ends `span(u)`
    months after the month it starts, `span(u) = lo + min(hi - lo, int(u x (hi - lo + 1)))`;
    the case goes the first way when `u < odds`; the range sits `u x band` below the truth.
    Every month's generator is fresh, so a month that decides nothing may draw nothing."""

    size: int
    stage_slot: int
    outcome_slot: int
    range_slot: int

    def __post_init__(self) -> None:
        if not all(
            0 <= i < self.size for i in (self.stage_slot, self.outcome_slot, self.range_slot)
        ):
            raise InvalidCaseError("draw slots must index the month's vector")

    def month(self, gen: np.random.Generator) -> object:
        return [float(x) for x in gen.random(self.size)]

    def _u(self, draws: object, slot: int) -> float:
        assert isinstance(draws, list)
        return float(draws[slot])

    def stage_until(self, stage: StageDef, turn: int, draws: object, *, opening: bool) -> int:
        lo, hi = stage.min_months, stage.max_months
        return turn + lo + min(hi - lo, int(self._u(draws, self.stage_slot) * (hi - lo + 1)))

    def won(self, true_odds_bp: int, draws: object) -> bool:
        return self._u(draws, self.outcome_slot) < true_odds_bp / ODDS_MAX

    def shown(self, band_bp: int, true_bp: int, draws: object) -> tuple[int, int]:
        below = int(self._u(draws, self.range_slot) * band_bp)
        return true_bp - below, true_bp - below + band_bp


DEFAULT_DRAWS: Final = IntegerDraws()


@dataclass(frozen=True, slots=True)
class CaseKind:
    key: str
    stages: tuple[StageDef, ...]
    win: OutcomeDef  # drawn with the true odds at the last stage's end
    lose: OutcomeDef
    settled: tuple[OutcomeDef, ...] = ()  # outcomes a response can end the case with
    odds_band_bp: int = 2000  # the shown range's width
    warn_months: int = 1  # a stage's end is warned this many months ahead
    draws: DrawPolicy = field(default=DEFAULT_DRAWS, compare=False)  # 0.2: what a month draws

    def __post_init__(self) -> None:
        if not self.stages:
            raise InvalidCaseError(f"case kind {self.key}: needs at least one stage")
        for st in self.stages:
            if not 1 <= st.min_months <= st.max_months:
                raise InvalidCaseError(f"case kind {self.key}: stage {st.name} months invalid")
            for r in st.responses:
                if r.ends_with is not None and r.ends_with not in self.outcome_names:
                    raise InvalidCaseError(f"case kind {self.key}: unknown outcome {r.ends_with}")
        if not 0 <= self.odds_band_bp <= ODDS_MAX:
            raise InvalidCaseError(f"case kind {self.key}: odds band must be 0..10000 bp")

    @property
    def outcome_names(self) -> tuple[str, ...]:
        return (self.win.name, self.lose.name, *(o.name for o in self.settled))

    def outcome(self, name: str) -> OutcomeDef:
        for o in (self.win, self.lose, *self.settled):
            if o.name == name:
                return o
        raise InvalidCaseError(f"case kind {self.key}: unknown outcome {name}")


@dataclass(frozen=True, slots=True)
class Case:
    id: int
    kind: str
    entity_id: int  # whose case it is
    subject_id: int  # what or whom it concerns
    opened_turn: int
    stage_index: int
    stage_until: int  # the stage's last month
    shown_low_bp: int
    shown_high_bp: int
    true_odds_bp: int = hidden_field()
    responses: tuple[tuple[int, str], ...] = ()  # (stage index, response name)
    outcome: str | None = None
    closed_turn: int | None = None

    @property
    def open(self) -> bool:
        return self.outcome is None


@view(source=Case)
@dataclass(frozen=True, slots=True)
class CaseView:
    """What the player (or a prompt) may see of a case."""

    id: int
    kind: str
    stage: str
    stage_until: int
    warned: bool  # the stage ends within the kind's warning window
    odds_low_bp: int
    odds_high_bp: int
    responses: tuple[str, ...]  # what may be answered now
    outcome: str | None


def _clamp_bp(x: int) -> int:
    return min(max(x, 0), ODDS_MAX)


def _shown(kind: CaseKind, true_bp: int, draws: object) -> tuple[int, int]:
    """A range of width odds_band around the true odds, placed by the kind's draw, clamped
    to 0..10000 (so it always contains the truth)."""
    low, high = kind.draws.shown(kind.odds_band_bp, true_bp, draws)
    return _clamp_bp(low), _clamp_bp(high)


def open_case(
    kind: CaseKind,
    *,
    case_id: int,
    entity_id: int,
    subject_id: int,
    turn: int,
    true_odds_bp: int,
    gen: np.random.Generator,
) -> Case:
    """A new case at its first stage. Draws (by the kind's policy): the shown range's
    placement, the stage's end."""
    if not 0 <= true_odds_bp <= ODDS_MAX:
        raise InvalidCaseError("true odds must be 0..10000 bp")
    draws = kind.draws.month(gen)
    low, high = _shown(kind, true_odds_bp, draws)
    return Case(
        id=case_id,
        kind=kind.key,
        entity_id=entity_id,
        subject_id=subject_id,
        opened_turn=turn,
        stage_index=0,
        stage_until=kind.draws.stage_until(kind.stages[0], turn, draws, opening=True),
        shown_low_bp=low,
        shown_high_bp=high,
        true_odds_bp=true_odds_bp,
    )


def respond(kind: CaseKind, case: Case, response: str, turn: int) -> Case:
    """Record the player's response at the current stage: it shifts the odds (the shown
    range moves with them, so it still contains them) or ends the case."""
    if not case.open:
        raise InvalidCaseError(f"case {case.id} is closed")
    stage = kind.stages[case.stage_index]
    chosen = next((r for r in stage.responses if r.name == response), None)
    if chosen is None:
        raise InvalidCaseError(f"{response!r} is not a response at stage {stage.name}")
    if any(i == case.stage_index for i, _ in case.responses):
        raise InvalidCaseError(f"case {case.id} already answered at stage {stage.name}")
    odds = _clamp_bp(case.true_odds_bp + chosen.odds_shift_bp)
    moved = odds - case.true_odds_bp
    low, high = _clamp_bp(case.shown_low_bp + moved), _clamp_bp(case.shown_high_bp + moved)
    case = replace(
        case,
        true_odds_bp=odds,
        shown_low_bp=min(low, odds),
        shown_high_bp=max(high, odds),
        responses=(*case.responses, (case.stage_index, response)),
    )
    if chosen.ends_with is not None:
        case = replace(case, outcome=chosen.ends_with, closed_turn=turn)
    return case


def advance(kind: CaseKind, case: Case, turn: int, gen: np.random.Generator) -> Case:
    """The case's month: nothing before its stage's last month; then the next stage (one at a
    time, never skipping) with its drawn end, or after the last stage the outcome, drawn with
    the true odds (by the kind's draw policy)."""
    if not case.open or turn < case.stage_until:
        return case
    draws = kind.draws.month(gen)
    if case.stage_index + 1 < len(kind.stages):
        nxt = case.stage_index + 1
        until = kind.draws.stage_until(kind.stages[nxt], turn, draws, opening=False)
        return replace(case, stage_index=nxt, stage_until=until)
    won = kind.draws.won(case.true_odds_bp, draws)
    return replace(case, outcome=kind.win.name if won else kind.lose.name, closed_turn=turn)


def case_view(kind: CaseKind, case: Case, turn: int) -> CaseView:
    stage = kind.stages[case.stage_index]
    answered = any(i == case.stage_index for i, _ in case.responses)
    return CaseView(
        id=case.id,
        kind=case.kind,
        stage=stage.name,
        stage_until=case.stage_until,
        warned=case.open and case.stage_until - turn < kind.warn_months,
        odds_low_bp=case.shown_low_bp,
        odds_high_bp=case.shown_high_bp,
        responses=() if not case.open or answered else tuple(r.name for r in stage.responses),
        outcome=case.outcome,
    )
