"""Base and generic domain errors (SC-0001). Each has a stable `code` an API returns.

Taken from both games' `errors.py` (TST `3da2f5b`, PT `0329497`): the base class and the
errors the kernel itself raises. Games keep their own domain errors and subclass these.
"""

from __future__ import annotations

from typing import ClassVar


class SimError(Exception):
    """Base class for all domain errors."""

    code: ClassVar[str] = "sim_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UnbalancedEntryError(SimError):
    code = "unbalanced_entry"


class BookError(SimError):
    """An entry or bridge breaks the multi-book rules (SC-0004)."""

    code = "book_error"


class UnknownStreamError(SimError):
    code = "unknown_stream"


class StreamRegistrationError(SimError):
    """A game's stream table collides with the core table or itself (SC-0002)."""

    code = "stream_registration"


class InvalidMoneyError(SimError):
    code = "invalid_money"


class SaveTooNewError(SimError):
    """A save made by a newer build than this one (its revision is unknown here); it is left
    untouched (0.5; TST M57r-B, review 10 item 34)."""

    code = "save_too_new"


class InvalidDateError(SimError):
    code = "invalid_date"


class InvalidSeedError(SimError):
    code = "invalid_seed"


class NotFoundError(SimError):
    code = "not_found"


class InvalidDataError(SimError):
    code = "invalid_data"


class RegistryError(SimError):
    """A phase, sub-state, effect, KPI or data registration is invalid (SC-0003, SC-0005)."""

    code = "registry_error"


class PhaseOrderError(RegistryError):
    code = "phase_order"


class SubStateError(RegistryError):
    code = "sub_state"


class InvalidEffectError(SimError):
    code = "invalid_effect"


class InvalidCaseError(SimError):
    code = "invalid_case"


class InvalidMotionError(SimError):
    code = "invalid_motion"


class HiddenValueError(SimError):
    """A view or prompt would carry a value marked hidden (SC-0008)."""

    code = "hidden_value"


# --- People (0.2: lifted from PT with the same codes) ---------------------------------------


class InvalidPersonError(SimError):
    """A person was asked for with a role and level that do not fit."""

    code = "invalid_person"


class UnknownKnowledgeActionError(SimError):
    code = "unknown_knowledge_action"


class InvalidActionError(SimError):
    """An immediate action breaks a rule (TST ADR-0014)."""

    code = "invalid_action"


# --- Org, seats, authority and pitches (0.4: lifted from PT with the same codes) -----------


class OrgRuleError(SimError):
    """An org rule forbids the action (unit kinds, leaders, plans)."""

    code = "org_rule"


class OrgActionError(SimError):
    """An org action's fields are invalid."""

    code = "invalid_org_action"


class UnknownUnitError(NotFoundError):
    code = "unknown_unit"


class UnknownPlanError(NotFoundError):
    code = "unknown_plan"


class SeatRuleError(SimError):
    """A seat rule forbids the action (stage, eligibility, one seat each, guardrails)."""

    code = "seat_rule"


class UnknownSeatError(NotFoundError):
    code = "unknown_seat"


class UnknownPitchError(NotFoundError):
    code = "unknown_pitch"


class OneOffError(SimError):
    """The game's one-off decisions are always the player's, never within a seat's
    authority (TST 24.1)."""

    code = "one_off"


# --- Events (0.4: lifted from PT with the same codes) ---------------------------------------


class UnknownEventError(NotFoundError):
    code = "unknown_event"


class EventActionError(SimError):
    """An event cannot be answered that way (already answered, no such choice)."""

    code = "invalid_event_action"


class CriticalEventOpenError(SimError):
    """Continue is refused while a critical event waits for the player."""

    code = "critical_event_open"

    def __init__(self, message: str, event_id: int) -> None:
        super().__init__(message)
        self.event_id = event_id


# --- Hiring's actions (0.4: lifted from PT with the same codes) ------------------------------


class InsufficientEnergyError(SimError):
    code = "insufficient_energy"


class InterviewRequiredError(SimError):
    """An offer needs an interview first (TST ADR-0016)."""

    code = "interview_required"


class OfferExistsError(SimError):
    code = "offer_exists"


class UnknownPersonError(NotFoundError):
    code = "unknown_person"


class UnknownSearchError(NotFoundError):
    code = "unknown_search"


class UnknownCandidateError(NotFoundError):
    code = "unknown_candidate"


class UnknownOfferError(NotFoundError):
    code = "unknown_offer"
