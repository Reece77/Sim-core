"""0.2's org models and formulas with each fixture consumer's own unit kinds: a unit tree per
entity, plans and nudges, and the span, quality and mentoring formulas within their clamps."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from hypothesis import given
from hypothesis import strategies as st

from simcore.org.formulas import (
    growth_multiplier,
    is_raise_bonus,
    manager_label,
    manager_morale_term,
    manager_quality,
    span_factor,
    span_limit,
)
from simcore.org.models import HiringPlan, Membership, OrgState, OrgUnit


@dataclass(frozen=True)
class Band:
    lo: float = -3.0
    hi: float = 3.0


@dataclass(frozen=True)
class Terms:
    span_base: int = 5
    span_per_leadership: float = 4
    manager_morale_slope: float = 0.8
    manager_morale_cap: float = 8
    manager_label_bands: Band = Band()
    mentor_tag_bonus: float = 2
    mentoring_neutral: float = 5
    mentoring_divisor: float = 20
    growth_mult_min: float = 0.75
    growth_mult_max: float = 1.5
    pitch_per_recruiting: float = 0.3
    pitch_neutral: float = 10
    raise_threshold_bp: int = 500


KINDS = {"pt_like": "group", "tst_like": "division", "plaza_like": "crew"}


@pytest.mark.parametrize(("game", "kind"), sorted(KINDS.items()))
def test_each_consumer_builds_its_own_unit_tree(game: str, kind: str) -> None:
    root = OrgUnit(id=1, entity_id=7, kind=kind, name="Root", parent_id=None, leader_id=3,
                   created_turn=0, area="north" if game == "plaza_like" else None)  # fmt: skip
    child = OrgUnit(id=2, entity_id=7, kind=kind, name="Child", parent_id=1, leader_id=None,
                    created_turn=1, status="dissolved", dissolved_turn=4)  # fmt: skip
    plan = HiringPlan(id=1, entity_id=7, owner_id=3, unit_id=1, role="r", target=2,
                      channel="any", ratio_bp=10_500, created_turn=1)  # fmt: skip
    org = OrgState(units=(root, child), members=(Membership(3, 1),), plans=(plan,))
    assert org.entity_units(7) == (root,) and org.entity_units(8) == ()
    assert org.entity_plans(7) == (plan,) and org.unit_of(3) == 1 and org.unit_of(9) is None
    assert org.led_unit(3) == root and org.person(5).accelerated_years == 0


@given(
    leadership=st.floats(1, 20),
    communication=st.floats(1, 20),
    mentoring=st.floats(1, 20),
    reports=st.integers(0, 40),
    mentor=st.booleans(),
)
def test_org_formulas_stay_within_their_clamps(
    leadership: float, communication: float, mentoring: float, reports: int, mentor: bool
) -> None:
    t = Terms()
    span = span_factor(leadership, reports, t)
    assert 0 < span <= 1 and span_limit(leadership, t) >= t.span_base
    quality = manager_quality(leadership, communication, mentoring, span)
    term = manager_morale_term(quality, t)
    assert -8 <= term <= 8 and manager_label(term, t) in {"strong", "fine", "stretched"}
    assert 0.75 <= growth_multiplier(mentoring, span, mentor, t) <= 1.5


def test_the_raise_test_is_exact() -> None:
    assert is_raise_bonus(100_000, 105_000, Terms()) and not is_raise_bonus(
        100_000, 104_999, Terms()
    )
