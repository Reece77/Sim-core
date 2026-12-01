"""0.4's recruiting-context provider (SC-0015) for the three fixture consumers: each game's
own state class (sim-core's hiring tuples plus its own fields), its own channels, intake and
accounts, built from plain dataclasses as a game's own models would be.

- `pt_like`: an intake channel "campus" (pools in April, a trial in May-July, a start four
  months after signing), a placement fee on "recruiter", tiered candidates;
- `tst_like`: no intake; "job_post" and "referral" laterals; a sociability bonus;
- `plaza_like`: an intake channel "street" drawn in groups by area, and an extra morale term.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

import numpy as np

from simcore.hiring.context import (
    CostLine,
    HiringAccounts,
    HiringKeys,
    HiringText,
    IntakeGroup,
    PayrollTally,
    Posting,
    SearchRequest,
)
from simcore.hiring.models import Candidate, Offer, PayPolicy, PersonState, Search
from simcore.hiring.records import HiringRecords
from simcore.hiring.rules import favoured_count
from simcore.kernel.calendar import YearMonth, turn_to_ym
from simcore.kernel.errors import InvalidActionError
from simcore.kernel.ledger import LedgerBalances, LedgerEntry, LedgerLine
from simcore.kernel.log import LogItem, ParamValue, inbox_item
from simcore.kernel.money import Cents, pct_of
from simcore.people.config import Span
from simcore.people.generator import TierRule, generate_person
from simcore.people.models import Employment, Person, RevealState, WorkMonth
from tests.consumers.people_fixtures import PLAZA_LIKE, PT_LIKE, TST_LIKE, Config, Data, Shape

START: YearMonth = (2010, 1)
TIERS = TierRule(
    weights={"top": 1.0, "mid": 2.0}, shift=lambda k: (8.0, 4.0) if k == "top" else (0.0, 0.0)
)


@dataclass(frozen=True, slots=True)
class HiringState(HiringRecords):
    """A consumer's own state: sim-core's tuples, a turn, and its own fields."""

    turn: int
    people: tuple[Person, ...] = ()
    employments: tuple[Employment, ...] = ()
    reveals: tuple[RevealState, ...] = ()
    searches: tuple[Search, ...] = ()
    candidates: tuple[Candidate, ...] = ()
    offers: tuple[Offer, ...] = ()
    person_states: tuple[PersonState, ...] = ()
    policy: PayPolicy = PayPolicy()
    notes: tuple[str, ...] = ()  # the game's own record of where searches hire


@dataclass(frozen=True)
class Band:
    lo: float
    hi: float


@dataclass(frozen=True)
class OfferTerms:
    w_salary: float = 6.0
    w_fit: float = 0.4
    w_risk: float = 1.0
    k: float = 1.5
    threshold: float = 0.5


@dataclass(frozen=True)
class AskTerms:
    tier_bp: Mapping[str, int] = field(default_factory=lambda: {"top": 12_000, "mid": 10_000})
    noise_sd: float = 0.1
    round_to_cents: int = 1_000_00


@dataclass(frozen=True)
class Hiring:
    lowball_ratio: float = 0.85
    hint_bands: Band = Band(-0.5, 1.0)
    pitch_per_recruiting: float = 0.05
    offer: OfferTerms = OfferTerms()
    ask: AskTerms = AskTerms()
    candidate_shelf_turns: int = 2


@dataclass(frozen=True)
class Morale:
    target_base: float = 60
    rate: float = 0.2
    noise_scale: float = 3
    pay_slope: float = 60
    pay_min: float = -20
    pay_max: float = 15
    interest_per_match: float = 2
    hours_over_from: float = 1.1
    hours_over_slope: float = -10
    hours_idle_below: float = 0.6
    hours_idle: float = -5
    prospects_levels: tuple[str, ...] = ("partner", "lieutenant")
    prospects_no_sponsor: float = -5
    prospects_sponsor: float = 5
    bonus_slope: float = 40
    bonus_min: float = -15
    bonus_max: float = 10
    start: float = 65
    new_hire: float = 70
    layoff_penalty: float = -4


@dataclass(frozen=True)
class Resign:
    base_bp: float = 120
    morale_floor: float = 50
    morale_divisor: float = 20
    loyalty_divisor: float = 10
    job_hopper_mult: float = 2
    burnout_mult: float = 2
    lifer_loyalty_floor: float = 16
    cap_bp: float = 2500
    lateral_market_pull: float = 1.0


@dataclass(frozen=True)
class Channel:
    size: Span
    knowledge: tuple[str, ...] = ()
    sociability_threshold: float | None = None
    sociability_bonus: int = 0


# The fixtures' people have no recruiting, risk or sociability attributes: map hiring's keys
# onto theirs (a game picks its own).
KEYS = HiringKeys(
    recruiting="leadership",
    risk_appetite="ambition",
    sociability="professionalism",
    job_hopper="leaker",
    lifer="grinder",
)
ACCOUNTS = HiringAccounts(cash="1000_cash", fees="6200_fees", bonuses="5010_bonuses")
SALARY = "5000_salaries"


@dataclass(frozen=True, slots=True)
class Game:
    """What differs between the three consumers."""

    shape: Shape
    channels: Mapping[str, Channel]
    intake: str | None  # the intake channel, if any
    fee_channel: str | None  # the channel that charges a placement fee
    pay: Mapping[str, int]  # market pay a year by level
    extra_term: float = 0.0  # an extra morale term (plaza_like's)
    group_by_area: bool = False  # intake groups keyed by area (plaza_like)


GAMES = {
    "pt_like": Game(
        PT_LIKE,
        {
            "recruiter": Channel(Span(lo=2, hi=4), ("interview",)),
            "job_post": Channel(Span(lo=3, hi=5), ("job_post_screen",)),
            "campus": Channel(Span(lo=0, hi=0)),
        },
        intake="campus",
        fee_channel="recruiter",
        pay={"associate_1": 160_000_00, "associate_2": 170_000_00, "partner": 500_000_00},
    ),
    "tst_like": Game(
        TST_LIKE,
        {
            "job_post": Channel(Span(lo=3, hi=5), ("job_post_screen",)),
            "referral": Channel(Span(lo=1, hi=2), ("network_intro",), 8.0, 1),
        },
        intake=None,
        fee_channel=None,
        pay={"ic": 120_000_00},
    ),
    "plaza_like": Game(
        PLAZA_LIKE,
        {
            "word_of_mouth": Channel(Span(lo=1, hi=3), ("network_intro",)),
            "street": Channel(Span(lo=0, hi=0)),
        },
        intake="street",
        fee_channel=None,
        pay={"runner": 30_000_00, "lieutenant": 90_000_00},
        extra_term=1.5,
        group_by_area=True,
    ),
}


class FixtureRecruiting:
    """One consumer's `RecruitingContext[HiringState, LedgerEntry, LogItem]`."""

    keys = KEYS
    text = HiringText()
    accounts = ACCOUNTS
    hiring = Hiring()
    morale = Morale()
    resign = Resign()
    tag_reveal_bp_per_month = 3000.0
    tag_reveal_bp_on_check = 5000.0
    bonus_month = 12
    severance_months = 2
    pay_policy_limits = (8000, 12_000)
    energy_per_month = 10

    def __init__(self, game: Game) -> None:
        self.game = game
        self.config: Config = game.shape.config
        self.data: Data = game.shape.data
        self.intake_level = game.shape.levels[0]
        self.intake_knowledge: tuple[str, ...] = ("interview",)

    # Books
    def entry(
        self, turn: int, entity_id: int, memo: str, postings: tuple[Posting, ...]
    ) -> LedgerEntry:
        lines = tuple(
            LedgerLine(p.account, p.amount, dims=() if p.place is None else (("place", p.place),))
            for p in postings
        )
        return LedgerEntry(turn, entity_id, memo, lines)

    def inbox(
        self,
        turn: int,
        entity_id: int,
        template: str,
        link_kind: str | None,
        link_id: int | None,
        params: Mapping[str, ParamValue],
    ) -> LogItem:
        return inbox_item(turn, entity_id, template, link_kind=link_kind, link_id=link_id, **params)

    # PayRules
    def start(self, state: HiringState) -> YearMonth:
        return START

    def entities(self, state: HiringState) -> Sequence[int]:
        return (1,)

    def pay_policy(self, state: HiringState, entity_id: int) -> PayPolicy:
        return state.policy

    def with_pay_policy(self, state: HiringState, entity_id: int, policy: PayPolicy) -> HiringState:
        return replace(state, policy=policy)

    def market_pay(self, state: HiringState, entity_id: int, person: Person) -> Cents:
        return self.game.pay[person.level]

    def scale_pay(self, state: HiringState, entity_id: int, person: Person) -> Cents | None:
        return pct_of(self.game.pay[person.level], state.policy.pct_bp)

    def starting_salary(self, state: HiringState, entity_id: int, person: Person) -> Cents:
        return self.game.pay[person.level]

    def intake_salary(self, state: HiringState, entity_id: int, person: Person) -> Cents:
        return pct_of(self.game.pay[person.level], state.policy.pct_bp)

    def market_bonus(
        self, state: HiringState, entity_id: int, person: Person, year: int, salary_cents: Cents
    ) -> Cents:
        return pct_of(salary_cents, 1000)

    def bonus_follows_policy(self, person: Person) -> bool:
        return True

    def salary_account(self, person: Person) -> str | None:
        return SALARY

    def benefits(self, monthly_cents: Cents) -> Cents:
        return pct_of(monthly_cents, 2000)

    def payroll_places(self, state: HiringState, entity_id: int) -> tuple[int | None, ...]:
        return (None,)

    def place_of(self, state: HiringState, entity_id: int, person: Person) -> int:
        return 0

    def cost_lines(
        self, state: HiringState, entity_id: int, place: int | None, tally: PayrollTally
    ) -> tuple[CostLine, ...]:
        return (
            CostLine("Salaries", SALARY, tally.salary(SALARY)),
            CostLine("Benefits", "5200_benefits", tally.benefits),
            CostLine("Rent", "6000_rent", tally.heads * 1_000_00),
        )

    def placement_fee(
        self, state: HiringState, candidate: Candidate, person: Person, salary: Cents
    ) -> Cents:
        return pct_of(salary, 2000) if candidate.channel == self.game.fee_channel else 0

    # MoraleRules
    def favoured_interests(self, person: Person) -> int:
        return favoured_count(person, self.data.role(person.role).interest_weights, 1.0)

    def hours_target(self, person: Person) -> int:
        return 1800

    def has_sponsor(self, state: HiringState, person_id: int) -> bool:
        return person_id % 2 == 0

    def extra_morale_terms(
        self, state: HiringState, employment: Employment, person: Person, work: WorkMonth | None
    ) -> Sequence[float]:
        return (self.game.extra_term,) if self.game.extra_term else ()

    def morale_factor(self, state: HiringState, person_id: int) -> float:
        return 1.0

    def market_pull(self, state: HiringState) -> float:
        return 1.2

    def resign_factor(self, state: HiringState, entity_id: int) -> float:
        return 1.0

    def month_mult(self, level: str, month: int) -> float:
        return 1.5 if month == 1 else 1.0

    def resigns(self, person: Person) -> bool:
        return True

    # SearchRules
    def channel_terms(self, channel: str) -> Channel:
        return self.game.channels[channel]

    def closes_after_batch(self, channel: str) -> bool:
        return channel != "job_post"

    def level_mix(self, role: str) -> Mapping[str, float]:
        return dict.fromkeys(self.game.shape.levels, 1.0)

    def tier_weights(self, role: str, tiers: tuple[str, ...]) -> Mapping[str, float] | None:
        return dict.fromkeys(tiers, 1.0) if self.game.shape.tiered else None

    def new_person(
        self,
        state: HiringState,
        gen: np.random.Generator,
        search: Search,
        level: str,
        person_id: int,
        tier: str | None,
        intake: bool,
    ) -> Person:
        shape = self.game.shape
        areas = self.data.area_keys
        return generate_person(
            gen,
            self.data,
            self.config,
            state.turn,
            self.data.role(search.role),
            level,
            person_id=person_id,
            city="c",
            name_pool="pool",
            home_area=areas[0] if areas else None,
            tiers=TIERS if shape.tiered else None,
            tier=tier,
            portable=level in shape.portable_levels,
        )

    def standing(self, state: HiringState, entity_id: int, role: str | None, intake: bool) -> float:
        return 0.25 if intake else 0.0

    def pitch_bonus(self, state: HiringState, entity_id: int) -> float:
        return 0.1

    def check_search(
        self, state: HiringState, entity_id: int, request: SearchRequest, balances: LedgerBalances
    ) -> None:
        if request.channel not in self.game.channels:
            raise InvalidActionError(f"unknown channel {request.channel!r}")

    def on_search_opened(
        self, state: HiringState, entity_id: int, search: Search, request: SearchRequest
    ) -> HiringState:
        if request.place is None:
            return state
        return replace(state, notes=(*state.notes, f"{search.id}:{request.place}"))

    def check_offer(self, state: HiringState, candidate: Candidate) -> None:
        if self.is_intake(candidate.channel) and state.turn != candidate.expires_turn:
            raise InvalidActionError("intake offers go out in the offer month")

    def check_lay_off(self, state: HiringState, person: Person) -> None:
        return None

    def energy_cost(self, key: str) -> int:
        return 1

    def role_label(self, role: str) -> str:
        return role.title()

    def level_label(self, level: str) -> str:
        return level.replace("_", " ")

    def channel_label(self, channel: str) -> str:
        return channel.replace("_", " ")

    # IntakeRules
    def is_intake(self, channel: str) -> bool:
        return channel == self.game.intake

    def intake_start_turn(self, state: HiringState) -> int:
        return state.turn + 4

    def intake_pool_open(self, state: HiringState) -> bool:
        return turn_to_ym(state.turn, START)[1] == 4

    def intake_groups(self, state: HiringState, search: Search) -> Sequence[IntakeGroup]:
        year = turn_to_ym(state.turn, START)[0]
        if self.game.group_by_area:
            return tuple(
                IntakeGroup((year, i, search.id), None, 2)
                for i, _ in enumerate(self.data.area_keys)
            )
        tiers = ("top", "mid") if self.game.shape.tiered else (None,)
        return tuple(IntakeGroup((year, i, search.id), t, 2) for i, t in enumerate(tiers))

    def intake_expires(self, state: HiringState) -> int:
        return state.turn + 4

    def intake_adjuster(
        self, state: HiringState, search: Search
    ) -> Callable[[Person], Person] | None:
        return None

    def trial_month(self, state: HiringState) -> bool:
        return 5 <= turn_to_ym(state.turn, START)[1] <= 7


def context(game: str) -> FixtureRecruiting:
    return FixtureRecruiting(GAMES[game])


__all__ = ["GAMES", "HiringState", "context"]
