"""1.1 (SC-0023): `simcore.talks`, the talks engine, its opening draws, its bounds and the
meeting pattern. Hand-worked outcomes, the checks on moves, skipping and replay, the hidden
draws kept out of the views, and the draws pinned on a seeded stream."""

from __future__ import annotations

import numpy as np
import pytest
from pydantic import ValidationError

from simcore.kernel.errors import HiddenValueError, InvalidDataError
from simcore.kernel.hidden import check_public, hidden_names
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.talks import bounds, engine, meetings, opening
from simcore.talks.config import (
    Band,
    MeetingKind,
    MeetingsConfig,
    Output,
    TalkKind,
    TalksConfig,
)
from simcore.talks.models import Move, Outcome, Prompt, Talk, TalkHidden, TalkRuleError, TalkView

KIND = TalkKind(
    moves=("open", "offer", "cite", "firm_up", "soften", "neutral"),
    effects={"open": 0.3, "offer": 0.5, "cite": 0.4, "firm_up": -0.2, "soften": 0.1, "neutral": 0},
    topic_effects={"price": {"firm_up": 0.2}},
    requires={"offer": "can_offer"},
    cites=("cite",),
    exclusive=(("firm_up", "soften"),),
    trait_weights={"offer": ("greed", 0.5)},
    prompts=[2, 3],
    outputs={"score": Output(points=0.4, step=0.4), "share": Output(points=-0.1, step=0.05)},
)
CFG = TalksConfig(
    skill=[0.8, 1.2],
    trait_band=[0.5, 1.5],
    receptiveness=[0.8, 1.2],
    delegate_noise=0.25,
    max_moves=2,
    kinds={"deal": KIND},
)
PROMPTS = (
    Prompt(0, "terms", "Terms", "What do you offer?", facts=("a fact",), flags=("can_offer",)),
    Prompt(1, "price", "Price", "And the price?"),
    Prompt(2, "terms", "Close", "Anything else?"),
)


def _talk(skill: float = 1.0, rec: tuple[float, ...] = (1.0, 1.0), **kw: object) -> Talk:
    return Talk(
        kind="deal",
        key=(7,),
        opened_turn=3,
        prompts=PROMPTS[: len(rec)],
        hidden=TalkHidden(receptiveness=rec, skill=skill, traits=(("offer", 1.0),)),
        **kw,  # type: ignore[arg-type]
    )


def test_checks_turn_unfounded_moves_into_one_neutral() -> None:
    t = _talk()
    p0, p1 = PROMPTS[0], PROMPTS[1]
    assert engine.check_moves(t, KIND, p0, (Move("offer"), Move("bogus")), 3) == (
        Move("offer"),
        Move("neutral"),
    )
    # no flag at prompt 1: offer is neutral; a bad fact index is neutral; they count once
    assert engine.check_moves(t, KIND, p1, (Move("offer"), Move("cite", 4)), 3) == (
        Move("neutral"),
    )
    assert engine.check_moves(t, KIND, p0, (Move("cite", 0),), 3) == (Move("cite", 0),)
    # exclusive group: the second is dropped; max_moves caps; empty is neutral
    assert engine.check_moves(t, KIND, p1, (Move("firm_up"), Move("soften")), 3) == (
        Move("firm_up"),
    )
    assert (
        len(engine.check_moves(t, KIND, p0, (Move("open"), Move("offer"), Move("cite", 0)), 2)) == 2
    )
    assert engine.check_moves(t, KIND, p0, (), 2) == (Move("neutral"),)
    # a talk's own flag holds at every prompt
    flagged = _talk(flags=("can_offer",))
    assert engine.check_moves(flagged, KIND, p1, (Move("offer"),), 2) == (Move("offer"),)


def test_a_talk_by_hand() -> None:
    t = _talk(skill=1.1, rec=(0.9, 1.2))
    t = engine.play(t, (Move("offer"), Move("open")), CFG)  # 0.5 + 0.3 = 0.8
    assert t.status == "open" and t.answers[0].strength == pytest.approx(0.8)
    t = engine.play(t, (Move("firm_up"),), CFG)  # the price topic's table: +0.2
    assert t.status == "done" and t.answers[1].strength == pytest.approx(0.2)
    total = 0.8 * 1.1 * 0.9 + 0.2 * 1.1 * 1.2
    assert t.outcome == Outcome(
        values=(("score", 0.4), ("share", -0.05)),  # both at their steps
        used=(("firm_up", 1), ("offer", 1), ("open", 1)),
    )
    assert t.outcome is not None and t.outcome.count("offer") == 1
    assert total * 0.4 > 0.4 and -0.1 * total < -0.05
    with pytest.raises(TalkRuleError):
        engine.play(t, (Move("open"),), CFG)


