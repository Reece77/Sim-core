"""Seat holders acting under authority (TST formulas.md 24.1-24.2, TST ADR-0015; 0.4).

Lifted from PT `ptk/sim/firmorg/authority.py` (ported from TST's): the month's machinery, with
the acts themselves and each seat's rule the game's.

- A game registers the action kinds a holder may take (`AuthorityKinds`), each with its
  handler; the game's one-off kinds (always the player's: TST 24.1) and any kind not
  registered are refused with `OneOffError`.
- `holders_acting` lists every seat with authority in play, slot by slot, whose holder sits
  and whose grant is enabled, in the seat data's order.
- `run_holders` runs each listed holder's rule (the game's, by seat key). Each holder draws on
  the stream its caller names, keyed (seat index, entity id, slot): the first uniform decides
  whether the holder takes the right rule this month, with probability
  `right_chance(true score)`; the rule's own draws come after it on the same generator. Each holder
  has the month's `energy_per_month` for its seat's acts; its own energy is restored after.
- A rule acts through `HolderMonth.act`: an act a rule forbids (a `SimError`) changes nothing
  and is not recorded; one that applies is a `SeatDecision` (its mistake flag engine-only).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Protocol

import numpy as np

from simcore.kernel.errors import OneOffError, RegistryError, SimError
from simcore.kernel.rng import RngFactory
from simcore.org.seat_models import SeatAuthority, SeatDecision
from simcore.org.seats import SeatSchema

type Draws = Callable[[], np.random.Generator]


class QualityTerms(Protocol):
    """The authority section's quality terms (TST 24.2)."""

    @property
    def base(self) -> float: ...
    @property
    def per_score(self) -> float: ...
    @property
    def min(self) -> float: ...
    @property
    def max(self) -> float: ...


def right_chance(score: float, terms: QualityTerms, bonus: float = 0.0) -> float:
    """P(the right rule) = clamp(base + per_score x s (+ bonus), min, max) (TST 24.2)."""
    return max(terms.min, min(terms.max, terms.base + terms.per_score * score + bonus))


class KindedAction(Protocol):
    """An action with a payload kind (TST ADR-0014)."""

    @property
    def kind(self) -> str: ...


@dataclass(frozen=True, slots=True)
class Applied[S, E, L]:
    """What an act did: the new state, ledger entries and log items."""

    state: S
    entries: tuple[E, ...] = ()
    log: tuple[L, ...] = ()


type AuthorisedHandler[S, A, E, L] = Callable[[S, A, Draws], Applied[S, E, L]]


class AuthorityKinds[S, A: KindedAction, E, L]:
    """The action kinds a seat holder may take, and their handlers; the game's one-off kinds
    are never registrable."""

    def __init__(self, one_off: frozenset[str] = frozenset()) -> None:
        self._one_off = one_off
        self._handlers: dict[str, AuthorisedHandler[S, A, E, L]] = {}

    @property
    def one_off(self) -> frozenset[str]:
        return self._one_off

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset(self._handlers)

    def register(self, kind: str, handler: AuthorisedHandler[S, A, E, L]) -> None:
        if kind in self._one_off:
            raise RegistryError(f"{kind!r} is a one-off: it cannot be within authority")
        if kind in self._handlers:
            raise RegistryError(f"authority kind {kind!r} is already registered")
        self._handlers[kind] = handler

    def apply(self, state: S, action: A, draws: Draws) -> Applied[S, E, L]:
        """One act under authority, at once, or a `SimError` and no change."""
        handler = self._handlers.get(action.kind)
        if action.kind in self._one_off or handler is None:
            raise OneOffError(f"{action.kind} is a one-off: it needs the player")
        return handler(state, action, draws)


def decision_payload(d: SeatDecision) -> dict[str, object]:
    """The decision-log payload of a holder's decision."""
    return {"source": "seat", **asdict(d)}


# --- The month --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ActingHolder[D: SeatSchema]:
    seat: D
    slot: int
    person_id: int
    authority: SeatAuthority


