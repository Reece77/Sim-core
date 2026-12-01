"""Currencies, conversion and the monthly translation of foreign books (SC-0013): examples,
each fixture consumer's chart, and Hypothesis properties of the consolidation."""

from __future__ import annotations

from fractions import Fraction

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.kernel.currency import (
    EMPTY_HISTORY,
    Currency,
    CurrencyTable,
    TranslationHistory,
    consolidate,
    convert,
    from_reporting,
    roll_history,
    to_reporting,
    translate_flows,
)
from simcore.kernel.errors import BookError
from simcore.kernel.ledger import (
    Book,
    Chart,
    LedgerEntry,
    LedgerLine,
    apply_entries,
)
from tests.consumers import plaza_like, pt_like, tst_like

TABLE = CurrencyTable(
    "USD", (Currency("EUR"), Currency("GBP"), Currency("JPY", 0), Currency("USD"))
)
CHART = Chart(books=(Book("main", ""), Book("held", "C", "third_party")))
NET_ASSETS = {"1000", "1500", "2500", "C1000", "C2000"}


def is_net_asset(account: str) -> bool:
    return account in NET_ASSETS


HIST = {"main": "3900", "held": "C3900"}
RESERVE = {"main": "3950", "held": "C3950"}


def line(account: str, amount: int, currency: str = "USD") -> LedgerLine:
    return LedgerLine(account, amount, currency)


# --- currencies and conversion -------------------------------------------------------------


def test_minor_units_scale_conversion() -> None:
    rates = {"JPY": Fraction(1, 150), "GBP": Fraction(127, 100)}
    assert to_reporting(TABLE, rates, "JPY", 15_000) == 10_000  # ¥15,000 = $100.00
    assert from_reporting(TABLE, rates, "JPY", 10_000) == 15_000
    assert to_reporting(TABLE, rates, "GBP", 100) == 127  # £1.00 = $1.27
    assert convert(TABLE, rates, 100, "GBP", "JPY") == 190  # £1 = ¥190.5, half to even
    assert convert(TABLE, rates, 12_345, "USD", "USD") == 12_345
    assert to_reporting(TABLE, rates, "USD", 7) == 7


def test_conversion_rounds_half_to_even_once() -> None:
    rates = {"GBP": Fraction(1, 2)}
    assert to_reporting(TABLE, rates, "GBP", 1) == 0  # 0.5 -> 0
    assert to_reporting(TABLE, rates, "GBP", 3) == 2  # 1.5 -> 2
    assert to_reporting(TABLE, rates, "GBP", -3) == -2


def test_table_and_rates_are_checked() -> None:
    with pytest.raises(BookError):
        CurrencyTable("USD", (Currency("GBP"),))
    with pytest.raises(BookError):
        CurrencyTable("USD", (Currency("USD"), Currency("USD")))
    with pytest.raises(BookError):
        Currency("XXX", 7)
    with pytest.raises(BookError):
        to_reporting(TABLE, {}, "GBP", 1)
    with pytest.raises(BookError):
        to_reporting(TABLE, {"GBP": Fraction(0)}, "GBP", 1)
    with pytest.raises(BookError):
        TABLE.get("CHF")


# --- translation of flows and of the balance sheet ----------------------------------------


def _month() -> tuple[LedgerEntry, ...]:
    return (
        # head office funds the branch with £1,000 (an intra-entity position at historical value)
        LedgerEntry(
            0,
            1,
            "fund",
            (
                line("3800", 127_000),
                line("1000", -127_000),
                line("1000", 100_000, "GBP"),
                line("3800", -100_000, "GBP"),
            ),
        ),
        # the branch earns £500 and pays £200
        LedgerEntry(0, 1, "fees", (line("1000", 50_000, "GBP"), line("4000", -50_000, "GBP"))),
        LedgerEntry(0, 1, "pay", (line("5000", 20_000, "GBP"), line("1000", -20_000, "GBP"))),
    )


def test_flows_translate_at_the_average_rate() -> None:
    entries = _month()
    pnl = translate_flows(
        TABLE,
        entries,
        {"GBP": Fraction(127, 100)},
        entity_id=1,
        accounts=lambda a: a[0] in "45",
    )
    assert pnl == {"4000": -63_500, "5000": 25_400}


def test_consolidation_shows_the_reserve_after_a_fall() -> None:
    entries = _month()
    balances = apply_entries({}, entries, CHART)
    hist = roll_history(
        CHART, TABLE, EMPTY_HISTORY, entries, {"GBP": Fraction(127, 100)}, is_net_asset
    )
    # net assets: £1,300 of cash, historically $1,651.00
    assert hist.value(1, "main", "GBP") == 165_100
    out = consolidate(
        CHART,
        TABLE,
        balances,
        1,
        {"GBP": Fraction(110, 100)},  # sterling falls to $1.10
        hist,
        is_net_asset,
        historical_account=HIST,
        reserve_account=RESERVE,
    )
    assert out.net_assets == {"GBP": 143_000}
    assert out.reserve == {"GBP": 143_000 - 165_100}  # a loss of $221.00
    assert out.lines[("main", "1000")] == -127_000 + 143_000
    assert out.lines[("main", "3900")] == -165_100
    assert out.lines[("main", "3950")] == 22_100
    assert sum(out.lines.values()) == 0
    assert out.total_reserve == -22_100


