"""Guards 5, 6 and 10 (plan section 6) as Hypothesis properties: the ledger, attribute
clamps, cases, governing bodies, and the state codec."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.cases import CaseKind, OutcomeDef, ResponseDef, StageDef, advance, open_case, respond
from simcore.governance import Body, Member, Motion, succeed, tally, with_confidence
from simcore.kernel.errors import BookError, UnbalancedEntryError
from simcore.kernel.ledger import (
    Book,
    BookBridge,
    Chart,
    LedgerEntry,
    LedgerLine,
    apply_entries,
    bridge_transfer,
    translate,
)
from simcore.kernel.money import pct_of
from simcore.kernel.rng import RngFactory, StreamTable
from simcore.kernel.scale import ATTR_MAX, ATTR_MIN, clamp_ability, clamp_attr, clamp_morale
from simcore.state.codec import decode, encode

CHART = Chart(
    books=(Book("main", ""), Book("personal", "9"), Book("other", "D")),
    bridges=(BookBridge("b", "other", "main", "D1000", "D6000", "1000", "4100", 1500),),
)
ACCOUNTS = {
    "main": ("1000", "1200", "4000", "5000"),
    "personal": ("9100", "9900"),
    "other": ("D1000", "D4000"),
}
amounts = st.integers(-(10**12), 10**12)


@st.composite
def entries(draw: st.DrawFn) -> LedgerEntry:
    book = draw(st.sampled_from(sorted(ACCOUNTS)))
    currency = draw(st.sampled_from(["USD", "MXN", "GBP"]))
    accts = ACCOUNTS[book]
    lines = [
        LedgerLine(draw(st.sampled_from(accts)), draw(amounts), currency)
        for _ in range(draw(st.integers(1, 4)))
    ]
    lines.append(
        LedgerLine(draw(st.sampled_from(accts)), -sum(ln.amount for ln in lines), currency)
    )
    return LedgerEntry(
        0, draw(st.integers(1, 3)), "p", tuple(lines), book=book if book != "main" else ""
    )


@given(st.lists(entries(), max_size=20))
def test_balances_sum_to_zero_per_entity_book_and_currency(es: list[LedgerEntry]) -> None:
    balances = apply_entries({}, es, CHART)
    groups: dict[tuple[int, str, str], int] = {}
    for (eid, account, currency), v in balances.items():
        key = (eid, CHART.book_of(account).code, currency)
        groups[key] = groups.get(key, 0) + v
    assert all(v == 0 for v in groups.values())
    assert all(type(v) is int for v in balances.values())


@given(entries(), st.sampled_from(["1000", "9100", "D1000"]), st.integers(1, 10**9))
def test_a_line_from_another_book_is_refused(e: LedgerEntry, foreign: str, amount: int) -> None:
    own = CHART.book(e.book)
    if CHART.book_of(foreign) is own:
        return
    bad = LedgerEntry(
        0,
        1,
        "x",
        (
            *e.lines,
            LedgerLine(foreign, amount, e.lines[0].currency),
            LedgerLine(e.lines[0].account, -amount, e.lines[0].currency),
        ),
        book=e.book,
    )
    with pytest.raises(BookError):
        apply_entries({}, [bad], CHART)


@given(st.lists(st.integers(-(10**9), 10**9), min_size=1, max_size=5))
def test_an_unbalanced_entry_is_refused(vals: list[int]) -> None:
    if sum(vals) == 0:
        vals = [*vals, 1]
    lines = tuple(LedgerLine("1000", v) for v in vals)
    if len(lines) < 2:
        lines = (*lines, LedgerLine("4000", 0))
    with pytest.raises(UnbalancedEntryError):
        LedgerEntry(0, 1, "x", lines)


@given(st.integers(1, 10**13))
def test_a_bridge_balances_links_and_conserves(amount: int) -> None:
    t = bridge_transfer(CHART, "b", turn=0, entity_id=1, memo="m", amount=amount, link="L")
    assert t.sent.link == t.received.link == "L"
    arrived = sum(ln.amount for ln in t.received.lines if ln.amount > 0)
    assert arrived + t.leaked == amount and t.leaked == pct_of(amount, 1500)
    balances = apply_entries({}, [t.sent, t.received], CHART)
    assert sum(v for (_, a, _), v in balances.items() if a.startswith("D")) == 0
    assert sum(v for (_, a, _), v in balances.items() if not a.startswith("D")) == 0


@given(
    st.lists(entries(), max_size=12),
    st.fractions(Fraction(1, 1000), Fraction(1000), max_denominator=10**6),
)
def test_translation_keeps_every_book_balanced(es: list[LedgerEntry], rate: Fraction) -> None:
    balances = apply_entries({}, es, CHART)
    before = dict(balances)
    out = translate(
        CHART,
        balances,
        1,
        {"MXN": rate, "GBP": rate * 2},
        "USD",
        {"main": "3900", "personal": "9390", "other": "D3900"},
    )
    assert balances == before
    for book in ("main", "personal", "other"):
        assert sum(v for (b, _), v in out.items() if b == book) == 0
    usd = {a: v for (eid, a, c), v in balances.items() if eid == 1 and c == "USD" and v}
    for account, v in usd.items():
        others = sum(1 for (eid, a, c) in balances if eid == 1 and a == account and c != "USD")
        if not others:
            assert out.get((CHART.book_of(account).code, account), 0) == v


@given(st.floats(allow_nan=False, allow_infinity=False, width=64))
def test_clamps_keep_scales(x: float) -> None:
    assert ATTR_MIN <= clamp_attr(x) <= ATTR_MAX
    assert 10 <= clamp_ability(x) <= 200
    assert 0 <= clamp_morale(x) <= 100


@given(
    st.lists(st.floats(-50, 50, allow_nan=False), max_size=40), st.floats(1, 20, allow_nan=False)
)
def test_attributes_stay_in_range_through_any_path(deltas: list[float], start: float) -> None:
    """The clamp-on-every-write rule: any sequence of growth or event deltas, clamped at each
    write, stays in [1, 20]."""
    v = clamp_attr(start)
    for d in deltas:
        v = clamp_attr(v + d)
        assert ATTR_MIN <= v <= ATTR_MAX


KIND = CaseKind(
    "k",
    (
        StageDef("a", 1, 3, (ResponseDef("push", 700), ResponseDef("drop", ends_with="dropped"))),
        StageDef("b", 1, 2),
        StageDef("c", 2, 4, (ResponseDef("pull", -900),)),
    ),
    OutcomeDef("w"),
    OutcomeDef("l"),
    (OutcomeDef("dropped"),),
    odds_band_bp=3000,
)
RNG = RngFactory(11, StreamTable.build({"case": 40}))


@settings(max_examples=60)
@given(
    st.integers(0, 10_000),
    st.integers(0, 2**32),
    st.lists(st.sampled_from(["push", "pull", "none"]), max_size=12),
)
def test_cases_show_the_truth_never_skip_and_repeat(
    odds: int, case_id: int, plan: list[str]
) -> None:
    def run() -> list[tuple[int, int, int, int, str | None]]:
        c = open_case(
            KIND,
            case_id=case_id,
            entity_id=1,
            subject_id=1,
            turn=0,
            true_odds_bp=odds,
            gen=RNG.stream(0, "case", case_id),
        )
        trail = []
        for t in range(1, 20):
            move = plan[t % len(plan)] if plan else "none"
            names = [r.name for r in KIND.stages[c.stage_index].responses]
            if c.open and move in names and not any(i == c.stage_index for i, _ in c.responses):
                c = respond(KIND, c, move, t)
            prev = c.stage_index
            c = advance(KIND, c, t, RNG.stream(t, "case", case_id))
            assert c.stage_index - prev in (0, 1)
            assert c.shown_low_bp <= c.true_odds_bp <= c.shown_high_bp
            trail.append(
                (c.stage_index, c.true_odds_bp, c.shown_low_bp, c.shown_high_bp, c.outcome)
            )
        assert not c.open
        return trail

    assert run() == run()


members = st.lists(
    st.tuples(st.integers(0, 50), st.floats(0, 100, allow_nan=False)), min_size=1, max_size=8
)


@given(members, st.integers(1, 10_000), st.permutations(range(8)))
def test_a_vote_is_the_same_for_any_member_order(
    ms: list[tuple[int, float]], threshold: int, perm: list[int]
) -> None:
    rows = [Member(i + 1, w, c) for i, (w, c) in enumerate(ms)]
    order = [p for p in perm if p < len(rows)]
    shuffled = [rows[p] for p in order]
    body = Body(1, "b", tuple(sorted(shuffled, key=lambda m: m.person_id)))
    rng = RngFactory(3, StreamTable.build({"vote": 40}))

    def noise(pid: int) -> float:
        return float(rng.stream(0, "vote", 1, pid).normal(0, 0.5))

    def util(m: Member) -> float:
        return (m.confidence - 50) / 50

    a = tally(Body(1, "b", tuple(rows)), Motion(1, 1, "x", None, threshold, 0), util, noise)
    b = tally(body, Motion(1, 1, "x", None, threshold, 0), util, noise)
    assert (a.status, a.yes_weight, a.no_weight, a.ballots) == (
        b.status,
        b.yes_weight,
        b.no_weight,
        b.ballots,
    )
    cast = a.yes_weight + a.no_weight
    assert (a.status == "passed") == (cast > 0 and a.yes_weight * 10_000 >= threshold * cast)


@given(members, st.lists(st.integers(1, 10), max_size=10), st.integers(-500, 500))
def test_succession_yields_a_leader_or_a_defined_vacancy(
    ms: list[tuple[int, float]], eligible: list[int], turn: int
) -> None:
    body = Body(
        1,
        "b",
        tuple(Member(i + 1, w, c) for i, (w, c) in enumerate(ms)),
        leader_id=None,
        vacant_since=None,
    )
    out = succeed(body, turn, lambda pid: float(pid % 3), eligible=eligible)
    pool = set(eligible) & {m.person_id for m in body.members}
    if pool:
        assert out.leader_id in pool and out.vacant_since is None
    else:
        assert out.leader_id is None and out.vacant_since == turn


@given(members, st.floats(-1000, 1000, allow_nan=False))
def test_confidence_stays_in_range(ms: list[tuple[int, float]], delta: float) -> None:
    body = Body(1, "b", tuple(Member(i + 1, w, c) for i, (w, c) in enumerate(ms)))
    for m in body.members:
        body = with_confidence(body, m.person_id, delta)
    assert all(0.0 <= m.confidence <= 100.0 for m in body.members)


@dataclass(frozen=True, slots=True)
class Row:
    a: int
    b: float
    c: str | None
    d: tuple[int, ...]


@given(
    st.builds(
        Row,
        st.integers(),
        st.floats(allow_nan=False),
        st.none() | st.text(),
        st.tuples(st.integers()),
    )
)
def test_the_codec_round_trips_bit_for_bit(row: Row) -> None:
    back = decode(Row, encode(row))
    assert back == row and float.hex(back.b) == float.hex(row.b)
