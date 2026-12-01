"""Invariants of simcore.events (0.4, SC-0014): tables stay sorted by id, clamps hold, money
stays whole and within its cap, relationships stay in range, and no draft escapes the caps."""

from __future__ import annotations

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.events.colleagues import relationship_step
from simcore.events.director import eligible_targets
from simcore.events.formulas import clamp_effect, clamp_modifier, money_cap
from simcore.events.models import EMPTY_EVENTS, GameEvent, Modifier, with_event, with_modifier
from simcore.events.validate import DraftRules, ValidatedEvent, validate_draft
from tests.consumers.events_fixtures import Terms, make_game
from tests.unit.test_events import COLLEAGUES

GAME = make_game("plaza_like")
TERMS = Terms()
SEVERITY = st.sampled_from(("minor", "major", "critical"))


@given(st.lists(st.integers(1, 50), max_size=30))
def test_upserts_keep_tables_sorted_by_id(ids: list[int]) -> None:
    es = EMPTY_EVENTS
    for i in ids:
        es = with_event(es, GameEvent(i, 1, 0, "t", "c", "minor", "x", 0.5))
        es = with_modifier(es, Modifier(i, 1, None, "crew:1", "s", 1.0, 0, 1))
    assert [e.id for e in es.events] == sorted(set(ids))
    assert [m.id for m in es.modifiers] == sorted(set(ids))
    assert es.next_event_id == max(ids, default=0) + 1


@given(
    effect=st.sampled_from(("morale_delta", "cash_delta", "resign", "modifier")),
    value=st.floats(-1e12, 1e12, allow_nan=False),
    severity=SEVERITY,
    base=st.integers(0, 10**12),
)
def test_effects_stay_within_their_caps(
    effect: str, value: float, severity: Any, base: int
) -> None:
    out = clamp_effect(GAME.catalog, effect, value, severity, TERMS, base)
    if effect == "resign":
        assert out == 0.0
    elif effect == "cash_delta":
        assert out == int(out)
        assert abs(out) <= money_cap(effect, severity, TERMS, base, gain=out > 0)
    else:
        assert abs(out) <= TERMS.cap(effect, severity)


@given(
    value=st.floats(-1e6, 1e6, allow_nan=False),
    months=st.integers(-50, 50),
    severity=SEVERITY,
)
def test_modifiers_stay_within_their_caps(value: float, months: int, severity: Any) -> None:
    pct, held = clamp_modifier(value, months, severity, TERMS)
    assert abs(pct) <= TERMS.cap("modifier", severity)
    assert 1 <= held <= TERMS.max_months(severity)


@given(
    value=st.floats(-100, 100),
    start=st.floats(-30, 30),
    push=st.floats(-50, 50),
)
def test_relationships_stay_in_range(value: float, start: float, push: float) -> None:
    assert -100 <= relationship_step(value, start, push, COLLEAGUES) <= 100


JSON = st.recursive(
    st.none() | st.booleans() | st.integers(-10**9, 10**9) | st.floats(allow_nan=False)
    | st.text(max_size=8),
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(st.text(max_size=8), inner,
                                                                 max_size=4),
    max_leaves=12,
)  # fmt: skip
EFFECT = st.fixed_dictionaries(
    {
        "type": st.sampled_from(("morale_delta", "cash_delta", "resign", "modifier", "warp")),
        "target": st.sampled_from(("person:3", "crew:1", "contact:5", "job:6", "", "nobody:1")),
        "value": st.floats(-1e9, 1e9, allow_nan=False) | st.integers(-(10**9), 10**9),
    }
)
DRAFT = st.fixed_dictionaries(
    {
        "title": st.text(min_size=1, max_size=20),
        "body": st.text(min_size=1, max_size=40),
        "choices": st.lists(
            st.fixed_dictionaries(
                {"label": st.text(min_size=1, max_size=10), "effects": st.lists(EFFECT, max_size=4)}
            )
            | JSON,
            max_size=4,
        ),
    }
)


@settings(max_examples=200)
@given(draft=DRAFT | JSON, severity=SEVERITY)
def test_no_draft_escapes_the_caps(draft: Any, severity: Any) -> None:
    template = GAME.director.template("new_work")
    ev = GameEvent(1, 1, 1, "new_work", "work", severity, "big_job", 0.5, (3,), None, 5, 6,
                   cash_base_cents=10_000)  # fmt: skip
    targets = eligible_targets(ev, GAME.scheme, 1)
    rules = DraftRules(GAME.catalog, GAME.scheme, TERMS, 30, 10)
    out = validate_draft(draft, template=template, severity=severity, targets=targets,
                         cash_base_cents=10_000, rules=rules)  # fmt: skip
    if not isinstance(out, ValidatedEvent):
        return
    assert 2 <= len(out.choices) <= 3
    assert [c.key for c in out.choices] == ["A", "B", "C"][: len(out.choices)]
    for choice in out.choices:
        assert len(choice.effects) <= 3
        for effect in choice.effects:
            assert effect.target in targets
            assert clamp_effect(GAME.catalog, effect.type, effect.value, severity, TERMS,
                                10_000) == effect.value  # fmt: skip
