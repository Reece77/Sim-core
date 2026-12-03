"""The recruiting-context provider (SC-0015; 0.4): what hiring's phases and actions read of a
game, so the core holds no game's pay scales, places, markets or calendar.

Lifted with PT's `ptk/sim/recruitment/` (PT-M19, SC-2c). The phases reach a game's state
only through two things:

- the **holder** (`HiringHolder`): the state's sim-core tuples (people, employments, reveals,
  searches, candidates, offers, per-person states) and its id lookups, which a game's own
  state class already has (PT's `GameState`; `HiringRecords` gives a consumer plain ones);
- the **context** (`RecruitingContext`): the game's rules, in a few groups of methods, each
  given the state so a game can read anything it holds:
  - `PayRules`: market pay for a person where they work, the entity's scale and starting
    pay, the year-end market bonus, the pay policy (read and set), salary accounts, benefits,
    the places that post payroll, a place's cost lines (rent, overheads, the trial programme's
    pay are the game's), the placement fee of a hire;
  - `MoraleRules`: interests a person's role favours, hours targets (and, optionally, which
    hours count: `WorkedHoursRule`, 0.5), sponsors, extra morale
    terms (PT: the manager and pro bono terms) added one by one after the core's four, a
    person's morale factor (PT: event modifiers), the month's market pull on resignations,
    the entity's resignation factor, bonus timing, who resigns at all;
  - `SearchRules`: a channel's batch terms, whether it closes after a batch, the level mix
    and tier weights a search draws from, the game's person generator, the entity's standing
    and the actor's extra pitch in offer scores, the open-search and offer checks (and the
    hook that records where a search hires), lay-off checks, pay-policy limits, energy costs;
  - `IntakeRules`: the game's yearly intake (PT's campus): which channels are intakes, when
    their pools are drawn, by which keyed groups, when signed hires start, the trial months
    a candidate is scouted in;
  - `HiringBooks`: the game's own entry and inbox constructors (`entry`, `inbox`), so values stay
    the game's types (PT's `LedgerEntry` subclass, PT's `LogItem`).

Stream names are never the core's: every phase takes the name of each stream it draws on as
a parameter (SC-0002 rule 4), and PT passes its own (`hiring`, `morale`, `resign`, `tags`,
`campus`, `people_gen`) to reproduce its draws bit for bit.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

import numpy as np

from simcore.hiring.formulas import HiringTerms, MoraleTerms, OfferTerms, ResignTerms
from simcore.hiring.models import Candidate, Offer, PayPolicy, PersonState, Search
from simcore.kernel.calendar import YearMonth
from simcore.kernel.ledger import AccountCode, LedgerBalances
from simcore.kernel.log import ParamValue
from simcore.kernel.money import Cents
from simcore.people.config import PeopleConfig, PeopleData
from simcore.people.models import Employment, Person, RevealState, WorkMonth

type IdKind = Literal["person", "employment", "search", "offer"]


# --- The state ------------------------------------------------------------------------------


class HiringHolder(Protocol):
    """A game state holding sim-core's people and hiring tuples (each sorted as documented:
    people, employments, searches, offers by id; candidates and person states by person id;
    reveals by (observer, person)), with its id lookups."""

    @property
    def turn(self) -> int: ...
    @property
    def people(self) -> tuple[Person, ...]: ...
    @property
    def employments(self) -> tuple[Employment, ...]: ...
    @property
    def reveals(self) -> tuple[RevealState, ...]: ...
    @property
    def searches(self) -> tuple[Search, ...]: ...
    @property
    def candidates(self) -> tuple[Candidate, ...]: ...
    @property
    def offers(self) -> tuple[Offer, ...]: ...
    @property
    def person_states(self) -> tuple[PersonState, ...]: ...

    def person(self, person_id: int) -> Person: ...
    def person_state(self, person_id: int) -> PersonState: ...
    def reveal(self, observer_id: int, person_id: int, /) -> RevealState | None: ...
    def candidate(self, person_id: int) -> Candidate | None: ...
    def search(self, search_id: int) -> Search | None: ...
    def offer(self, offer_id: int) -> Offer | None: ...
    def pending_offer_for(self, person_id: int) -> Offer | None: ...
    def employment_of(self, person_id: int) -> Employment | None: ...
    def staff(self, entity_id: int, /) -> tuple[Employment, ...]: ...
    def staff_ids(self, entity_id: int, /) -> tuple[int, ...]: ...
    def next_id(self, kind: IdKind) -> int: ...


# --- Balance terms the core reads (a game's own models satisfy them) -------------------------


class AskTerms(Protocol):
    @property
    def tier_bp(self) -> Mapping[str, int]: ...  # a tier's share of the market ask
    @property
    def noise_sd(self) -> float: ...
    @property
    def round_to_cents(self) -> int: ...


class RecruitingTerms(HiringTerms, Protocol):
    @property
    def offer(self) -> OfferTerms: ...
    @property
    def ask(self) -> AskTerms: ...
    @property
    def candidate_shelf_turns(self) -> int: ...


class MoraleSettings(MoraleTerms, Protocol):
    @property
    def start(self) -> float: ...  # a new game's morale
    @property
    def new_hire(self) -> float: ...
    @property
    def layoff_penalty(self) -> float: ...  # added to everyone else's morale at a lay-off


class SizeBand(Protocol):
    @property
    def lo(self) -> float: ...
    @property
    def hi(self) -> float: ...


class ChannelTerms(Protocol):
    """One hiring channel's batch: its size, the actor's sociability bonus, and the knowledge
    actions every candidate of the batch starts with."""

    @property
    def size(self) -> SizeBand: ...
    @property
    def sociability_threshold(self) -> float | None: ...
    @property
    def sociability_bonus(self) -> int: ...
    @property
    def knowledge(self) -> Sequence[str]: ...


# --- Plain values the core and a game exchange ----------------------------------------------


@dataclass(frozen=True, slots=True)
class Posting:
    """One ledger line as the core asks for it: the game's `entry` builds its own line type.
    `place` is a reporting place (PT: an office); None posts without one."""

    account: AccountCode
    amount: Cents
    place: int | None = None


@dataclass(frozen=True, slots=True)
class CostLine:
    """One line of an entity's monthly costs (shown as a projection, posted in one entry)."""

    label: str
    account: AccountCode
    amount: Cents


