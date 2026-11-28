"""Frozen hiring models: searches, candidates, offers, per-person state and pay policy.

Lifted from PT `ptk/sim/hiring/models.py` (itself ported from TST's), with general names: a
search, candidate or offer belongs to an entity; a channel is the game's string (PT: campus,
recruiter, job post, referral); a search may filter by tier and target a level; a candidate
carries their ask; an offer may start later (`start_turn`); ids are max + 1 of each table, so
records are never dropped from the state. Field order is part of every consumer's state
digest, so it never changes.

Records whose status changes stay in the state so persistence stores the new status.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

type SearchStatus = Literal["open", "closed"]
# signed: a hire who accepted and starts at the offer's start_turn.
type CandidateStatus = Literal["open", "signed", "hired", "declined", "expired"]
type OfferStatus = Literal["pending", "accepted", "declined", "withdrawn"]
type PolicyMode = Literal["match", "lag", "lead"]
type Channel = str  # the game's hiring channels


@dataclass(frozen=True, slots=True)
class Search:
    id: int
    entity_id: int
    role: str
    channel: Channel
    actor_id: int  # who opened it; their judgment scouts the batch
    opened_turn: int
    status: SearchStatus = "open"
    closed_turn: int | None = None
    level: str | None = None  # a search's target level; None = the channel's mix
    tiers: tuple[str, ...] = ()  # tier filter; () = any
    plan_id: int | None = None  # the hiring plan it serves


@dataclass(frozen=True, slots=True)
class Candidate:
    """A generated person available to one entity (the person lives in the state's people)."""

    person_id: int
    entity_id: int
    search_id: int
    channel: Channel
    ask_cents: int  # their salary expectation a year (shown exactly)
    created_turn: int  # turn whose generating phase made them
    expires_turn: int  # leave in that phase of this turn unless an offer is pending
    status: CandidateStatus = "open"
    resolved_turn: int | None = None
    interviewed_turn: int | None = None  # first interview by the entity (TST ADR-0016)


@dataclass(frozen=True, slots=True)
class Offer:
    id: int
    entity_id: int
    candidate_id: int  # person id
    actor_id: int
    salary_cents: int  # a year
    made_turn: int
    start_turn: int  # when the hire joins: the resolving turn, or a later intake
    status: OfferStatus = "pending"
    resolved_turn: int | None = None
    plan_id: int | None = None  # the hiring plan
    unit_id: int | None = None  # where the hire joins; None = the entity's root unit


@dataclass(frozen=True, slots=True)
class PersonState:
    """Per-month values for one person. None means not tracked for this person."""

    person_id: int
    energy: int | None = None  # the player's founder and delegates (TST 6, 13.10)
    morale: float | None = None  # everyone on the books but founders (TST 9)
    pro_bono_ytd_tenths: int = 0  # unpaid hours worked this calendar year (PT's pro bono)


@dataclass(frozen=True, slots=True)
class PayPolicy:
    """Pay against the market scale: match, lag or lead by `pct_bp` of the market (match =
    10000)."""

    mode: PolicyMode = "match"
    pct_bp: int = 10_000  # tunable-exempt: 100% of the market

    @staticmethod
    def of(mode: PolicyMode, pct_bp: int) -> PayPolicy:
        return PayPolicy(mode, 10_000 if mode == "match" else pct_bp)  # tunable-exempt: 100%