def test_losses_scale_by_the_reflected_factor_and_gain_by_the_public_gain() -> None:
    bad = engine.play(engine.play(_talk(skill=1.2), (Move("firm_up"),), CFG), (), CFG)
    # -0.2 x (0.8 + 1.2 - 1.2) = -0.16, then 0 for the neutral answer
    assert bad.outcome is not None and bad.outcome.value("score") == pytest.approx(-0.16 * 0.4)
    good = engine.replay(_talk(gain=0.5), ((Move("open"),), (Move("neutral"),)), CFG)
    assert good.outcome is not None and good.outcome.value("score") == pytest.approx(
        0.3 * 0.5 * 0.4
    )


def test_personality_factor_scales_its_move() -> None:
    t = Talk(
        kind="deal",
        key=(1,),
        opened_turn=0,
        prompts=PROMPTS[:1],
        hidden=TalkHidden(receptiveness=(1.0,), skill=1.0, traits=(("offer", 1.5),)),
    )
    done = engine.play(t, (Move("offer"),), CFG)
    assert done.answers[0].strength == 0.5  # public: no hidden factor
    assert done.outcome is not None and done.outcome.value("score") == pytest.approx(0.75 * 0.4)


def test_skip_and_replay() -> None:
    t = _talk()
    skipped = engine.skip(t)
    assert skipped.status == "skipped" and skipped.outcome is None
    with pytest.raises(TalkRuleError):
        engine.skip(skipped)
    rounds = ((Move("open"),), (Move("soften"),))
    assert engine.replay(t, rounds, CFG) == engine.play(
        engine.play(t, rounds[0], CFG), rounds[1], CFG
    )
    assert engine.fixed_rounds(t, (Move("open"),)) == ((Move("open"),), (Move("open"),))
    assert engine.used(engine.replay(t, rounds, CFG), ("open", "soften")) == 2


def test_the_hidden_draws_stay_out_of_the_view() -> None:
    assert hidden_names(TalkHidden) == {"receptiveness", "skill", "traits"}
    with pytest.raises(HiddenValueError):
        check_public(_talk())
    check_public(TalkView.of(_talk()))
    assert not hasattr(TalkView.of(_talk()), "hidden")
    m = _meeting()
    with pytest.raises(HiddenValueError):
        check_public(m)
    check_public(meetings.MeetingView.of(m))


def test_config_refuses_what_the_engine_cannot_bound() -> None:
    base = KIND.model_dump()
    for change in (
        {"moves": ("open", "offer")},  # no neutral
        {"effects": {**KIND.effects, "open": 1.5}},  # outside [-1, 1]
        {"effects": {"open": 0.1, "neutral": 0}},  # a move without an effect
        {"requires": {"ghost": "x"}},  # a rule for a move outside the set
        {"requires": {"neutral": "x"}},
        {"outputs": {}},
        {"prompts": [0, 2]},
        {"prompts": [1.5, 2]},
    ):
        with pytest.raises(ValidationError):
            TalkKind.model_validate({**base, **change})
    with pytest.raises(ValidationError):
        Output(points=1, step=0)
    with pytest.raises(ValidationError):
        Band(lo=2, hi=1)
    assert Band.model_validate([1, 2]).clamp(5) == 2


def test_bounds_recheck_an_outcome() -> None:
    ok = Outcome(values=(("score", 0.4), ("share", -0.05)), used=(("open", 1),))
    assert bounds.checked(ok, KIND) is ok
    for bad in (
        Outcome(values=(("score", 0.41),), used=()),
        Outcome(values=(("ghost", 0.1),), used=()),
        Outcome(values=(), used=(("ghost", 1),)),
        Outcome(values=(("score", float("nan")),), used=()),
    ):
        with pytest.raises(InvalidDataError):
            bounds.checked(bad, KIND)
    assert bounds.bounded(0.123456, 0.1) == 0.1 and bounds.bounded(-0.00004, 1) == -0.0
    assert bounds.limits(KIND) == {"score": 0.4, "share": 0.05}


def test_skill_and_trait_factors() -> None:
    band = Band(lo=0.8, hi=1.2)
    assert opening.skill_factor({"talk": 20, "lead": 20}, {"talk": 0.5, "lead": 0.5}, band) == 1.2
    assert opening.skill_factor({}, {"talk": 1.0}, band) == 0.8
    assert opening.skill_factor({"talk": 10.5}, {"talk": 1.0}, band) == pytest.approx(1.0)
    f = opening.trait_factors({"greed": 20}, {"offer": ("greed", 0.5), "open": ("pride", 1)}, band)
    assert f == (("offer", 1.2), ("open", 1.0))  # clamped to the band; a missing trait is 1