@dataclass(frozen=True, slots=True)
class PayrollTally:
    """One place's people on an entity's books this month: heads (by person id), monthly
    salaries by account in first-seen order, and benefits (rounded per person)."""

    heads: int
    people: tuple[Person, ...]
    salaries: tuple[tuple[AccountCode, Cents], ...]
    benefits: Cents

    def salary(self, account: AccountCode) -> Cents:
        return next((amount for a, amount in self.salaries if a == account), 0)


@dataclass(frozen=True, slots=True)
class IntakeGroup:
    """One keyed group of an intake pool: its stream key, the tier it draws from (None: any),
    and how many people it draws."""

    key: tuple[int, ...]
    tier: str | None
    count: int


@dataclass(frozen=True, slots=True)
class SearchRequest:
    """An open-search request as the core reads it: `place` is where the hire would work
    (PT: a city; None: the entity's home).

    `actor_id` (0.5) is the person opening the search. The caller may leave it None:
    `open_search` sets it to its `actor_id` before `SearchRules.check_search` and
    `on_search_opened` read the request, so a game's check can look at the sponsor (PL-M1b's
    report). A request naming a different actor is refused."""

    role: str
    channel: str
    level: str | None = None
    tiers: tuple[str, ...] = ()
    plan_id: int | None = None
    place: str | None = None
    actor_id: int | None = None


@dataclass(frozen=True, slots=True)
class HiringKeys:
    """Which of the game's attributes, tags and knowledge actions hiring reads (TST's and PT's
    names by default)."""

    recruiting: str = "recruiting"  # skill: the offer maker's pitch
    scouting: str = "judgment_of_talent"  # skill: a scout's judgment
    risk_appetite: str = "risk_appetite"  # personality: an offer's risk term
    temperament: str = "temperament"  # personality: morale noise
    loyalty: str = "loyalty"  # personality: resignation
    sociability: str = "sociability"  # personality: a referral batch's bonus
    job_hopper: str = "job_hopper"  # tag: doubles resignation
    lifer: str = "lifer"  # tag: a loyalty floor
    scouting_month: str = "scouting_month"  # knowledge action: a month of scouting


