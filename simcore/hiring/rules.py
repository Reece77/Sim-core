"""Hiring rules shared by actions, phases and previews (TST formulas.md 7; SC-0015).

Lifted from PT `ptk/sim/recruitment/rules.py` (PT-M19): the interests a role favours, an
offer's floor, and the offer dialog's hint from what the entity knows. The intake calendar
(PT's campus months) stays the game's (`IntakeRules`, `SearchRules.check_offer`).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from simcore.hiring.context import HiringHolder, RecruitingContext
from simcore.hiring.formulas import HintBand, hint_band, is_lowball, offer_score
from simcore.hiring.models import Candidate
from simcore.hiring.phases import offer_pitch
from simcore.people.models import Person
from simcore.people.reveal import revealed_range


def favoured_count(person: Person, weights: Mapping[str, float], weight_from: float) -> int:
    """How many of the person's interests their role favours (an interest weight of at least
    `weight_from`; an interest the role does not list weighs 1): offer fit and the
    interesting-work term."""
    return sum(1 for i in person.interests if weights.get(i, 1) >= weight_from)


def floor_cents(ask_cents: int, lowball_ratio: float) -> int:
    """Lowest salary that is not an automatic decline: ceil(ask x lowball_ratio)."""
    return math.ceil(Fraction(ask_cents) * Fraction(str(lowball_ratio)))


@dataclass(frozen=True, slots=True)
class OfferPreview:
    hint: HintBand
    ratio: float  # offered salary / ask
    floor_cents: int
    ask_cents: int


def offer_preview[S: HiringHolder, E, L](
    state: S,
    ctx: RecruitingContext[S, E, L],
    candidate: Candidate,
    salary_cents: int,
    actor_id: int | None = None,
) -> OfferPreview:
    """The hint, from what the entity knows (TST 7): R exactly; fit counts favoured interests
    only once interests are revealed; risk appetite at the midpoint of its displayed range;
    the entity's standing; the pitch of the offer maker (none without one). Nothing is drawn
    or saved."""
    person = state.person(candidate.person_id)
    ask = candidate.ask_cents
    # money-exact: ratio
    ratio = salary_cents / ask if ask else 0.0
    reveal = state.reveal(candidate.entity_id, person.id)
    if reveal is None:  # every candidate gets a knowledge record when generated
        raise RuntimeError(f"entity {candidate.entity_id} has no knowledge of {person.id}")
    fit = 0 if reveal.profile_revealed_turn is None else ctx.favoured_interests(person)
    lo, hi = revealed_range(person, reveal, ctx.keys.risk_appetite)
    score = offer_score(
        ratio=ratio,
        matching_interests=fit,
        risk_appetite=(lo + hi) / 2,
        offer=ctx.hiring.offer,
        prestige=ctx.standing(
            state, candidate.entity_id, person.role, ctx.is_intake(candidate.channel)
        ),
        pitch=0.0 if actor_id is None else offer_pitch(state, ctx, actor_id),
    )
    hint: HintBand = "unlikely" if is_lowball(ratio, ctx.hiring) else hint_band(score, ctx.hiring)
    return OfferPreview(
        hint=hint,
        ratio=ratio,
        floor_cents=floor_cents(ask, ctx.hiring.lowball_ratio),
        ask_cents=ask,
    )
