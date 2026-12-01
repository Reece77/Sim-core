"""The multi-book, multi-currency ledger (SC-0004): examples. Properties are in
tests/property/test_ledger_props.py."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from simcore.kernel.errors import BookError, UnbalancedEntryError
from simcore.kernel.ledger import (
    SINGLE_BOOK,
    Book,
    BookBridge,
    Chart,
    LedgerEntry,
    LedgerLine,
    account_balance,
    apply_entries,
    bridge_transfer,
    translate,
)

THREE = Chart(
    books=(Book("main", ""), Book("personal", "9", "person"), Book("held", "C", "third_party")),
    bridges=(BookBridge("pay", "held", "main", "C1000", "C2000", "1000", "1200"),),
)


def entry(*lines: tuple[str, int], book: str = "", currency: str = "USD") -> LedgerEntry:
    return LedgerEntry(1, 1, "m", tuple(LedgerLine(a, v, currency) for a, v in lines), book=book)


def test_an_entry_must_balance_in_int_minor_units() -> None:
    with pytest.raises(UnbalancedEntryError, match="does not balance"):
        entry(("1000", 5), ("4000", -4))
    with pytest.raises(UnbalancedEntryError, match="two lines"):
        LedgerEntry(1, 1, "m", (LedgerLine("1000", 0),))
    with pytest.raises(UnbalancedEntryError, match="int"):
        LedgerEntry(1, 1, "m", (LedgerLine("1000", 1.0), LedgerLine("4000", -1)))  # type: ignore[arg-type]


def test_an_entry_balances_within_each_currency() -> None:
    LedgerEntry(
        1,
        1,
        "fx",
        (
            LedgerLine("1000", 5, "USD"),
            LedgerLine("4000", -5, "USD"),
            LedgerLine("1010", 9, "MXN"),
            LedgerLine("4000", -9, "MXN"),
        ),
    )
    with pytest.raises(UnbalancedEntryError, match="MXN"):
        LedgerEntry(1, 1, "fx", (LedgerLine("1000", 5, "USD"), LedgerLine("4000", -5, "MXN")))


def test_accounts_belong_to_the_longest_prefix_and_entries_stay_in_one_book() -> None:
    assert THREE.book_of("1000").code == "main"
    assert THREE.book_of("9100").code == "personal"
    assert THREE.book_of("C1000").code == "held"
    apply_entries({}, [entry(("9100", 5), ("9900", -5), book="personal")], THREE)
    with pytest.raises(BookError, match="belongs to book personal"):
        apply_entries({}, [entry(("1000", 5), ("9900", -5))], THREE)
    with pytest.raises(BookError, match="belongs to book main"):
        apply_entries({}, [entry(("C1000", 5), ("4000", -5), book="held")], THREE)


def test_a_chart_has_at_most_one_default_book_and_valid_bridges() -> None:
    # 0.4: every book may have a prefix; the default is then named (or there is none), and
    # an account no prefix claims is refused rather than falling into a default book.
    with pytest.raises(BookError, match="unique"):
        Chart(books=(Book("a", ""), Book("b", "")))
    with pytest.raises(BookError, match="not a book"):
        Chart(books=(Book("a", "1"), Book("b", "2")), default_book="c")
    with pytest.raises(BookError, match="so it is the default"):
        Chart(books=(Book("a", ""), Book("b", "2")), default_book="b")
    with pytest.raises(BookError, match="at least one book"):
        Chart(books=())
    with pytest.raises(BookError, match="unique"):
        Chart(books=(Book("a", ""), Book("a", "9")))
    with pytest.raises(BookError, match="not in book"):
        Chart(
            books=(Book("a", ""), Book("b", "9")),
            bridges=(BookBridge("x", "a", "b", "9", "1", "2", "3"),),
        )


def test_a_chart_without_an_empty_prefix_refuses_unclaimed_accounts() -> None:
    named = Chart(books=(Book("clean", "C"), Book("dirty", "D")), default_book="clean")
    assert named.has_default and named.default.code == "clean"
    entry = LedgerEntry.transfer(turn=0, entity_id=1, memo="m", debit="C1", credit="C2", amount=5)
    assert apply_entries({}, [entry], named) == {(1, "C1", "USD"): 5, (1, "C2", "USD"): -5}
    stray = LedgerEntry.transfer(turn=0, entity_id=1, memo="m", debit="X1", credit="C2", amount=5)
    with pytest.raises(BookError, match="no book for X1"):
        apply_entries({}, [stray], named)
    bare = Chart(books=(Book("clean", "C"), Book("dirty", "D")))
    assert not bare.has_default
    with pytest.raises(BookError, match="no default book"):
        apply_entries({}, [entry], bare)
    assert apply_entries({}, [replace(entry, book="clean")], bare)[(1, "C1", "USD")] == 5
    # the empty-prefix chart is unchanged: it is its own default and catches every account
    assert Chart(books=(Book("main", ""), Book("p", "9"))).book_of("X1").code == "main"


def test_a_bridge_is_two_linked_entries_with_leakage_on_the_sending_side() -> None:
    leaky = Chart(
        books=(Book("clean", ""), Book("dirty", "D")),
        bridges=(BookBridge("wash", "dirty", "clean", "D1000", "D6000", "1000", "4100", 1500),),
    )
    t = bridge_transfer(leaky, "wash", turn=3, entity_id=1, memo="w", amount=10_001, link="w-3")
    assert t.sent.book == "dirty" and t.received.book == "clean"
    assert t.sent.link == t.received.link == "w-3"
    assert t.leaked == 1500  # 15% of 10,001 rounded half to even
    assert sum(ln.amount for ln in t.received.lines if ln.amount > 0) == 10_001 - 1500
    balances = apply_entries({}, [t.sent, t.received], leaky)
    assert account_balance(balances, 1, "D1000") == -10_001
    assert account_balance(balances, 1, "1000") == 8_501


def test_single_book_games_see_no_change() -> None:
    e = LedgerEntry.transfer(turn=0, entity_id=1, memo="m", debit="1000", credit="4000", amount=7)
    assert apply_entries({}, [e], SINGLE_BOOK) == {(1, "1000", "USD"): 7, (1, "4000", "USD"): -7}


def test_translation_balances_each_book_and_leaves_the_input_alone() -> None:
    balances = {
        (1, "1000", "MXN"): 1_000,
        (1, "1010", "USD"): 333,
        (1, "3000", "MXN"): -1_000,
        (1, "3010", "USD"): -333,
        (1, "C1000", "MXN"): 9,  # 9/17 -> 1, twice, against -18/17 -> -1: a residual of 1
        (1, "C1010", "MXN"): 9,
        (1, "C2000", "MXN"): -18,
        (2, "1000", "USD"): 5,
    }
    before = dict(balances)
    out = translate(
        THREE,
        balances,
        1,
        {"MXN": Fraction(1, 17)},
        "USD",
        {"main": "3900", "held": "C3900", "personal": "9390"},
    )
    assert balances == before
    for book in ("main", "held"):
        assert sum(v for (b, _), v in out.items() if b == book) == 0
    assert out[("main", "1010")] == 333  # the reporting currency translates as itself
    assert out[("main", "1000")] == 59  # 1000 / 17 = 58.8 -> 59
    assert out[("held", "C3900")] == -1  # the rounding, in the book's translation account
    with pytest.raises(BookError, match="translation account"):
        translate(
            THREE, balances, 1, {"MXN": Fraction(1, 17)}, "USD", {"main": "3900", "held": "3900"}
        )