def holders_acting[D: SeatSchema](
    seats: Iterable[D],
    *,
    in_play: Callable[[D], bool],
    slots: Callable[[D], tuple[int, ...]],
    authority: Callable[[D, int], SeatAuthority | None],
    seated: Callable[[D, int], int | None],
) -> list[ActingHolder[D]]:
    """Every seat holder with an enabled grant, in seat-data then slot order."""
    out = []
    for seat in seats:
        if not seat.has_authority or not in_play(seat):
            continue
        for slot in slots(seat):
            a = authority(seat, slot)
            pid = seated(seat, slot)
            if a is not None and a.enabled and pid is not None:
                out.append(ActingHolder(seat, slot, pid, a))
    return out


@dataclass(slots=True)
class HolderMonth[S, A: KindedAction, E, L, D: SeatSchema]:
    """One holder's month: what its rule reads and acts through."""

    state: S
    turn: int
    entity_id: int
    seat: D
    slot: int
    person_id: int
    auth: SeatAuthority
    right: bool  # the quality draw: the rule takes the right option
    gen: np.random.Generator
    kinds: AuthorityKinds[S, A, E, L]
    entries: list[E] = field(default_factory=list)
    logs: list[L] = field(default_factory=list)
    decisions: list[SeatDecision] = field(default_factory=list)

    def rail(self, key: str) -> int:
        """A guardrail's value: the grant's, else the seat's default."""
        return self.auth.value(key, self.seat.guardrail(key).default)

    def act(self, action: A, text: str, mistake: bool = False) -> bool:
        try:
            out = self.kinds.apply(self.state, action, lambda: self.gen)
        except SimError:
            return False
        self.state = out.state
        self.entries += out.entries
        self.logs += out.log
        self.decisions.append(
            SeatDecision(
                turn=self.turn,
                entity_id=self.entity_id,
                seat=self.seat.key,
                slot=self.slot,
                person_id=self.person_id,
                action=action.kind,
                text=text,
                mistake=mistake,
            )
        )
        return True


type SeatRule[S, A: KindedAction, E, L, D: SeatSchema] = Callable[
    [HolderMonth[S, A, E, L, D]], None
]


@dataclass(frozen=True, slots=True)
class AuthorityRun[S, E, L]:
    """A month of seat acts: the new state, ledger entries, log and decisions."""

    state: S
    entries: tuple[E, ...] = ()
    log: tuple[L, ...] = ()
    decisions: tuple[SeatDecision, ...] = ()


class HolderEnergy[S](Protocol):
    """How the game reads and sets a person's energy (None: not tracked)."""

    def energy(self, state: S, person_id: int) -> int | None: ...
    def set_energy(self, state: S, person_id: int, energy: int | None) -> S: ...


def run_holders[S, A: KindedAction, E, L, D: SeatSchema](
    state: S,
    *,
    turn: int,
    entity_id: int,
    holders: Iterable[ActingHolder[D]],
    rules: Mapping[str, SeatRule[S, A, E, L, D]],
    kinds: AuthorityKinds[S, A, E, L],
    rng: RngFactory,
    stream: str,
    seat_position: Callable[[str], int],
    chance: Callable[[S, ActingHolder[D]], float],
    energy: HolderEnergy[S],
    energy_per_month: int,
) -> AuthorityRun[S, E, L]:
    """Each holder with a rule runs it (TST 24.1-24.2). `chance` is P(the right rule) from the
    holder's TRUE seat score (`right_chance`), read on the state as it stands at its turn."""
    entries: list[E] = []
    logs: list[L] = []
    decisions: list[SeatDecision] = []
    for h in holders:
        rule = rules.get(h.seat.key)
        if rule is None:
            continue
        gen = rng.stream(turn, stream, seat_position(h.seat.key), entity_id, h.slot)
        u = float(gen.random())
        right = u < chance(state, h)
        saved = energy.energy(state, h.person_id)
        state = energy.set_energy(state, h.person_id, energy_per_month)
        month: HolderMonth[S, A, E, L, D] = HolderMonth(
            state, turn, entity_id, h.seat, h.slot, h.person_id, h.authority, right, gen, kinds
        )
        rule(month)
        state = energy.set_energy(month.state, h.person_id, saved)
        entries += month.entries
        logs += month.logs
        decisions += month.decisions
    return AuthorityRun(state, tuple(entries), tuple(logs), tuple(decisions))
