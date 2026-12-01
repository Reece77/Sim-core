"""simcore.events (0.4, SC-0014): the template schema against a catalog, the formulas, the
director's draws and slots, applying choices, drafts, content rules, colleagues, modifiers
and the describe helpers."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest
from pydantic import ValidationError

from simcore.events.catalog import (
    EffectKind,
    EventCatalog,
    TargetScheme,
    kind_id,
    parse_target,
)
from simcore.events.colleagues import (
    colleagues_month,
    relationship_label,
    relationship_start,
    tag_push,
    with_pair_value,
)
from simcore.events.config import ColleaguesBalance, TriggerBalance
from simcore.events.content import ALLOW_ALL, ContentRules
from simcore.events.describe import MINUS, choice_texts, modifier_text, possessive, signed
from simcore.events.director import (
    Candidate,
    Subject,
    TriggerHit,
    draw_count,
    eligible_targets,
    forced_severity,
    pick,
    queue_event,
)
from simcore.events.effects import EffectHandlers, check_continue, critical_open
from simcore.events.formulas import (
    above_strength,
    below_strength,
    candidate_weight,
    cash_base_cents,
    clamp_effect,
    clamp_modifier,
    severity_for,
    share_value,
)
from simcore.events.models import (
    EMPTY_EVENTS,
    ColleaguePair,
    Effect,
    EventChoice,
    GameEvent,
    Modifier,
    with_event,
)
from simcore.events.modifiers import expire, running, start_modifier, stat_factor
from simcore.events.render import render
from simcore.events.templates import EventTemplate
from simcore.events.validate import DraftRules, ValidatedEvent, target_string, validate_draft
from simcore.kernel.errors import (
    CriticalEventOpenError,
    EventActionError,
    RegistryError,
    UnknownEventError,
)
from simcore.kernel.rng import RngFactory
from tests.consumers.events_fixtures import TABLE, Terms, Toy, make_game, start_state

GAME = make_game("pt_like")
CATALOG, SCHEME, TERMS = GAME.catalog, GAME.scheme, Terms()


def _event(**kw: object) -> GameEvent:
    base = GameEvent(1, 1, 1, "new_work", "work", "minor", "big_job", 0.5, (3,))
    return replace(base, **kw)  # type: ignore[arg-type]


# --- catalog and templates ------------------------------------------------------------


def test_targets_parse() -> None:
    assert parse_target("person:12") == ("person", (12,))
    assert parse_target("pair:3-9") == ("pair", (3, 9))
    assert parse_target("partnership") == ("partnership", ())
    assert parse_target("person:x") == ("person", ())
    assert kind_id("unit:4") == ("unit", 4) and kind_id("firm") == ("firm", None)
    assert SCHEME.kind_of_word("other") == "person"


BASE = {
    "id": "x",
    "category": "people",
    "trigger": "low_morale",
    "severities": ["minor"],
    "weight": 1.0,
    "title": "{person}",
    "body": "b",
    "choices": [
        {"key": "A", "label": "a", "effects": [{"type": "morale_delta", "target": "person",
                                                  "share": 0.5}]},
        {"key": "B", "label": "b", "do_nothing": True},
    ],
}  # fmt: skip


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"category": "space"}, "unknown category"),
        ({"trigger": "rocket"}, "unknown trigger"),
        ({"title": "{rocket}"}, "unknown placeholders"),
        ({"choices": [{"key": "A", "label": "a", "effects": [{"type": "warp", "share": 1}]}] * 2},
         "unknown effect"),
        ({"choices": [{"key": "A", "label": "a", "effects": [{"type": "resign",
                                                                "target": "person"}]},
                      {"key": "B", "label": "b", "do_nothing": True}]}, "resign is for major"),
        ({"choices": [{"key": "A", "label": "a", "effects": [{"type": "morale_delta",
                                                                "target": "person"}]},
                      {"key": "B", "label": "b", "do_nothing": True}]}, "needs a non-zero share"),
        ({"choices": [{"key": "B", "label": "a", "do_nothing": True}] * 2}, "keyed A, B"),
        ({"choices": [{"key": "A", "label": "a"}] * 2}, "give it an effect"),
    ],
)  # fmt: skip
def test_bad_templates_fail_against_the_catalog(change: dict[str, object], message: str) -> None:
    cls = type(GAME.templates[0])
    with pytest.raises(ValidationError, match=message):
        cls.model_validate(BASE | change)


def test_without_a_catalog_only_structure_is_checked() -> None:
    t = EventTemplate.model_validate(BASE | {"category": "space", "trigger": "rocket"})
    assert t.needs() == {"person"}
    with pytest.raises(ValidationError, match="keyed A, B"):
        EventTemplate.model_validate(
            BASE | {"choices": [{"key": "B", "label": "a", "do_nothing": True}] * 2}
        )


def test_template_problems_cover_the_cross_checks() -> None:
    from simcore.events.templates import template_problems

    critical = type(GAME.templates[0]).model_validate(BASE | {"severities": ["critical"]})
    assert any("may be critical" in p for p in template_problems((critical,), CATALOG))
    short = template_problems(GAME.templates[:1], CATALOG)
    assert "trigger 'big_job' has no minor template" in short
    assert "trigger 'audit' has no critical template" in short


# --- formulas -------------------------------------------------------------------------


def test_strengths_weights_and_severity() -> None:
    cfg = TriggerBalance(below=40, span=20)
    assert below_strength(50, cfg) is None and below_strength(30, cfg) == 0.5
    assert below_strength(0, cfg) == 1.0
    up = TriggerBalance(at_least=10, strength=0.4)
    assert above_strength(5, up) is None and above_strength(12, up) == 0.4
    assert candidate_weight(2, 0.5, category_used_last_month=True, blocked=False,
                            repeat_factor=0.5) == 0.5  # fmt: skip
    assert candidate_weight(2, 0.5, category_used_last_month=False, blocked=True,
                            repeat_factor=0.5) == 0.0  # fmt: skip
    assert severity_for(0.7, ("minor", "major"), critical_ok=True, major_from=0.6) == "major"
    assert severity_for(0.2, ("major",), critical_ok=False, major_from=0.6) == "major"
    assert severity_for(0.2, ("critical",), critical_ok=False, major_from=0.6) is None
    assert severity_for(0.2, ("critical",), critical_ok=True, major_from=0.6) == "critical"


def test_money_is_capped_exactly_and_rounded_once() -> None:
    assert cash_base_cents(500, 1_000, 3.0) == 3_000 and cash_base_cents(-5, -1, 3.0) == 0
    # minor cap 100 bp of 10_000 = 100; gains at half
    assert clamp_effect(CATALOG, "cash_delta", -1e9, "minor", TERMS, 10_000) == -100.0
    assert clamp_effect(CATALOG, "cash_delta", 1e9, "minor", TERMS, 10_000) == 50.0
    assert share_value(CATALOG, "cash_delta", -0.5, "minor", TERMS, 10_000) == -50.0
    # a cap under one unit never rounds past it
    assert clamp_effect(CATALOG, "cash_delta", 1.0, "minor", TERMS, 150) == 0.0
    assert clamp_effect(CATALOG, "morale_delta", 99, "major", TERMS, 0) == 10.0
    assert clamp_effect(CATALOG, "resign", 5, "major", TERMS, 0) == 0.0
    assert clamp_modifier(50, 99, "minor", TERMS) == (5.0, 2)


# --- director -------------------------------------------------------------------------


def test_draw_count_and_pick_are_seeded() -> None:
    rng = RngFactory(7, TABLE)
    a = [draw_count(rng.stream(t, "events_toy"), (0.2, 0.5, 0.3)) for t in range(20)]
    b = [draw_count(RngFactory(7, TABLE).stream(t, "events_toy"), (0.2, 0.5, 0.3))
         for t in range(20)]  # fmt: skip
    assert a == b and set(a) <= {0, 1, 2}
    tpl = GAME.templates
    pool = [
        Candidate(tpl[0], TriggerHit("low_morale", 1, (2,)), Subject((2,)), "minor", 1.0),
        Candidate(tpl[0], TriggerHit("low_morale", 1, (3,)), Subject((3,)), "minor", 1.0),
        Candidate(tpl[1], TriggerHit("big_job", 1, (3,)), Subject((3,), None, 1, 2), "minor", 5.0),
        Candidate(tpl[1], TriggerHit("big_job", 1, (4,)), Subject((4,), None, 1, 2), "minor", 5.0),
    ]
    picked = pick(np.random.default_rng(1), pool, 3)  # test-only generator
    # one per template; nobody twice; one per project
    assert len({c.template.id for c in picked}) == len(picked) <= 2
    people = [p for c in picked for p in c.hit.person_ids]
    assert len(people) == len(set(people))


def test_the_directors_draw_order_is_count_then_draws_then_picks_then_tones() -> None:
    """A world whose pre-pick draws consume the generator moves the picks (they come after
    the count and before the picks, on the same generator), and nothing else draws."""
    from tests.consumers.events_fixtures import ToyWorld

    state = start_state()
    calls: list[str] = []

    class Spy(ToyWorld):
        def draws(self, gen: np.random.Generator) -> list[TriggerHit]:
            calls.append("draws")
            return super().draws(gen)

        def crisis_hits(self) -> list[TriggerHit]:
            calls.append("crises")
            return super().crisis_hits()

        def trigger_hits(self) -> list[TriggerHit]:
            calls.append("triggers")
            return super().trigger_hits()

    rng = RngFactory(5, TABLE)
    es, requests = GAME.director.direct(
        state.events, entity_id=1, turn=0, staff_ids=state.staff,
        world=Spy(state, GAME.w, TERMS), rng=rng, stream="events_toy", cash_base=10_000,
    )  # fmt: skip
    assert calls == ["crises", "triggers", "draws"]
    gen = RngFactory(5, TABLE).stream(0, "events_toy")
    count = draw_count(gen, TERMS.count_weights)
    assert len(requests) <= count
    draws = [float(gen.random()) for _ in state.projects]  # the toy's per-project draws
    assert len(draws) == 3
    for ev in es.events:
        assert ev.cash_base_cents == 10_000 and ev.turn == 1 and ev.status == "pending"
    assert [r.event_id for r in requests] == [e.id for e in es.events]


def test_queued_events_take_slots_first_and_hold_the_critical_slot() -> None:
    state = start_state()
    es = queue_event(EMPTY_EVENTS, 1, "audit_due", 1, person_ids=(3,), party_id=9)
    es, _requests = GAME.director.direct(
        es, entity_id=1, turn=0, staff_ids=state.staff,
        world=__import__("tests.consumers.events_fixtures", fromlist=["ToyWorld"]).ToyWorld(
            replace(state, leaving=((2, 0),)), GAME.w, TERMS),
        rng=RngFactory(1, TABLE), stream="events_toy", cash_base=1,
    )  # fmt: skip
    first = es.events[0]
    assert (first.template_id, first.severity, first.party_id) == ("audit_due", "critical", 9)
    assert es.queued[0].done
    # the key exit crisis had to wait: the critical slot was taken
    assert not any(e.template_id == "exit_crisis" for e in es.events)
    assert forced_severity(GAME.director.template("lucky_more")) == "major"


def test_eligible_targets_follow_the_scheme() -> None:
    scheme = TargetScheme(entity="crew", party="contact", project=None, extras=("council",))
    ev = _event(person_ids=(5,), unit_id=2, party_id=8, project_id=4)
    assert eligible_targets(ev, scheme, 1) == (
        "person:5", "pair:1-5", "unit:2", "crew:1", "contact:8", "council",
    )  # fmt: skip
    assert eligible_targets(_event(person_ids=(1,)), scheme, 1) == ("person:1", "crew:1", "council")
    assert target_string(ev, "unit", scheme, 1) == "unit:2"
    assert target_string(_event(person_ids=()), "pair", scheme, None) is None
    assert target_string(ev, "council", scheme, 1) == "council"


# --- effects --------------------------------------------------------------------------


def _open(state: Toy, *effects: Effect, severity: str = "minor") -> tuple[Toy, GameEvent]:
    ev = _event(
        id=state.events.next_event_id, status="open", severity=severity,
        choices=(EventChoice("A", "Go", effects), EventChoice("B", "No", (), True)),
        cash_base_cents=10_000,
    )  # fmt: skip
    return replace(state, events=with_event(state.events, ev)), ev


def test_applying_a_choice_clamps_skips_and_closes() -> None:
    resolver = GAME.resolver()
    state, ev = _open(
        start_state(),
        Effect("morale_delta", "person:2", 99.0),
        Effect("cash_delta", "firm:1", -1e9),
        Effect("modifier", "firm:1", 50.0, "morale_target", 9),
    )
    new, entries, logs = resolver.apply_choice(state, ev, "A", 3, auto=False)
    assert new.morale_of(2) == 35.0 and entries == (-100,) and logs == ()
    (mod,) = new.events.modifiers
    assert (mod.value_pct, mod.start_turn, mod.end_turn, mod.event_id) == (5.0, 3, 5, ev.id)
    closed = new.events.event(ev.id)
    assert closed is not None and closed.status == "answered" and closed.resolved_turn == 3


def test_content_rules_stop_an_effect_and_follow_ups_queue() -> None:
    resolver = GAME.resolver()
    state = replace(start_state(), real=frozenset({2}))
    state, ev = _open(state, Effect("resign", "person:2"), Effect("follow_up", ""),
                      severity="critical")  # fmt: skip
    ev = replace(ev, template_id="exit_crisis")
    state = replace(state, events=with_event(state.events, ev))
    new, _, logs = resolver.apply_choice(
        state, ev, "A", 4, auto=True, content=GAME.content.bind(state)
    )
    assert 2 in new.staff and logs == ()
    (q,) = new.events.queued
    assert (q.template_id, q.due_turn, q.source_event_id, q.person_ids) == (
        "exit_after", 5, ev.id, (3,),
    )  # fmt: skip
    plain, _, logs = resolver.apply_choice(state, ev, "A", 4, auto=True)
    assert 2 not in plain.staff and logs == ("left 2",)


def test_choose_and_continue_refuse_what_they_should() -> None:
    resolver = GAME.resolver()
    state, ev = _open(start_state(), severity="critical")
    with pytest.raises(UnknownEventError):
        resolver.choose(state, 1, 99, "A", 1)
    with pytest.raises(UnknownEventError):
        resolver.choose(state, 2, ev.id, "A", 1)
    with pytest.raises(EventActionError):
        resolver.choose(state, 1, ev.id, "C", 1)
    assert critical_open(state.events, 1) == (ev,)
    with pytest.raises(CriticalEventOpenError) as raised:
        check_continue(state.events, 1)
    assert raised.value.event_id == ev.id
    new, _, _ = resolver.choose(state, 1, ev.id, "B", 1)
    check_continue(new.events, 1)
    with pytest.raises(EventActionError):
        resolver.choose(new, 1, ev.id, "A", 1)
    left, _, _ = resolver.auto_resolve(state, 1, 1)
    assert left == state  # a written critical event waits unless asked


def test_effect_handlers_refuse_core_names_and_doubles() -> None:
    handlers: EffectHandlers[Toy, int, str] = EffectHandlers()
    with pytest.raises(RegistryError):
        handlers.register("modifier", lambda *a: None)  # type: ignore[arg-type,return-value]
    handlers.register("x", lambda *a: None)  # type: ignore[arg-type,return-value]
    with pytest.raises(RegistryError):
        handlers.register("x", lambda *a: None)  # type: ignore[arg-type,return-value]
    assert list(handlers.names) == ["x"]


def test_content_rules_run_in_order_and_bind_a_state() -> None:
    rules = ContentRules[int]()
    rules.effect_rule(lambda s, t, g: "first" if s > 0 else None)
    rules.effect_rule(lambda s, t, g: "second")
    rules.text_rule(lambda s, words: "loud" if "!" in "".join(words) else None)
    assert rules.bind(1).refuse_effect("x", "") == "first"
    assert rules.bind(0).refuse_effect("x", "") == "second"
    assert rules.bind(0).refuse_texts(("hi!",)) == "loud"
    assert rules.bind(0).allows_subject(GAME.templates[0], (1,))
    assert ALLOW_ALL.refuse_effect("resign", "person:1") is None


# --- drafts ---------------------------------------------------------------------------


def test_a_draft_is_dropped_clamped_and_cut() -> None:
    template = GAME.director.template("new_work")
    ev = _event(party_id=5, project_id=6, cash_base_cents=10_000)
    targets = eligible_targets(ev, SCHEME, 1)
    rules = DraftRules(CATALOG, SCHEME, TERMS, 3, 2)
    draft = {
        "title": "T",
        "body": "one two three four",
        "storyline_summary": "a b c",
        "choices": [
            {"label": "Spend", "effects": [
                {"type": "cash_delta", "target": "firm:1", "value": -1e6},
                {"type": "cash_delta", "target": "firm:2", "value": -1},
                {"type": "resign", "target": "person:3"},
            ]},
            {"label": "Hold", "do_nothing": True},
            "junk",
        ],
    }  # fmt: skip
    out = validate_draft(draft, template=template, severity="minor", targets=targets,
                         cash_base_cents=10_000, rules=rules)  # fmt: skip
    assert isinstance(out, ValidatedEvent)
    assert out.body == "one two three…" and out.summary == "a b…"
    assert out.choices[0].effects == (Effect("cash_delta", "firm:1", -100.0),)
    assert out.choices[1].do_nothing and out.dropped == 4


# --- colleagues, modifiers, words -----------------------------------------------------

COLLEAGUES = ColleaguesBalance(
    start_base=10, start_per_temperament=2, start_clamp=[-30, 30], drift=0.1,
    tag_push={"warm": 2.0, "cold": -3.0}, label_bounds=(-40, -10, 10, 40), range=[-100, 100],
)  # fmt: skip


def test_colleagues_form_step_and_drop() -> None:
    assert relationship_start(10, 4, COLLEAGUES) == -2.0
    assert relationship_label(45, COLLEAGUES) == "close" and relationship_label(-50, COLLEAGUES)
    tags = {1: ("warm",), 2: ("cold",), 3: ()}
    es = colleagues_month(
        EMPTY_EVENTS, [(1, 2), (2, 3)], {1, 2, 3}, 4, COLLEAGUES,
        temperament=lambda p: float(p), push=lambda p: tag_push(tags[p], COLLEAGUES),
    )  # fmt: skip
    assert [p.key for p in es.colleagues] == [(1, 2), (2, 3)]
    assert es.colleagues[0].since_turn == 4 and es.colleagues[0].value == pytest.approx(7.1)
    es = colleagues_month(es, [], {1, 3}, 5, COLLEAGUES, temperament=float,
                          push=lambda p: 0.0)  # fmt: skip
    assert es.colleagues == ()
    es = with_pair_value(replace(EMPTY_EVENTS, colleagues=(ColleaguePair(1, 2, 0, 0, 0),)), 2, 1, 9)
    assert es.colleagues[0].value == 9


def test_modifiers_start_multiply_and_expire() -> None:
    es = EMPTY_EVENTS
    for value in (10.0, -50.0):
        es = start_modifier(
            es, 1, None, Effect("modifier", "person:3", value, "morale_target", 3), "major", 2,
            catalog=CATALOG, scheme=SCHEME, caps=TERMS,
        )  # fmt: skip
    wrong = start_modifier(
        es, 1, None, Effect("modifier", "unit:3", 5, "morale_target", 3), "major", 2,
        catalog=CATALOG, scheme=SCHEME, caps=TERMS,
    )  # fmt: skip
    assert wrong is es and len(es.modifiers) == 2
    assert stat_factor(es, 3, 1, "morale_target", {("person", 3)}) == pytest.approx(1.1 * 0.9)
    assert stat_factor(es, 3, 1, "morale_target", {("person", 4)}) == 1.0
    assert running(es, 1, 5) == () and len(running(es, 1, 4)) == 2
    kept, done = expire(es, 5)
    assert kept.modifiers == () and len(done) == 2
    assert Modifier(1, 1, None, "x", "s", 50.0, 0, 1).factor == 1.5


def test_words() -> None:
    assert signed(5) == "+5" and signed(-2.5) == MINUS + "2.5"
    assert possessive("James") == "James'" and possessive("everyone") == "Everyone's"
    assert (
        modifier_text("morale target", " for Ann", 5, 1) == "+5% morale target for Ann for 1 month"
    )
    assert choice_texts(EventChoice("A", "x", (), True), str) == ["Do nothing: no effect"]
    assert render("{a} and {b}", {"a": "A"}) == "A and {b}"


def test_a_catalog_with_no_quiet_trigger_has_no_fill() -> None:
    plain = EventCatalog(("c",), ("t",), (EffectKind("e", ("person",)),), ("person",))
    assert plain.drawn == ("t",) and plain.critical_triggers == ("storyline",)
    from simcore.events.director import Director

    d = Director(plain, SCHEME, GAME.templates, TERMS)
    from tests.consumers.events_fixtures import ToyWorld

    world = ToyWorld(start_state(), GAME.w, TERMS)
    assert d.fill_candidates(EMPTY_EVENTS, 1, 0, [], world) == []
