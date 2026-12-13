"""1.1 (SC-0023): `simcore.talks` invariants. Whatever moves are claimed (any string, any fact,
any count) and whatever the hidden draws, an answer's public strength lies in -1..1, every
output and every party's change lies within its step, the outcome passes `bounds.checked`, and a
replay of the claimed moves gives the same talk."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.talks import bounds, engine, meetings
from simcore.talks.models import Move, Talk, TalkHidden
from tests.unit.test_talks import CFG, KIND, MCFG, MKIND, PROMPTS

NAMES = st.sampled_from((*KIND.moves, *MKIND.moves, "ghost", "", "NEUTRAL", "offer "))
moves = st.lists(st.builds(Move, NAMES, st.one_of(st.none(), st.integers(-3, 3))), max_size=6).map(
    tuple
)
factor = st.floats(0.0, 3.0, allow_nan=False)


@settings(max_examples=300)
@given(
    rounds=st.lists(moves, min_size=3, max_size=3),
    rec=st.lists(factor, min_size=3, max_size=3),
    skill=st.floats(0.5, 1.5),
    trait=factor,
    gain=factor,
    flags=st.lists(st.sampled_from(("can_offer", "other")), max_size=2),
)
def test_a_talk_never_leaves_its_bounds(
    rounds: list[tuple[Move, ...]],
    rec: list[float],
    skill: float,
    trait: float,
    gain: float,
    flags: list[str],
) -> None:
    talk = Talk(
        kind="deal",
        key=(1,),
        opened_turn=0,
        prompts=PROMPTS,
        hidden=TalkHidden(receptiveness=tuple(rec), skill=skill, traits=(("offer", trait),)),
        flags=tuple(flags),
        gain=gain,
    )
    done = engine.replay(talk, tuple(rounds), CFG)
    assert done.status == "done" and done.outcome is not None
    for a in done.answers:
        assert -1 <= a.strength <= 1
        assert 1 <= len(a.moves) <= CFG.max_moves and all(m.kind in KIND.moves for m in a.moves)
    bounds.checked(done.outcome, KIND)
    assert {n for n, _ in done.outcome.values} == set(KIND.outputs)
    assert done == engine.replay(talk, tuple(rounds), CFG)


@settings(max_examples=300)
@given(
    rounds=st.lists(moves, min_size=2, max_size=2),
    rec=st.lists(factor, min_size=2, max_size=2),
    w=st.lists(st.floats(0, 1), min_size=2, max_size=2),
    skill=st.floats(0.5, 1.5),
)
def test_a_meeting_never_leaves_its_bounds(
    rounds: list[tuple[Move, ...]], rec: list[float], w: list[float], skill: float
) -> None:
    base = meetings.MeetingHidden(
        priorities=((w[0], 1 - w[0]), (w[1], 1 - w[1])), receptiveness=tuple(rec), skill=skill
    )
    m = meetings.Meeting(
        kind="board",
        key=(1,),
        opened_turn=0,
        parties=(11, 12),
        items=(
            meetings.Item(0, 0, "growth", "G", "?", facts=("f",)),
            meetings.Item(1, 1, "risk", "R", "?", problem=True),
        ),
        hidden=base,
    )
    done = meetings.replay(m, tuple(rounds), MCFG)
    assert done.outcome is not None and [p for p, _ in done.outcome.deltas] == [11, 12]
    bounds.checked_deltas(done.outcome.deltas, MKIND)
    assert all(-1 <= a.strength <= 1 for a in done.answers)
