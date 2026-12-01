"""Seat holders' pitches: big moves they propose for the player to approve (TST formulas.md
27.1, TST ADR-0015; 0.4).

Lifted from PT `ptk/sim/firmorg/pitches.py` (ported from TST's): the machinery, with the
kinds, their candidates, what approval does and what follow-through measures the game's.

In a draw month each holder whose seat pitches first lapses its pending pitches, then draws
two uniforms on the stream its caller names, keyed (entity id, person id): whether it pitches
(`pitch_chance` from its TRUE ambition) and which candidate (the best with the game's
probability, `right_chance` from its TRUE seat score, else the second best). The low and high
cases widen for a holder the entity rates lower (its DISPLAYED seat score: `case_spread`).
Neither true ambition, nor the score, nor the draw ever reaches a number the player sees
(TST 27.6).

An answer settles a pending pitch: declined; or carried out by the game's `execute`, approved
if it applies and failed (nothing changed) if a rule forbids it. `record_months` after
approval each approved pitch is scored hit (at or above its central case) or miss.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Final, Literal, Protocol

from simcore.kernel.errors import SimError
from simcore.kernel.rng import RngFactory
from simcore.org.authority import ActingHolder
from simcore.org.seat_models import LeadershipState, Pitch, with_pitch
from simcore.org.seats import SeatSchema

QUARTER: Final = 3  # tunable-exempt: calendar
DRAWS: Final = 2  # tunable-exempt: uniforms a draw month: whether, then which (27.1)
AMBITION_NEUTRAL: Final = 10  # tunable-exempt: the attribute scale's neutral point
SPREAD_PIVOT: Final = 15  # tunable-exempt: the displayed score at which the spread is its base

type PitchAnswer = Literal["approve", "modify", "decline"]


class PitchTerms(Protocol):
    """The pitches' balance section, as far as the machinery reads it."""

    @property
    def base(self) -> float: ...
    @property
    def per_ambition(self) -> float: ...
    @property
    def chance_clamp(self) -> tuple[float, float]: ...
    @property
    def record_months(self) -> int: ...
    @property
    def spread_base(self) -> float: ...
    @property
    def spread_per_point(self) -> float: ...
    @property
    def spread_clamp(self) -> tuple[float, float]: ...
    @property
    def decline_morale(self) -> float: ...
    @property
    def decline_morale_high_ego(self) -> float: ...
    @property
    def high_ego(self) -> float: ...


def pitch_chance(ambition: float, terms: PitchTerms) -> float:
    """P(a holder pitches this quarter) from its TRUE ambition (TST 27.1)."""
    lo, hi = terms.chance_clamp
    return max(lo, min(hi, terms.base + terms.per_ambition * (ambition - AMBITION_NEUTRAL)))


def case_spread(shown: float, terms: PitchTerms) -> float:
    """The cases' half-width as a share of the central case, from the DISPLAYED seat score."""
    lo, hi = terms.spread_clamp
    return max(lo, min(hi, terms.spread_base + terms.spread_per_point * (SPREAD_PIVOT - shown)))


def decline_drop(ego: float, terms: PitchTerms) -> float:
    """The morale a declined pitch costs its holder (more at high ego)."""
    return terms.decline_morale_high_ego if ego >= terms.high_ego else terms.decline_morale


def quarter_start(month: int) -> bool:
    """A quarter's first month (January, April, July, October)."""
    return (month - 1) % QUARTER == 0


@dataclass(frozen=True, slots=True)
class PitchCandidate:
    score: float  # higher is better (comparable within a seat)
    kind: str
    title: str
    why: str
    cost_cents: int
    central: int
    params: tuple[tuple[str, int], ...]
    baseline: int = 0


def best_first(candidates: Iterable[PitchCandidate]) -> list[PitchCandidate]:
    """Best first, ties by title."""
    return sorted(candidates, key=lambda c: (-c.score, c.title))


def make_pitch(
    pitch_id: int,
    entity_id: int,
    seat: str,
    slot: int,
    person_id: int,
    turn: int,
    pick: PitchCandidate,
    half_width: float,
) -> Pitch:
    return Pitch(
        id=pitch_id,
        entity_id=entity_id,
        seat=seat,
        slot=slot,
        person_id=person_id,
        kind=pick.kind,
        title=pick.title,
        why=pick.why,
        made_turn=turn,
        cost_cents=pick.cost_cents,
        low=round(pick.central * (1 - half_width)),
        central=pick.central,
        high=round(pick.central * (1 + half_width)),
        params=pick.params,
        baseline=pick.baseline,
    )


class LeadershipAccess[S](Protocol):
    """How the game reads and replaces its `LeadershipState` sub-state."""

    def leadership(self, state: S) -> LeadershipState: ...
    def with_leadership(self, state: S, leadership: LeadershipState) -> S: ...


def put_pitch[S](state: S, access: LeadershipAccess[S], pitch: Pitch) -> S:
    return access.with_leadership(state, with_pitch(access.leadership(state), pitch))


