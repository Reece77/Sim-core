"""0.2's hiring models and formulas, exercised with each fixture consumer's own channels and
terms: offers are scored and accepted with a probability in (0, 1), morale stays in 0-100,
resignation chances stay within their cap, and the models carry each game's channel."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.hiring.formulas import (
    ROLL_RANGE,
    acceptance_probability,
    hint_band,
    is_lowball,
    morale_noise_sd,
    morale_step,
    morale_target,
    offer_score,
    pay_term,
    resignation_bp,
    roll_succeeds,
)
from simcore.hiring.models import Candidate, Offer, PayPolicy, PersonState, Search
from simcore.kernel.rng import RngFactory, StreamTable


@dataclass(frozen=True)
class Band:
    lo: float
    hi: float


@dataclass(frozen=True)
class Offer_:
    w_salary: float = 6.0
    w_fit: float = 0.4
    w_risk: float = 1.0
    k: float = 1.5
    threshold: float = 0.5


@dataclass(frozen=True)
class Hiring:
    lowball_ratio: float = 0.85
    hint_bands: Band = Band(-0.5, 1.0)
    pitch_per_recruiting: float = 0.05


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
    prospects_levels: tuple[str, ...] = ("senior",)
    prospects_no_sponsor: float = -5
    prospects_sponsor: float = 5
    bonus_slope: float = 40
    bonus_min: float = -15
    bonus_max: float = 10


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


CHANNELS = {"pt_like": "campus", "tst_like": "job_post", "plaza_like": "street"}


@pytest.mark.parametrize(("game", "channel"), sorted(CHANNELS.items()))
def test_each_consumer_runs_an_offer_with_its_own_channel(game: str, channel: str) -> None:
    rng = RngFactory(11, StreamTable.build({}))
    search = Search(id=1, entity_id=1, role="r", channel=channel, actor_id=2, opened_turn=0)
    cand = Candidate(person_id=9, entity_id=1, search_id=search.id, channel=channel,
                     ask_cents=10_000_00, created_turn=0, expires_turn=3)  # fmt: skip
    offer = Offer(id=1, entity_id=1, candidate_id=cand.person_id, actor_id=2,
                  salary_cents=11_000_00, made_turn=1, start_turn=1)  # fmt: skip
    ratio = offer.salary_cents / cand.ask_cents
    score = offer_score(ratio=ratio, matching_interests=1, risk_appetite=12, offer=Offer_())
    p = acceptance_probability(score, Offer_())
    roll = int(rng.stream(1, "hiring", offer.id).integers(0, ROLL_RANGE))
    accepted = roll_succeeds(roll, p * ROLL_RANGE)
    assert 0 < p < 1 and not is_lowball(ratio, Hiring())
    assert accepted == (roll < p * ROLL_RANGE)
    assert hint_band(score, Hiring()) in {"likely", "uncertain", "unlikely"}
    assert PayPolicy.of("match", 9000) == PayPolicy() and PersonState(9).morale is None


@settings(max_examples=200, deadline=None)
@given(
    current=st.floats(0, 100),
    salary=st.integers(1, 10**9),
    market=st.integers(0, 10**9),
    temperament=st.floats(1, 20),
    noise=st.floats(-1, 1),
)
def test_morale_stays_in_range(
    current: float, salary: int, market: int, temperament: float, noise: float
) -> None:
    terms = pay_term(salary, market, Morale())
    sd = morale_noise_sd(temperament, Morale())
    out = morale_step(current, morale_target(terms, Morale()), noise * sd * 3, Morale())
    assert 0 <= out <= 100 and -20 <= terms <= 15


@settings(max_examples=200, deadline=None)
@given(
    morale=st.floats(0, 100),
    loyalty=st.floats(1, 20),
    flags=st.tuples(st.booleans(), st.booleans(), st.booleans()),
    pull=st.floats(0, 5),
)
def test_resignation_stays_within_its_cap(
    morale: float, loyalty: float, flags: tuple[bool, bool, bool], pull: float
) -> None:
    hopper, lifer, burnout = flags
    bp = resignation_bp(morale, loyalty, Resign(), job_hopper=hopper, lifer=lifer,
                        burnout=burnout, pull=pull)  # fmt: skip
    assert 0 <= bp <= Resign().cap_bp
    if lifer:
        assert bp <= resignation_bp(morale, max(loyalty, 16), Resign(), job_hopper=hopper,
                                    burnout=burnout, pull=pull) + 1e-9  # fmt: skip