def test_a_reporting_currency_entity_is_unchanged() -> None:
    entries = (LedgerEntry(0, 7, "x", (line("1000", 500), line("4000", -500))),)
    balances = apply_entries({}, entries, CHART)
    out = consolidate(
        CHART,
        TABLE,
        balances,
        7,
        {},
        EMPTY_HISTORY,
        is_net_asset,
        historical_account=HIST,
        reserve_account=RESERVE,
    )
    assert out.lines == {("main", "1000"): 500, ("main", "4000"): -500}
    assert out.reserve == {} and out.net_assets == {}


def test_a_book_without_its_accounts_is_refused() -> None:
    entries = _month()
    balances = apply_entries({}, entries, CHART)
    with pytest.raises(BookError):
        consolidate(
            CHART,
            TABLE,
            balances,
            1,
            {"GBP": Fraction(1)},
            EMPTY_HISTORY,
            is_net_asset,
            historical_account={},
            reserve_account=RESERVE,
        )


@pytest.mark.parametrize("consumer", [pt_like, tst_like, plaza_like])
def test_each_consumer_chart_consolidates(consumer: object) -> None:
    """Every fixture consumer's chart takes a foreign currency in its default book."""
    chart: Chart = consumer.CHART  # type: ignore[attr-defined]
    default = chart.default.code
    accounts = sorted(
        a for a in ("1000", "1100", "3000", "4000", "5000") if chart.book_of(a).code == default
    )
    cash, equity = accounts[0], "3000"
    entries = (
        LedgerEntry(0, 1, "a", (line(cash, 900, "EUR"), line(equity, -900, "EUR"))),
        LedgerEntry(0, 1, "b", (line(cash, 400), line(equity, -400))),
    )
    balances = apply_entries({}, entries, chart)
    na = {cash}.__contains__
    hist = roll_history(chart, TABLE, EMPTY_HISTORY, entries, {"EUR": Fraction(11, 10)}, na)
    out = consolidate(
        chart,
        TABLE,
        balances,
        1,
        {"EUR": Fraction(12, 10)},
        hist,
        na,
        historical_account={default: "3900"},
        reserve_account={default: "3950"},
    )
    assert out.reserve == {"EUR": 1080 - 990}
    assert sum(out.lines.values()) == 0


# --- properties ----------------------------------------------------------------------------

ACCOUNTS = {
    "": ("1000", "1500", "2500", "3000", "3800", "4000", "5000"),
    "held": ("C1000", "C2000"),
}
rates = st.fractions(min_value=Fraction(1, 200), max_value=Fraction(3)).map(
    lambda f: f.limit_denominator(10_000)
)


@st.composite
def month(draw: st.DrawFn) -> tuple[LedgerEntry, ...]:
    out = []
    for _ in range(draw(st.integers(0, 6))):
        book = draw(st.sampled_from(sorted(ACCOUNTS)))
        currency = draw(st.sampled_from(["USD", "GBP", "JPY", "EUR"]))
        accts = ACCOUNTS[book]
        lines = [
            LedgerLine(draw(st.sampled_from(accts)), draw(st.integers(-(10**9), 10**9)), currency)
            for _ in range(draw(st.integers(1, 3)))
        ]
        lines.append(
            LedgerLine(draw(st.sampled_from(accts)), -sum(ln.amount for ln in lines), currency)
        )
        out.append(LedgerEntry(0, draw(st.integers(1, 2)), "p", tuple(lines), book=book))
    return tuple(out)


def _rates(draw_rates: list[Fraction]) -> dict[str, Fraction]:
    return dict(zip(("GBP", "JPY", "EUR"), draw_rates, strict=True))


@settings(max_examples=150, deadline=None)
@given(
    st.lists(st.tuples(month(), st.lists(rates, min_size=3, max_size=3)), max_size=6),
    st.lists(rates, min_size=3, max_size=3),
)
def test_consolidation_reconciles(
    months: list[tuple[tuple[LedgerEntry, ...], list[Fraction]]], closing_list: list[Fraction]
) -> None:
    """Every book sums to zero; each foreign net-asset line is its balance at the closing rate;
    the reserve is the net assets at closing less their history; the reporting currency's own
    balances are unchanged."""
    balances: dict[tuple[int, str, str], int] = {}
    history: TranslationHistory = EMPTY_HISTORY
    for entries, avg in months:
        balances = apply_entries(balances, entries, CHART)
        history = roll_history(CHART, TABLE, history, entries, _rates(avg), is_net_asset)
    closing = _rates(closing_list)
    for entity in (1, 2):
        out = consolidate(
            CHART,
            TABLE,
            balances,
            entity,
            closing,
            history,
            is_net_asset,
            historical_account=HIST,
            reserve_account=RESERVE,
        )
        for book in CHART.books:
            assert sum(v for (b, _), v in out.lines.items() if b == book.code) == 0
        at_closing: dict[str, int] = {}
        for (eid, account, currency), amount in balances.items():
            if eid != entity or currency == "USD" or not is_net_asset(account):
                continue
            at_closing[currency] = at_closing.get(currency, 0) + to_reporting(
                TABLE, closing, currency, amount
            )
        for currency, value in at_closing.items():
            hist = sum(history.value(entity, b.code, currency) for b in CHART.books)
            assert out.reserve.get(currency, 0) == value - hist
        usd_only = {k: v for k, v in balances.items() if k[0] == entity and k[2] == "USD" and v}
        for (_, account, _), amount in usd_only.items():
            if account not in NET_ASSETS and account not in {"3900", "3950", "C3900", "C3950"}:
                assert out.lines.get((CHART.book_of(account).code, account), 0) == amount
