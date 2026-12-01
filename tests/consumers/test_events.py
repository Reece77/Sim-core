"""0.4's events framework (SC-0014) played by each fixture consumer in its own words: the
catalog binds its templates, the director draws on the stream the game names, its triggers,
crises and per-project draws feed the picks, its effect handlers apply the answers, its target
words name the targets, and its content rules hold at every point."""

from __future__ import annotations

from dataclasses import replace

import pytest
from pydantic import ValidationError

from simcore.events.director import eligible_targets
from simcore.events.models import GameEvent
from simcore.events.templates import template_problems
from simcore.events.validate import DraftRules, Rejection, ValidatedEvent, validate_draft
from tests.consumers.events_fixtures import WORDS, make_game, play, start_state

GAMES = sorted(WORDS)


@pytest.mark.parametrize("game", GAMES)
def test_each_consumers_templates_check_against_its_catalog(game: str) -> None:
    g = make_game(game)
    assert template_problems(g.templates, g.catalog) == []
    other = next(n for n in GAMES if n != game)
    with pytest.raises(ValidationError, match="unknown placeholders"):
        type(g.templates[0]).model_validate(
            g.templates[1].model_dump() | {"title": f"{{{WORDS[other].project}}}"}
        )


@pytest.mark.parametrize("game", GAMES)
def test_each_consumer_plays_a_year_of_events(game: str) -> None:
    g = make_game(game)
    state, posted = play(g, seed=3, turns=12)
    events = state.events.events
    assert [e.id for e in events] == sorted(e.id for e in events)
    assert all(e.status == "auto" for e in events)
    # the crisis came in its month, its follow-up the month after, the leaver left
    crisis = next(e for e in events if e.template_id == "exit_crisis")
    assert crisis.severity == "critical" and crisis.turn == 6
    assert any(e.template_id == "exit_after" and e.turn == 7 for e in events)
    assert 2 not in state.staff
    # a project's event names its party (filled by the game) in the general slots
    work = next(e for e in events if e.template_id == "new_work")
    assert (work.party_id, work.project_id) == (100, 10)
    # a storyline opened by a per-project draw ran its second step
    (story,) = state.events.storylines
    assert story.step == 2 and story.status == "ended" and story.project_id == 10
    # the modifier target and the money speak the game's own words
    assert all(m.target == f"{WORDS[game].entity}:1" for m in state.events.modifiers)
    assert posted and all(isinstance(c, int) for c in posted)


@pytest.mark.parametrize("game", GAMES)
def test_the_same_seed_plays_the_same_events_in_every_consumer(game: str) -> None:
    """Determinism, and the words never move a draw: every consumer plays seed 3 alike."""
    a, _ = play(make_game(game), seed=3, turns=12)
    b, _ = play(make_game(game), seed=3, turns=12)
    assert a.events == b.events
    ref, _ = play(make_game("pt_like"), seed=3, turns=12)

    def shape(e: GameEvent) -> tuple[object, ...]:
        return (e.turn, e.template_id, e.severity, e.tone, e.person_ids, e.project_id)

    assert [shape(e) for e in a.events.events] == [shape(e) for e in ref.events.events]
    c, _ = play(make_game(game), seed=4, turns=12)
    assert [shape(e) for e in c.events.events] != [shape(e) for e in a.events.events]


@pytest.mark.parametrize("game", GAMES)
def test_each_consumers_content_rules_hold(game: str) -> None:
    g = make_game(game)
    real = replace(start_state(), real=frozenset({2}))
    state, _ = play(g, seed=3, turns=12, state=real)
    # the restricted crisis is never about the real person, so they never leave
    assert not any(e.template_id == "exit_crisis" for e in state.events.events)
    assert 2 in state.staff
    # a draft resigning a real person is rejected; one using a banned word too
    ev = GameEvent(1, 1, 1, "exit_crisis", "people", "critical", "key_exit", 1.0, (2,))
    template = g.director.template("exit_crisis")
    targets = eligible_targets(ev, g.scheme, 1)
    assert targets[0] == "person:2" and f"{WORDS[game].entity}:1" in targets
    rules = DraftRules(g.catalog, g.scheme, g.terms, 80, 40)
    resign = {
        "title": "t",
        "body": "b",
        "choices": [
            {"label": "a", "effects": [{"type": "resign", "target": "person:2"}]},
            {"label": "b", "do_nothing": True},
        ],
    }
    content = g.content.bind(real)
    out = validate_draft(
        resign, template=template, severity="critical", targets=targets,
        cash_base_cents=10_000, rules=rules, content=content,
    )  # fmt: skip
    assert isinstance(out, Rejection) and "real person" in out.reason
    loud = resign | {"title": "Forbidden", "choices": resign["choices"][1:] * 2}  # type: ignore[index]
    out = validate_draft(
        loud, template=template, severity="critical", targets=targets,
        cash_base_cents=10_000, rules=rules, content=content,
    )  # fmt: skip
    assert out == Rejection("forbidden words")
    fine = validate_draft(
        loud | {"title": "Fine"}, template=template, severity="critical", targets=targets,
        cash_base_cents=10_000, rules=rules, content=content,
    )  # fmt: skip
    assert isinstance(fine, ValidatedEvent)
