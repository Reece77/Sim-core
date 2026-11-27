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
  (`rng.stream(turn, game_stream, case_id)` at the call site), in a fixed order: a stage's
  length, then (at the last stage's end) the outcome.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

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


@dataclass(frozen=True, slots=True)
class CaseKind:
    key: str
    stages: tuple[StageDef, ...]
    win: OutcomeDef  # drawn with the true odds at the last stage's end
    lose: OutcomeDef
    settled: tuple[OutcomeDef, ...] = ()  # outcomes a response can end the case with
    odds_band_bp: int = 2000  # the shown range's width
    warn_months: int = 1  # a stage's end is warned this many months ahead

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


def _length(stage: StageDef, gen: np.random.Generator) -> int:
    return int(gen.integers(stage.min_months, stage.max_months + 1))


def _shown(kind: CaseKind, true_bp: int, gen: np.random.Generator) -> tuple[int, int]:
    """A range of width odds_band around the true odds, placed by one uniform draw, clamped
    to 0..10000 (so it always contains the truth)."""
    below = int(gen.integers(0, kind.odds_band_bp + 1))
    return _clamp_bp(true_bp - below), _clamp_bp(true_bp - below + kind.odds_band_bp)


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
    """A new case at its first stage. Draws: the shown range's placement, the stage length."""
    if not 0 <= true_odds_bp <= ODDS_MAX:
        raise InvalidCaseError("true odds must be 0..10000 bp")
    low, high = _shown(kind, true_odds_bp, gen)
    return Case(
        id=case_id,
        kind=kind.key,
        entity_id=entity_id,
        subject_id=subject_id,
        opened_turn=turn,
        stage_index=0,
        stage_until=turn + _length(kind.stages[0], gen) - 1,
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
    time, never skipping) with its drawn length, or after the last stage the outcome, drawn
    with the true odds."""
    if not case.open or turn < case.stage_until:
        return case
    if case.stage_index + 1 < len(kind.stages):
        nxt = case.stage_index + 1
        return replace(case, stage_index=nxt, stage_until=turn + _length(kind.stages[nxt], gen))
    won = int(gen.integers(0, ODDS_MAX)) < case.true_odds_bp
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
