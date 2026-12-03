"""Upserts on a hiring holder's tuples (new states; tuples stay sorted), and `HiringRecords`,
plain id lookups a consumer's own state class can inherit.

Lifted from PT `ptk/sim/state.py`'s `with_*` helpers and lookups (PT-M1b), unchanged in
behaviour: an upsert replaces the record with the same key, or adds it, and re-sorts; an
empty batch returns the state itself. A game whose state already has these lookups (PT's
memoised `GameState`) keeps its own.
"""

from __future__ import annotations

from collections.abc import Iterable

from simcore.hiring.context import HiringHolder, IdKind
from simcore.hiring.models import Candidate, Offer, PersonState, Search
from simcore.kernel.fastcopy import replace
from simcore.people.models import Employment, Person, RevealState


def with_employment[S: HiringHolder](state: S, employment: Employment) -> S:
    rest = [e for e in state.employments if e.id != employment.id]
    return replace(state, employments=tuple(sorted([*rest, employment], key=lambda e: e.id)))


def with_search[S: HiringHolder](state: S, search: Search) -> S:
    rest = [s for s in state.searches if s.id != search.id]
    return replace(state, searches=tuple(sorted([*rest, search], key=lambda s: s.id)))


def with_offer[S: HiringHolder](state: S, offer: Offer) -> S:
    rest = [o for o in state.offers if o.id != offer.id]
    return replace(state, offers=tuple(sorted([*rest, offer], key=lambda o: o.id)))


def with_candidates[S: HiringHolder](state: S, candidates: Iterable[Candidate]) -> S:
    new = {c.person_id: c for c in candidates}
    if not new:
        return state
    rest = [c for c in state.candidates if c.person_id not in new]
    merged = sorted([*rest, *new.values()], key=lambda c: c.person_id)
    return replace(state, candidates=tuple(merged))


def with_person_states[S: HiringHolder](state: S, states: Iterable[PersonState]) -> S:
    new = {ps.person_id: ps for ps in states}
    if not new:
        return state
    rest = [ps for ps in state.person_states if ps.person_id not in new]
    merged = sorted([*rest, *new.values()], key=lambda ps: ps.person_id)
    return replace(state, person_states=tuple(merged))


def with_reveals[S: HiringHolder](state: S, reveals: Iterable[RevealState]) -> S:
    new = {(r.observer_id, r.person_id): r for r in reveals}
    if not new:
        return state
    rest = [r for r in state.reveals if (r.observer_id, r.person_id) not in new]
    merged = sorted([*rest, *new.values()], key=lambda r: (r.observer_id, r.person_id))
    return replace(state, reveals=tuple(merged))


def with_people[S: HiringHolder](state: S, people: Iterable[Person]) -> S:
    new = {p.id: p for p in people}
    if not new:
        return state
    rest = [p for p in state.people if p.id not in new]
    return replace(state, people=tuple(sorted([*rest, *new.values()], key=lambda p: p.id)))


def without_people[S: HiringHolder](state: S, person_ids: Iterable[int]) -> S:
    """0.5: the state with these people gone, with their candidate records, person states and
    every reveal of them (by any observer). Employments, searches and offers are untouched:
    `retire_unhired` only names people who have none. An empty batch returns the state."""
    gone = frozenset(person_ids)
    if not gone:
        return state
    return replace(
        state,
        people=tuple(p for p in state.people if p.id not in gone),
        candidates=tuple(c for c in state.candidates if c.person_id not in gone),
        person_states=tuple(ps for ps in state.person_states if ps.person_id not in gone),
        reveals=tuple(r for r in state.reveals if r.person_id not in gone),
    )


class HiringRecords:
    """Linear id lookups over the holder's tuples (`HiringHolder`'s methods), for a frozen
    dataclass that declares the tuples as fields. Ids are max + 1 of each table."""

    __slots__ = ()

    people: tuple[Person, ...]
    employments: tuple[Employment, ...]
    reveals: tuple[RevealState, ...]
    searches: tuple[Search, ...]
    candidates: tuple[Candidate, ...]
    offers: tuple[Offer, ...]
    person_states: tuple[PersonState, ...]

    def person(self, person_id: int) -> Person:
        for p in self.people:
            if p.id == person_id:
                return p
        raise KeyError(f"no person {person_id}")

    def person_state(self, person_id: int) -> PersonState:
        found = next((ps for ps in self.person_states if ps.person_id == person_id), None)
        return PersonState(person_id=person_id) if found is None else found

    def reveal(self, observer_id: int, person_id: int, /) -> RevealState | None:
        return next(
            (r for r in self.reveals if r.observer_id == observer_id and r.person_id == person_id),
            None,
        )

    def candidate(self, person_id: int) -> Candidate | None:
        return next((c for c in self.candidates if c.person_id == person_id), None)

    def search(self, search_id: int) -> Search | None:
        return next((s for s in self.searches if s.id == search_id), None)

    def offer(self, offer_id: int) -> Offer | None:
        return next((o for o in self.offers if o.id == offer_id), None)

    def pending_offer_for(self, person_id: int) -> Offer | None:
        return next(
            (o for o in self.offers if o.candidate_id == person_id and o.status == "pending"),
            None,
        )

    def employment_of(self, person_id: int) -> Employment | None:
        return next(
            (e for e in self.employments if e.person_id == person_id and e.counts_as_staff), None
        )

    def staff(self, entity_id: int, /) -> tuple[Employment, ...]:
        return tuple(
            sorted(
                (e for e in self.employments if e.entity_id == entity_id and e.counts_as_staff),
                key=lambda e: e.person_id,
            )
        )

    def staff_ids(self, entity_id: int, /) -> tuple[int, ...]:
        return tuple(e.person_id for e in self.staff(entity_id))

    def next_id(self, kind: IdKind) -> int:
        ids: Iterable[int]
        if kind == "person":
            ids = (p.id for p in self.people)
        elif kind == "employment":
            ids = (e.id for e in self.employments)
        elif kind == "search":
            ids = (s.id for s in self.searches)
        else:
            ids = (o.id for o in self.offers)
        return max(ids, default=0) + 1