def test_opening_draws_on_the_callers_stream_in_a_fixed_order() -> None:
    rng = RngFactory(42, StreamTable.build({"talk": 20}))
    gen = rng.stream(5, "talk", 1)
    t = opening.open_talk(gen, CFG, "deal", (1,), 5, PROMPTS, 1.0, delegated=True)
    again = opening.open_talk(
        rng.stream(5, "talk", 1), CFG, "deal", (1,), 5, PROMPTS, 1.0, delegated=True
    )
    assert t == again and t.status == "open" and t.opened_turn == 5
    # by hand on the same stream: the count, the delegate's draw, the receptiveness
    g = rng.stream(5, "talk", 1)
    n = int(g.integers(2, 3, endpoint=True))
    skill = min(1.2, max(0.8, 1.0 + (1.2 - 0.8) * 0.25 * (2 * float(g.random()) - 1)))
    rec = tuple(0.8 + (1.2 - 0.8) * float(g.random()) for _ in range(n))
    assert len(t.prompts) == n and t.hidden.skill == skill and t.hidden.receptiveness == rec
    assert [p.n for p in t.prompts] == list(range(n))
    # pinned (SC-0002's derivation never changes)
    assert (n, round(skill, 6), tuple(round(r, 6) for r in rec)) == PINNED
    with pytest.raises(InvalidDataError):
        opening.open_talk(gen, CFG, "deal", (1,), 5, (), 1.0)


PINNED = (3, 1.089111, (1.19145, 1.198495, 0.84711))

MKIND = MeetingKind(
    moves=("commit", "explain", "defer", "neutral"),
    topics=("growth", "risk"),
    effects={"commit": 0.5, "explain": 0.3, "defer": -0.2, "neutral": 0},
    problem_effects={"commit": 0.2, "explain": 0.4, "defer": -0.5, "neutral": 0},
    cites=("explain",),
    item_points=4,
    spill=0.25,
    step=3,
    priority_weight=0.5,
    items=[2, 2],
)
MCFG = MeetingsConfig(
    skill=[0.8, 1.2],
    receptiveness=[0.9, 1.1],
    priority_noise=0.2,
    max_moves=2,
    kinds={"board": MKIND},
)


def _meeting() -> meetings.Meeting:
    items = (
        meetings.Item(0, 0, "growth", "Growth", "How fast?", facts=("up 10%",)),
        meetings.Item(1, 1, "risk", "Risk", "What could go wrong?", problem=True),
    )
    return meetings.Meeting(
        kind="board",
        key=(1,),
        opened_turn=0,
        parties=(11, 12),
        items=items,
        hidden=meetings.MeetingHidden(
            priorities=((0.75, 0.25), (0.5, 0.5)), receptiveness=(1.0, 1.0), skill=1.0
        ),
    )


def test_a_meeting_by_hand() -> None:
    m = meetings.play_item(_meeting(), (Move("commit"), Move("explain", 0)), MCFG)  # 0.8
    m = meetings.play_item(m, (Move("defer"),), MCFG)  # a problem item: -0.5
    assert m.status == "done" and m.outcome is not None
    # party 0 asked the first: relevance 1 + 0.5 (2 x 0.75 - 1) = 1.25; the second at spill,
    # relevance 1 + 0.5 (2 x 0.25 - 1) = 0.75
    d0 = 0.8 * 4 * 1.25 + (-0.5) * 4 * 0.25 * 0.75
    d1 = 0.8 * 4 * 0.25 * 1.0 + (-0.5) * 4 * 1.0
    assert m.outcome.deltas == ((11, 3.0), (12, round(d1, 4)))  # party 11 at its step
    assert d0 > 3 and m.outcome.delta(12) == pytest.approx(d1)
    bounds.checked_deltas(m.outcome.deltas, MKIND)
    with pytest.raises(InvalidDataError):
        bounds.checked_deltas(((11, 3.5),), MKIND)
    with pytest.raises(TalkRuleError):
        meetings.play_item(m, (), MCFG)
    assert meetings.skip(_meeting()).status == "skipped"


def test_opening_a_meeting_draws_in_a_fixed_order() -> None:
    rng = RngFactory(7, StreamTable.build({"meet": 21}))
    items = _meeting().items
    m = meetings.open_meeting(
        rng.stream(2, "meet"),
        MCFG,
        "board",
        (9,),
        2,
        (11, 12),
        items,
        1.0,
        ((0.6, 0.4), (0.5, 0.5)),
    )
    g = rng.stream(2, "meet")
    n = int(g.integers(2, 2, endpoint=True))
    pri = [meetings.draw_priorities(g, b, 0.2) for b in ((0.6, 0.4), (0.5, 0.5))]
    rec = tuple(0.9 + (1.1 - 0.9) * float(g.random()) for _ in range(2))
    assert len(m.items) == n and m.hidden.priorities == tuple(pri) and m.hidden.receptiveness == rec
    assert all(sum(p) == pytest.approx(1.0) for p in m.hidden.priorities)
    for bad in (
        {"parties": ()},
        {"base_priorities": ((1.0, 0.0),)},
        {"base_priorities": ((1.0,), (1.0,))},
    ):
        args = {"parties": (11, 12), "base_priorities": ((0.6, 0.4), (0.5, 0.5)), **bad}
        with pytest.raises(InvalidDataError):
            meetings.open_meeting(
                np.random.default_rng(0),
                MCFG,
                "board",
                (9,),
                2,
                args["parties"],
                items,
                1.0,
                args["base_priorities"],
            )
    assert meetings.draw_priorities(np.random.default_rng(1), (0.0, 0.0), 0.1) == (0.5, 0.5)