@dataclass(frozen=True, slots=True)
class HiringText:
    """Inbox template keys, entry memos and rule messages, in the game's words. Templates are
    the game's inbox keys; `entity` names the acting entity in messages."""

    entity: str = "entity"
    employee_left: str = "employee_left"
    offer_declined: str = "offer_declined"
    offer_accepted: str = "offer_accepted"
    intake_accepted: str = "intake_offer_accepted"
    intake_started: str = "intake_started"
    intake_pool: str = "intake_pool"
    candidates_arrived: str = "candidates_arrived"
    bonuses_paid: str = "bonuses_paid"
    resigned: str = "resigned"  # inbox template of a resignation
    # 0.5: the end reason a resignation writes on the employment (`Employment.end_reason`), in
    # the game's words (PL: "deserted"); PT's "resigned" by default.
    resign_reason: str = "resigned"
    tag_revealed: str = "tag_revealed"
    laid_off: str = "laid_off"
    fee_memo: str = "Placement fee: {name}"
    costs_memo: str = "Monthly costs: {labels}"
    bonuses_memo: str = "Year-end bonuses ({count})"
    severance_memo: str = "Severance: {name}"
    founder_lay_off: str = "a founder or the actor cannot be laid off"


@dataclass(frozen=True, slots=True)
class HiringAccounts:
    """The game's chart: where cash leaves, where fees and bonuses land."""

    cash: AccountCode
    fees: AccountCode  # placement fees
    bonuses: AccountCode  # year-end bonuses


# --- The context ----------------------------------------------------------------------------


class HiringBooks[E, L](Protocol):
    """The game's own entry and inbox constructors."""

    def entry(self, turn: int, entity_id: int, memo: str, postings: tuple[Posting, ...]) -> E: ...

    def inbox(
        self,
        turn: int,
        entity_id: int,
        template: str,
        link_kind: str | None,
        link_id: int | None,
        params: Mapping[str, ParamValue],
    ) -> L: ...


class PayRules[S](Protocol):
    def start(self, state: S) -> YearMonth: ...  # the save's turn 0
    def entities(self, state: S) -> Sequence[int]: ...  # entities that run payroll, in order
    def pay_policy(self, state: S, entity_id: int) -> PayPolicy: ...
    def with_pay_policy(self, state: S, entity_id: int, policy: PayPolicy) -> S: ...
    def market_pay(self, state: S, entity_id: int, person: Person) -> Cents: ...
    def scale_pay(self, state: S, entity_id: int, person: Person) -> Cents | None: ...
    def starting_salary(self, state: S, entity_id: int, person: Person) -> Cents: ...
    def intake_salary(self, state: S, entity_id: int, person: Person) -> Cents: ...
    def market_bonus(
        self, state: S, entity_id: int, person: Person, year: int, salary_cents: Cents
    ) -> Cents: ...
    def bonus_follows_policy(self, person: Person) -> bool: ...
    def salary_account(self, person: Person) -> AccountCode | None: ...
    def benefits(self, monthly_cents: Cents) -> Cents: ...
    def payroll_places(self, state: S, entity_id: int) -> tuple[int | None, ...]: ...
    def place_of(self, state: S, entity_id: int, person: Person) -> int: ...
    def cost_lines(
        self, state: S, entity_id: int, place: int | None, tally: PayrollTally
    ) -> tuple[CostLine, ...]: ...
    def placement_fee(
        self, state: S, candidate: Candidate, person: Person, salary: Cents
    ) -> Cents: ...

    @property
    def bonus_month(self) -> int: ...
    @property
    def severance_months(self) -> int: ...
    @property
    def pay_policy_limits(self) -> tuple[int, int]: ...  # (lag's min bp, lead's max bp)


