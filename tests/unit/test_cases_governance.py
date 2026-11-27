"""Guard 10 (plan section 6; SC-0007): cases and governing bodies, by example. Properties are
in tests/property/test_cases_governance_props.py."""

from __future__ import annotations

import pytest

from simcore.cases import (
    CaseKind,
    OutcomeDef,
    ResponseDef,
    StageDef,
    advance,
    case_view,
    open_case,
    respond,
)
from simcore.governance import (
    Body,
    Member,
    Motion,
    ballot_noise,
    confidence_utility,
    remove_leader,
    succeed,
    tally,
    with_confidence,
)
from simcore.kernel.errors import InvalidCaseError, InvalidMotionError
from simcore.kernel.rng import RngFactory, StreamTable

KIND = CaseKind(
    key="k",
    stages=(
        StageDef(
            "one", 1, 3, (ResponseDef("settle", ends_with="settled"), ResponseDef("fight", 1000))
        ),
        StageDef("two", 2, 2),
    ),
    win=OutcomeDef("won"),
    lose=OutcomeDef("lost"),
    settled=(OutcomeDef("settled"),),
    odds_band_bp=2000,
    warn_months=1,
)
RNG = RngFactory(3, StreamTable.build({"case": 40, "vote": 41}))


def gen(turn: int, case_id: int = 1):  # type: ignore[no-untyped-def]
    return RNG.stream(turn, "case", case_id)


def test_a_case_runs_its_stages_in_order_then_draws_an_outcome() -> None:
    case = open_case(
        KIND, case_id=1, entity_id=1, subject_id=2, turn=0, true_odds_bp=6000, gen=gen(0)
    )
    assert case.shown_low_bp <= 6000 <= case.shown_high_bp
    assert case.shown_high_bp - case.shown_low_bp == 2000
    seen = [case.stage_index]
    turn = 1
    while case.open:
        case = advance(KIND, case, turn, gen(turn))
        seen.append(case.stage_index)
        turn += 1
    assert seen == sorted(seen) and set(seen) == {0, 1}
    assert case.outcome in ("won", "lost") and case.closed_turn == turn - 1


def test_responses_shift_odds_or_end_the_case() -> None:
    case = open_case(
        KIND, case_id=1, entity_id=1, subject_id=2, turn=0, true_odds_bp=9500, gen=gen(0)
    )
    fought = respond(KIND, case, "fight", 0)
    assert fought.true_odds_bp == 10_000
    assert fought.shown_low_bp <= 10_000 <= fought.shown_high_bp
    with pytest.raises(InvalidCaseError, match="already answered"):
        respond(KIND, fought, "settle", 0)
    settled = respond(KIND, case, "settle", 1)
    assert settled.outcome == "settled" and not settled.open
    with pytest.raises(InvalidCaseError, match="closed"):
        respond(KIND, settled, "fight", 1)
    with pytest.raises(InvalidCaseError, match="not a response"):
        respond(KIND, case, "plead", 0)


def test_the_view_hides_the_true_odds_and_warns_ahead() -> None:
    case = open_case(
        KIND, case_id=1, entity_id=1, subject_id=2, turn=0, true_odds_bp=4321, gen=gen(0)
    )
    v = case_view(KIND, case, case.stage_until)
    assert not hasattr(v, "true_odds_bp")
    assert v.warned and v.responses == ("settle", "fight")
    assert case_view(KIND, case, case.stage_until - 1).warned is False


def test_seeded_cases_repeat() -> None:
    def run() -> tuple[str | None, int | None]:
        c = open_case(
            KIND, case_id=9, entity_id=1, subject_id=2, turn=0, true_odds_bp=5000, gen=gen(0, 9)
        )
        for t in range(1, 12):
            c = advance(KIND, c, t, gen(t, 9))
        return c.outcome, c.closed_turn

    assert run() == run()


def test_case_kinds_are_checked() -> None:
    with pytest.raises(InvalidCaseError):
        CaseKind("x", (), OutcomeDef("w"), OutcomeDef("l"))
    with pytest.raises(InvalidCaseError):
        CaseKind("x", (StageDef("s", 2, 1),), OutcomeDef("w"), OutcomeDef("l"))
    with pytest.raises(InvalidCaseError, match="unknown outcome"):
        CaseKind(
            "x",
            (StageDef("s", 1, 1, (ResponseDef("r", ends_with="nope"),)),),
            OutcomeDef("w"),
            OutcomeDef("l"),
        )


BODY = Body(
    1,
    "board",
    tuple(Member(p, w, c) for p, w, c in ((1, 4, 20.0), (2, 3, 80.0), (3, 2, 50.0), (4, 1, 10.0))),
    leader_id=2,
)


def test_a_tally_is_exact_in_integer_weights() -> None:
    m = tally(
        BODY,
        Motion(1, 1, "remove_leader", 2, 5000, 0),
        lambda m: 1.0 if m.confidence < 50 else -1.0,
        lambda p: 0.0,
    )
    assert (m.status, m.yes_weight, m.no_weight) == ("passed", 5, 5)  # 50% meets 5000 bp
    m2 = tally(
        BODY,
        Motion(2, 1, "remove_leader", 2, 5001, 0),
        lambda m: 1.0 if m.confidence < 50 else -1.0,
        lambda p: 0.0,
    )
    assert m2.status == "failed"
    with pytest.raises(InvalidMotionError, match="already"):
        tally(BODY, m, lambda m: 0.0, lambda p: 0.0)
    fixed = tally(
        BODY, Motion(3, 1, "x", None, 10_000, 0), lambda m: 1.0, lambda p: 0.0, fixed={4: False}
    )
    assert dict(fixed.ballots)[4] is False and fixed.status == "failed"


def test_noise_is_keyed_by_motion_and_member() -> None:
    a = ballot_noise(RNG, 5, "vote", 7, 3, 1.0)
    assert a == ballot_noise(RNG, 5, "vote", 7, 3, 1.0)
    assert a != ballot_noise(RNG, 5, "vote", 7, 4, 1.0)


def test_removal_and_succession() -> None:
    m = tally(
        BODY, Motion(1, 1, "remove_leader", 2, 5000, 0), confidence_utility(-1.0), lambda p: 0.0
    )
    assert m.status == "passed"
    vacant = remove_leader(BODY, m, 4)
    assert vacant.leader_id is None and vacant.vacant_since == 4
    filled = succeed(vacant, 5, {1: 3.0, 3: 9.0, 4: 9.0}.get, eligible=(1, 3, 4, 99))  # type: ignore[arg-type]
    assert filled.leader_id == 3 and filled.vacant_since is None  # tie 3/4 -> lower id
    nobody = succeed(vacant, 5, lambda p: 0.0, eligible=())
    assert nobody.leader_id is None and nobody.vacant_since == 4
    with pytest.raises(InvalidMotionError):
        remove_leader(BODY, Motion(9, 1, "elect", None, 5000, 0, "passed"), 1)


def test_confidence_is_clamped_and_bodies_are_checked() -> None:
    b = with_confidence(BODY, 2, 500.0)
    assert b.member(2).confidence == 100.0
    assert with_confidence(BODY, 4, -500.0).member(4).confidence == 0.0
    with pytest.raises(InvalidMotionError):
        with_confidence(BODY, 99, 1.0)
    with pytest.raises(InvalidMotionError, match="sorted"):
        Body(1, "b", (Member(2, 1), Member(1, 1)))
    with pytest.raises(InvalidMotionError, match="threshold"):
        Motion(1, 1, "x", None, 0, 0)