def draw_month_pitches[S, L, D: SeatSchema](
    state: S,
    *,
    turn: int,
    entity_id: int,
    holders: Iterable[ActingHolder[D]],
    access: LeadershipAccess[S],
    rng: RngFactory,
    stream: str,
    terms: PitchTerms,
    ambition: Callable[[S, int], float],
    candidates: Callable[[S, ActingHolder[D]], list[PitchCandidate]],
    pick_quality: Callable[[S, ActingHolder[D]], float],
    shown_score: Callable[[S, ActingHolder[D]], float],
    lapsed_log: Callable[[S, Pitch], L],
    made_log: Callable[[S, Pitch], L],
    force: bool = False,
) -> tuple[S, list[L]]:
    """A draw month: each listed holder whose seat pitches may pitch once (`force`: every
    holder pitches; a debug route). `candidates` are best first."""
    logs: list[L] = []
    for h in holders:
        if not h.seat.pitches:
            continue
        for p in access.leadership(state).pitches:
            if p.entity_id == entity_id and p.person_id == h.person_id and p.status == "pending":
                state = put_pitch(state, access, replace(p, status="lapsed", resolved_turn=turn))
                logs.append(lapsed_log(state, p))
        gen = rng.stream(turn, stream, entity_id, h.person_id)
        u_pitch, u_pick = (float(gen.random()) for _ in range(DRAWS))
        if not force and u_pitch >= pitch_chance(ambition(state, h.person_id), terms):
            continue
        options = candidates(state, h)
        if not options:
            continue
        q = pick_quality(state, h)
        pick = options[0] if u_pick < q or len(options) == 1 else options[1]
        s = case_spread(shown_score(state, h), terms)
        pitch = make_pitch(
            access.leadership(state).next_pitch_id,
            entity_id,
            h.seat.key,
            h.slot,
            h.person_id,
            turn,
            pick,
            s,
        )
        state = put_pitch(state, access, pitch)
        logs.append(made_log(state, pitch))
    return state, logs


# --- Answers ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Settled[S, E, L]:
    """A settled pitch: approved (or failed, with `error`), and what carrying it out did."""

    state: S
    pitch: Pitch
    entries: tuple[E, ...] = ()
    log: tuple[L, ...] = ()
    error: str | None = None


def decline_pitch[S](state: S, access: LeadershipAccess[S], pitch: Pitch, turn: int) -> S:
    return put_pitch(state, access, replace(pitch, status="declined", resolved_turn=turn))


def settle_pitch[S, E, L](
    state: S,
    access: LeadershipAccess[S],
    pitch: Pitch,
    turn: int,
    execute: Callable[[S, Pitch], tuple[S, tuple[E, ...], tuple[L, ...]]],
) -> Settled[S, E, L]:
    """Carry out an approved pitch through the game's `execute` (which may record what it
    made on the pitch). A `SimError` fails it and changes nothing else."""
    try:
        after, entries, logs = execute(state, pitch)
    except SimError as exc:
        failed = replace(pitch, status="failed", resolved_turn=turn)
        return Settled(put_pitch(state, access, failed), failed, error=str(exc))
    current = access.leadership(after).pitch(pitch.id) or pitch
    done = replace(current, status="approved", resolved_turn=turn)
    return Settled(put_pitch(after, access, done), done, entries, logs)


# --- Follow-through ---------------------------------------------------------------------------


def score_due_pitches[S, E, L](
    state: S,
    *,
    turn: int,
    access: LeadershipAccess[S],
    record_months: int,
    measure: Callable[[S, Pitch], int],
    scored: Callable[[S, Pitch, bool, int], tuple[S, L]],
    running: Callable[[S, Pitch], tuple[S, Pitch, tuple[E, ...]]] | None = None,
) -> tuple[S, list[E], list[L]]:
    """Each approved, unscored pitch: the game's `running` step first (a programme that runs
    for months), then, `record_months` after approval, scored against its central case. The
    game's `scored` applies the hit or miss to the holder and logs it."""
    entries: list[E] = []
    logs: list[L] = []
    for p in access.leadership(state).pitches:
        start = p.resolved_turn
        if p.status != "approved" or p.outcome is not None or start is None:
            continue
        if running is not None:
            state, p, more = running(state, p)
            entries += more
        if turn < start + record_months:
            continue
        value = measure(state, p)
        hit = value >= p.central
        done = replace(p, outcome="hit" if hit else "miss", outcome_turn=turn, measured=value)
        state = put_pitch(state, access, done)
        state, item = scored(state, done, hit, value)
        logs.append(item)
    return state, entries, logs


def pitch_record(pitches: Iterable[Pitch], person_id: int) -> tuple[int, int]:
    """(hits, misses) of a holder's scored pitches."""
    scored = [p for p in pitches if p.person_id == person_id and p.outcome]
    return sum(1 for p in scored if p.outcome == "hit"), sum(
        1 for p in scored if p.outcome == "miss"
    )