class MoraleRules[S](Protocol):
    def favoured_interests(self, person: Person) -> int: ...
    def hours_target(self, person: Person) -> int: ...  # hours a year; 0: no target
    def has_sponsor(self, state: S, person_id: int) -> bool: ...
    def extra_morale_terms(
        self, state: S, employment: Employment, person: Person, work: WorkMonth | None
    ) -> Sequence[float]: ...
    def morale_factor(self, state: S, person_id: int) -> float: ...
    def market_pull(self, state: S) -> float: ...
    def resign_factor(self, state: S, entity_id: int) -> float: ...
    def month_mult(self, level: str, month: int) -> float: ...
    def resigns(self, person: Person) -> bool: ...


class SearchRules[S](Protocol):
    def channel_terms(self, channel: str) -> ChannelTerms: ...
    def closes_after_batch(self, channel: str) -> bool: ...
    def level_mix(self, role: str) -> Mapping[str, float]: ...
    def tier_weights(self, role: str, tiers: tuple[str, ...]) -> Mapping[str, float] | None: ...
    def new_person(
        self,
        state: S,
        gen: np.random.Generator,
        search: Search,
        level: str,
        person_id: int,
        tier: str | None,
        intake: bool,
    ) -> Person: ...
    def standing(self, state: S, entity_id: int, role: str | None, intake: bool) -> float: ...
    def pitch_bonus(self, state: S, entity_id: int) -> float: ...
    def check_search(
        self, state: S, entity_id: int, request: SearchRequest, balances: LedgerBalances
    ) -> None: ...
    def on_search_opened(
        self, state: S, entity_id: int, search: Search, request: SearchRequest
    ) -> S: ...
    def check_offer(self, state: S, candidate: Candidate) -> None: ...
    def check_lay_off(self, state: S, person: Person) -> None: ...
    def energy_cost(self, key: str) -> int: ...
    def role_label(self, role: str) -> str: ...
    def level_label(self, level: str) -> str: ...
    def channel_label(self, channel: str) -> str: ...

    @property
    def energy_per_month(self) -> int: ...  # 0 (0.5): the game tracks no energy


class IntakeRules[S](Protocol):
    def is_intake(self, channel: str) -> bool: ...
    def intake_start_turn(self, state: S) -> int: ...  # when this turn's signed hires start
    def intake_pool_open(self, state: S) -> bool: ...
    def intake_groups(self, state: S, search: Search) -> Sequence[IntakeGroup]: ...
    def intake_expires(self, state: S) -> int: ...  # the pool's last turn (its offer month)
    def intake_adjuster(self, state: S, search: Search) -> Callable[[Person], Person] | None: ...
    def trial_month(self, state: S) -> bool: ...  # the pool is scouted this month

    @property
    def intake_level(self) -> str: ...
    @property
    def intake_knowledge(self) -> Sequence[str]: ...


@runtime_checkable
class WorkedHoursRule(Protocol):
    """Optional (0.5): which of a month's hours count toward morale's hours term. A context
    that also has this method decides; one without it keeps the default
    (`simcore.hiring.phases.area_worked_tenths`: area hours, less unpaid hours the entity does
    not credit, PT's billable reading). PL-M3a's interface report, note 1."""

    def worked_tenths(self, work: WorkMonth) -> int: ...


class RecruitingContext[S, E, L](
    PayRules[S], MoraleRules[S], SearchRules[S], IntakeRules[S], HiringBooks[E, L], Protocol
):
    """Everything hiring's phases and actions read of a game (SC-0015)."""

    @property
    def config(self) -> PeopleConfig: ...
    @property
    def data(self) -> PeopleData: ...
    @property
    def hiring(self) -> RecruitingTerms: ...
    @property
    def morale(self) -> MoraleSettings: ...
    @property
    def resign(self) -> ResignTerms: ...
    @property
    def tag_reveal_bp_per_month(self) -> float: ...
    @property
    def tag_reveal_bp_on_check(self) -> float: ...
    @property
    def keys(self) -> HiringKeys: ...
    @property
    def text(self) -> HiringText: ...
    @property
    def accounts(self) -> HiringAccounts: ...
