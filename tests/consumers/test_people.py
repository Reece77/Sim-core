"""0.2's people modules, exercised by all three fixture consumers' data (plan guard 6 and 11):
generation repeats for a seed, attributes stay in 1-20 through growth, strain and reveal,
reveal ranges hold the truth and never widen, the yearly step and the people phase work on a
consumer's own state, and appending an area moves no earlier draw."""

from __future__ import annotations

from dataclasses import dataclass, replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.kernel.rng import RngFactory, StreamTable
from simcore.kernel.scale import ATTR_MAX, ATTR_MIN
from simcore.people.generator import TierRule, generate_person, people_gen_stream
from simcore.people.models import Employment, Person, RevealState, WorkMonth
from simcore.people.phase import people_month
from simcore.people.reveal import apply_knowledge_action, new_reveal_state, revealed_range
from simcore.people.strain import initial_strain, strain_month
from tests.consumers.people_fixtures import PT_LIKE, SHAPES, Shape

TABLE = StreamTable.build({"strain_x": 40})
TIERS = TierRule(
    weights={"top": 1.0, "mid": 2.0}, shift=lambda k: (8.0, 4.0) if k == "top" else (0.0, 0.0)
)


def person(shape: Shape, seed: int, n: int, level: str | None = None, **kw: object) -> Person:
    rng = RngFactory(seed, TABLE)
    lvl = level or shape.levels[n % len(shape.levels)]
    role = shape.data.role(shape.role)
    areas = shape.data.area_keys
    return generate_person(
        people_gen_stream(rng, 0, 1, n),
        shape.data,
        shape.config,
        0,
        role,
        lvl,
        person_id=n + 1,
        city="c",
        name_pool="pool",
        home_area=areas[0] if areas else None,
        tiers=TIERS if shape.tiered else None,
        portable=lvl in shape.portable_levels,
        **kw,  # type: ignore[arg-type]
    )


def _in_range(p: Person) -> bool:
    sets = (p.skills, p.personality, p.hidden, p.familiarity, p.familiarity_peak)
    return all(ATTR_MIN <= v <= ATTR_MAX for s in sets for _, v in s.items) and 0 <= p.strain <= 100


@pytest.mark.parametrize("shape", SHAPES, ids=lambda s: s.game)
def test_generation_repeats_for_a_seed_and_differs_across_seeds(shape: Shape) -> None:
    a = [person(shape, 7, n) for n in range(6)]
    assert a == [person(shape, 7, n) for n in range(6)]
    assert a != [person(shape, 8, n) for n in range(6)]
    for p in a:
        assert _in_range(p)
        assert p.familiarity.keys() == shape.data.area_keys
        assert (p.tier is not None) == shape.tiered
        assert (p.portability_bp is not None) == (p.level in shape.portable_levels)


def test_a_fixed_tier_is_still_drawn_so_later_draws_do_not_move() -> None:
    free = person(PT_LIKE, 3, 0)
    fixed = person(PT_LIKE, 3, 0, tier=free.tier)
    assert fixed == free


def test_appending_an_area_moves_no_earlier_draw() -> None:
    data = PT_LIKE.data
    two = replace(PT_LIKE, data=replace(data, area_keys=data.area_keys[:2]))
    a, b = person(two, 5, 0), person(PT_LIKE, 5, 0)
    assert a.familiarity.items == b.familiarity.items[:2]
    assert replace(a, familiarity=b.familiarity, familiarity_peak=b.familiarity_peak) == b


@settings(max_examples=40, deadline=None)
@given(
    seed=st.integers(1, 10_000),
    shape=st.sampled_from(SHAPES),
    hours=st.lists(st.integers(0, 3500), min_size=24, max_size=24),
    rest=st.sampled_from(["none", "holiday", "sabbatical"]),
)
def test_attributes_stay_in_range_through_growth_strain_and_reveal(
    seed: int, shape: Shape, hours: list[int], rest: str
) -> None:
    from simcore.people.growth import grow_person

    rng = RngFactory(seed, TABLE)
    p = person(shape, seed, 0)
    rv = new_reveal_state(
        observer_id=1, person=p, turn=0, rng=rng, data=shape.data, balance=shape.config
    )
    areas = shape.data.area_keys
    for t, h in enumerate(hours, start=1):
        work = WorkMonth(
            person_id=p.id,
            area_tenths=((areas[0], h),) if areas else (),
            substantive_tenths=h // 2,
            other_tenths=0 if areas else h,
            rest=rest if t % 12 == 0 else "none",  # type: ignore[arg-type]
        )
        p = strain_month(
            grow_person(p, t, rng, shape.data, shape.config, work), t, work, shape.config
        )
        before = rv
        rv = apply_knowledge_action(
            rv,
            "employed_month",
            12.0,
            shape.config,
            turn=t,
            skill_keys=frozenset(shape.data.skill_keys),
        )
        assert all(
            r.hw <= b.hw for (_, r), (_, b) in zip(rv.attributes, before.attributes, strict=True)
        )
        assert _in_range(p)
    for key, _ in rv.attributes:
        lo, hi = revealed_range(p, rv, key)
        true = p.potential_ability if key == "potential_ability" else None
        if true is not None:
            assert lo <= round(true) <= hi or lo <= true <= hi


def test_initial_strain_draws_the_games_stream() -> None:
    rng = RngFactory(4, TABLE)
    cfg = PT_LIKE.config
    a = initial_strain(rng, 0, 5, cfg, "strain_x")
    assert a == initial_strain(rng, 0, 5, cfg, "strain_x") and 10 <= a <= 30
    assert a == float(rng.stream(0, "strain_x", 5).uniform(10, 30))


@dataclass(frozen=True, slots=True)
class MiniState:
    """A consumer's own state type: anything with sim-core's people tuples and a turn."""

    turn: int
    people: tuple[Person, ...]
    employments: tuple[Employment, ...]
    reveals: tuple[RevealState, ...]


@pytest.mark.parametrize("shape", SHAPES, ids=lambda s: s.game)
def test_the_people_phase_runs_on_a_consumers_state(shape: Shape) -> None:
    rng = RngFactory(9, TABLE)
    people = tuple(person(shape, 9, n, level=shape.levels[0]) for n in range(3))
    jobs = tuple(Employment(id=p.id, person_id=p.id, entity_id=1, start_turn=0) for p in people[:2])
    reveals = tuple(
        new_reveal_state(
            observer_id=1, person=p, turn=0, rng=rng, data=shape.data, balance=shape.config
        )
        for p in people
    )
    state = MiniState(turn=8, people=people, employments=jobs, reveals=reveals)  # September
    out = people_month(
        state, (2010, 1), rng, shape.data, shape.config, {}, strain_factor=lambda _p: 2.0
    )
    assert isinstance(out, MiniState)
    assert out == people_month(
        state, (2010, 1), rng, shape.data, shape.config, {}, strain_factor=lambda _p: 2.0
    )
    nxt = shape.config.people.levels[shape.levels[0]].next_level
    for before, after in zip(state.people, out.people, strict=True):
        employed = before.id <= 2
        if not employed:
            assert after == before  # off the books: untouched
        if employed and nxt is not None:
            assert after.level == nxt
    assert out.reveals[2] == state.reveals[2]  # not employed: the observer learns nothing
    assert all(
        a.hw <= b.hw
        for (_, a), (_, b) in zip(
            out.reveals[0].attributes, state.reveals[0].attributes, strict=True
        )
    )
