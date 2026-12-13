"""1.1 (SC-0023): `simcore.talks`, exercised by all three fixture consumers. Each defines its own
kinds in its own words (TST: a press interview and a board meeting; PT: a pitch and the other
side's committee in merger talks; Plaza: a sit-down over terms and a council), opens them on one
of its own streams, plays them, re-checks the outcome with `bounds.checked` and applies it to its
own number; a skipped talk changes nothing, and the same seed gives the same talk."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import pytest

from simcore.kernel.rng import RngFactory
from simcore.talks import bounds, engine, meetings, opening
from simcore.talks.config import MeetingKind, MeetingsConfig, Output, TalkKind, TalksConfig
from simcore.talks.models import Move, Prompt
from tests.consumers import plaza_like, pt_like, tst_like


@dataclass(frozen=True)
class Game:
    module: object
    stream: str
    kind: str
    talk: TalkKind
    output: str
    moves: tuple[str, ...]  # the game's player's answers, one a prompt
    meeting: MeetingKind


def _kind(moves: tuple[str, ...], output: str, step: float) -> TalkKind:
    effects = {m: round(0.6 - 0.3 * i, 2) for i, m in enumerate(moves)} | {"neutral": 0.0}
    return TalkKind(
        moves=(*moves, "neutral"),
        effects=effects,
        prompts=[2, 3],
        outputs={output: Output(points=step * 2, step=step)},
    )


def _meeting(moves: tuple[str, ...], topics: tuple[str, ...]) -> MeetingKind:
    table = {m: round(0.5 - 0.4 * i, 2) for i, m in enumerate(moves)} | {"neutral": 0.0}
    return MeetingKind(
        moves=(*moves, "neutral"),
        topics=topics,
        effects=table,
        problem_effects=table,
        item_points=5,
        spill=0.3,
        step=4,
        priority_weight=0.5,
        items=[2, 2],
    )


GAMES: Final = {
    tst_like.GAME: Game(
        tst_like,
        "market",
        "interview",
        _kind(("measured", "bold_claim", "deflect"), "brand_pct", 2.0),
        "brand_pct",
        ("measured", "bold_claim", "measured"),
        _meeting(("commit", "explain", "defer"), ("growth", "margin")),
    ),
    pt_like.GAME: Game(
        pt_like,
        "demand",
        "pitch",
        _kind(("show_record", "offer_fee", "overreach"), "award_score", 0.4),
        "award_score",
        ("show_record", "offer_fee", "show_record"),
        _meeting(("reassure", "concede", "insist"), ("fees", "culture")),
    ),
    plaza_like.GAME: Game(
        plaza_like,
        "plaza_heat",
        "sit_down",
        _kind(("respect", "pressure", "bluff"), "trust", 5.0),
        "trust",
        ("respect", "respect", "pressure"),
        _meeting(("pledge", "explain", "stall"), ("money", "safety")),
    ),
}


@pytest.mark.parametrize("game", sorted(GAMES))
def test_each_game_holds_its_own_talk_within_its_bounds(game: str) -> None:
    g = GAMES[game]
    cfg = TalksConfig(
        skill=[0.8, 1.2],
        trait_band=[0.5, 1.5],
        receptiveness=[0.8, 1.2],
        delegate_noise=0.2,
        max_moves=2,
        kinds={g.kind: g.talk},
    )
    rng = RngFactory(11, g.module.STREAMS)  # type: ignore[attr-defined]
    prompts = tuple(Prompt(i, "terms", f"Q{i}", f"Question {i}?") for i in range(3))
    skill = opening.skill_factor({"speaking": 15.0}, {"speaking": 1.0}, cfg.skill)

    def talk() -> engine.Talk:
        t = opening.open_talk(rng.stream(4, g.stream, 9), cfg, g.kind, (9,), 4, prompts, skill)
        return engine.replay(t, tuple((Move(m),) for m in g.moves[: len(t.prompts)]), cfg)

    done = talk()
    assert done == talk() and done.status == "done" and done.outcome is not None
    value = 50.0 + bounds.checked(done.outcome, g.talk).value(g.output)
    assert abs(value - 50.0) <= g.talk.outputs[g.output].step and value != 50.0
    skipped = engine.skip(
        opening.open_talk(rng.stream(4, g.stream, 9), cfg, g.kind, (9,), 4, prompts, skill)
    )
    assert skipped.outcome is None  # today's outcome: the number stays at 50


@pytest.mark.parametrize("game", sorted(GAMES))
def test_each_game_holds_its_own_meeting_within_its_step(game: str) -> None:
    g = GAMES[game]
    cfg = MeetingsConfig(
        skill=[0.8, 1.2],
        receptiveness=[0.9, 1.1],
        priority_noise=0.2,
        max_moves=2,
        kinds={"meet": g.meeting},
    )
    rng = RngFactory(5, g.module.STREAMS)  # type: ignore[attr-defined]
    t0, t1 = g.meeting.topics
    items = (
        meetings.Item(0, 0, t0, "First", "?"),
        meetings.Item(1, 1, t1, "Second", "?", problem=True),
    )
    m = meetings.open_meeting(
        rng.stream(6, g.stream, 2), cfg, "meet", (2,), 6, (101, 102), items, 1.0, ((0.7, 0.3),) * 2
    )
    first = g.meeting.moves[0]
    done = meetings.replay(m, ((Move(first),), (Move(first),)), cfg)
    assert done.outcome is not None
    bounds.checked_deltas(done.outcome.deltas, g.meeting)
    assert all(d > 0 for _, d in done.outcome.deltas)
