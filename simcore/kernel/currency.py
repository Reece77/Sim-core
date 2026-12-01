"""Currencies, conversion and the monthly translation of foreign books (SC-0013).

SC-0004 made currency a dimension of every ledger line and gave `translate`, which converts
one entity's balances at one set of rates. A game whose entity keeps books in several
currencies and reports in one also needs:

- **currencies with their minor units** (`Currency`, `CurrencyTable`): integer minor units per
  currency (two decimals for most, none for the yen), and `convert`, exact, rounded half to
  even once;
- **the period's flows at the period's average rate** (`translate_flows`): income and expenses
  in the reporting currency;
- **the balance sheet at the closing rate, with a translation reserve** (`TranslationHistory`,
  `roll_history`, `consolidate`): the net assets an entity holds in each foreign currency are
  shown at the closing rate, and the difference from their historical value (each period's
  change in net assets at that period's average rate, summed) is the translation reserve, so
  the consolidated books still sum to zero.

Rates are exact rationals in **reporting units per unit** of each currency, as `translate`
takes them (the reporting currency's own rate is 1). Which accounts are net assets (an asset
or a liability, translated at the closing rate) and which carry historical value (equity,
income, expenses and any intra-entity position) is each game's chart, passed in as a
predicate.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Final

from simcore.kernel.errors import BookError
from simcore.kernel.ledger import (
    AccountCode,
    Chart,
    CurrencyCode,
    LedgerBalances,
    LedgerEntry,
)
from simcore.kernel.money import DECIMAL_BASE, Cents, round_half_even

type Rates = Mapping[CurrencyCode, Fraction]  # reporting units per unit of each currency
type IsNetAsset = Callable[[AccountCode], bool]

DEFAULT_MINOR_UNITS: Final = 2  # ISO 4217: most currencies have two decimals


@dataclass(frozen=True, slots=True)
class Currency:
    code: CurrencyCode  # ISO 4217
    minor_units: int = DEFAULT_MINOR_UNITS  # decimals: 2 for USD, 0 for JPY

    def __post_init__(self) -> None:
        if not 0 <= self.minor_units <= 4:  # tunable-exempt: ISO 4217's range
            raise BookError(f"{self.code}: minor units must be 0..4")


@dataclass(frozen=True, slots=True)
class CurrencyTable:
    """The currencies a game uses, with its reporting currency."""

    reporting: CurrencyCode
    currencies: tuple[Currency, ...]  # sorted by code

    def __post_init__(self) -> None:
        codes = [c.code for c in self.currencies]
        if len(set(codes)) != len(codes):
            raise BookError("currency codes must be unique")
        if self.reporting not in codes:
            raise BookError(f"the reporting currency {self.reporting} is not in the table")

    def get(self, code: CurrencyCode) -> Currency:
        for c in self.currencies:
            if c.code == code:
                return c
        raise BookError(f"unknown currency {code!r}")

    def scale(self, code: CurrencyCode) -> Fraction:
        """Reporting minor units per one minor unit of `code` at a rate of 1."""
        return Fraction(
            DECIMAL_BASE ** self.get(self.reporting).minor_units,
            DECIMAL_BASE ** self.get(code).minor_units,
        )


def _rate(table: CurrencyTable, rates: Rates, code: CurrencyCode) -> Fraction:
    if code == table.reporting:
        return Fraction(1)
    rate = rates.get(code)
    if rate is None:
        raise BookError(f"no rate for {code}")
    if rate <= 0:
        raise BookError(f"rate for {code} must be positive")
    return rate


def to_reporting(table: CurrencyTable, rates: Rates, code: CurrencyCode, amount: int) -> Cents:
    """`amount` minor units of `code` in reporting minor units, rounded half to even once."""
    exact = amount * _rate(table, rates, code) * table.scale(code)
    return round_half_even(exact.numerator, exact.denominator)


def from_reporting(table: CurrencyTable, rates: Rates, code: CurrencyCode, amount: int) -> int:
    """`amount` reporting minor units in minor units of `code`, rounded half to even once."""
    exact = Fraction(amount) / (_rate(table, rates, code) * table.scale(code))
    return round_half_even(exact.numerator, exact.denominator)


def convert(
    table: CurrencyTable, rates: Rates, amount: int, source: CurrencyCode, target: CurrencyCode
) -> int:
    """`amount` minor units of `source` in minor units of `target`, through the exact rates,
    rounded half to even once."""
    if source == target:
        return amount
    into = _rate(table, rates, source) * table.scale(source)
    out_of = _rate(table, rates, target) * table.scale(target)
    exact = amount * into / out_of  # money-exact: Fraction (exact; rounded once below)
    return round_half_even(exact.numerator, exact.denominator)


def translate_flows(
    table: CurrencyTable,
    entries: Iterable[LedgerEntry],
    average: Rates,
    *,
    entity_id: int,
    accounts: Callable[[AccountCode], bool],
) -> dict[AccountCode, Cents]:
    """The period's movements on `accounts` (income and expenses, typically) for one entity,
    in reporting minor units: each currency's total by account converted once at the period's
    average rate."""
    native: dict[tuple[AccountCode, CurrencyCode], int] = {}
    for entry in entries:
        if entry.entity_id != entity_id:
            continue
        for line in entry.lines:
            if accounts(line.account):
                key = (line.account, line.currency)
                native[key] = native.get(key, 0) + line.amount
    out: dict[AccountCode, Cents] = {}
    for (account, currency), amount in sorted(native.items()):
        if amount:
            out[account] = out.get(account, 0) + to_reporting(table, average, currency, amount)
    return {k: v for k, v in sorted(out.items()) if v}


@dataclass(frozen=True, slots=True)
class TranslationHistory:
    """For each (entity, book, foreign currency): the historical value, in reporting minor
    units, of the net assets the entity holds in that currency in that book (every period's
    change at that period's average rate, summed). Sorted by (entity, book, currency)."""

    rows: tuple[tuple[int, str, CurrencyCode, Cents], ...] = ()

    def value(self, entity_id: int, book: str, currency: CurrencyCode) -> Cents:
        for eid, b, code, v in self.rows:
            if eid == entity_id and b == book and code == currency:
                return v
        return 0


EMPTY_HISTORY: Final = TranslationHistory()


def roll_history(
    chart: Chart,
    table: CurrencyTable,
    history: TranslationHistory,
    entries: Iterable[LedgerEntry],
    average: Rates,
    is_net_asset: IsNetAsset,
) -> TranslationHistory:
    """`history` after a period's entries: each entity's change in net assets in each foreign
    currency (the sum of its net-asset lines in that currency) at the period's average rate,
    rounded once per (entity, currency)."""
    moved: dict[tuple[int, str, CurrencyCode], int] = {}
    for entry in entries:
        for line in entry.lines:
            if line.currency != table.reporting and is_net_asset(line.account):
                key = (entry.entity_id, chart.book_of(line.account).code, line.currency)
                moved[key] = moved.get(key, 0) + line.amount
    if not any(moved.values()):
        return history
    values = {(eid, b, code): v for eid, b, code, v in history.rows}
    for (eid, b, code), amount in sorted(moved.items()):
        if amount:
            values[(eid, b, code)] = values.get((eid, b, code), 0) + to_reporting(
                table, average, code, amount
            )
    rows = tuple((e, b, c, v) for (e, b, c), v in sorted(values.items()))
    return replace(history, rows=rows)


@dataclass(frozen=True, slots=True)
class Consolidated:
    """One entity's books in the reporting currency at a period's end.

    `lines` are (book code, account) -> reporting minor units: the reporting currency's
    balances as they are, foreign net-asset balances at the closing rate, and each foreign
    currency's historical-value accounts gathered into `historical_account` at their history.
    `reserve` is the translation reserve by currency (closing value of the net assets less
    their history), posted to `reserve_account`, summed over books. Each book of `lines` sums
    to zero."""

    lines: dict[tuple[str, AccountCode], Cents]
    reserve: dict[CurrencyCode, Cents]  # summed over books
    net_assets: dict[CurrencyCode, Cents]  # each foreign currency's net assets at closing

    @property
    def total_reserve(self) -> Cents:
        return sum(self.reserve.values())


def consolidate(
    chart: Chart,
    table: CurrencyTable,
    balances: LedgerBalances,
    entity_id: int,
    closing: Rates,
    history: TranslationHistory,
    is_net_asset: IsNetAsset,
    *,
    historical_account: Mapping[str, AccountCode],
    reserve_account: Mapping[str, AccountCode],
) -> Consolidated:
    """`entity_id`'s books in the reporting currency at `closing` rates (see `Consolidated`).

    Foreign balances on accounts that are not net assets carry no rate of their own: their
    reporting value is the currency's history (with the sign of equity: the negative of the net
    assets' history), placed on the book's `historical_account`; the reserve balances the book.
    History is kept per book, so a currency held in two books is translated in each.
    `historical_account` and `reserve_account` name, per book that holds a foreign currency,
    the accounts they go to (both in that book). The input is not modified."""
    lines: dict[tuple[str, AccountCode], Cents] = {}
    foreign_na: dict[tuple[str, CurrencyCode], int] = {}
    for (eid, account, currency), amount in sorted(balances.items()):
        if eid != entity_id or amount == 0:
            continue
        book = chart.book_of(account).code
        if currency == table.reporting:
            lines[(book, account)] = lines.get((book, account), 0) + amount
        elif is_net_asset(account):
            value = to_reporting(table, closing, currency, amount)
            lines[(book, account)] = lines.get((book, account), 0) + value
            foreign_na[(book, currency)] = foreign_na.get((book, currency), 0) + value
    pairs = sorted(
        {(chart.book_of(a).code, c) for (e, a, c) in balances if e == entity_id}
        | {(b, c) for e, b, c, _ in history.rows if e == entity_id}
    )
    reserve: dict[CurrencyCode, Cents] = {}
    net_assets: dict[CurrencyCode, Cents] = {}
    for book, currency in pairs:
        if currency == table.reporting:
            continue
        at_closing = foreign_na.get((book, currency), 0)
        hist = history.value(entity_id, book, currency)
        if at_closing == 0 and hist == 0:
            continue
        for name, mapping in (("historical", historical_account), ("reserve", reserve_account)):
            acct = mapping.get(book)
            if acct is None or chart.book_of(acct).code != book:
                raise BookError(f"book {book} needs a {name} account in the book")
        net_assets[currency] = net_assets.get(currency, 0) + at_closing
        reserve[currency] = reserve.get(currency, 0) + at_closing - hist
        h_key = (book, historical_account[book])
        r_key = (book, reserve_account[book])
        lines[h_key] = lines.get(h_key, 0) - hist
        lines[r_key] = lines.get(r_key, 0) - (at_closing - hist)
    for declared in chart.books:
        if sum(v for (b, _), v in lines.items() if b == declared.code) != 0:
            # unreachable: the reporting currency's own balances sum to zero by entry, and each
            # foreign (book, currency) nets to zero above
            raise BookError(f"book {declared.code} does not sum to zero after consolidation")
    return Consolidated(
        lines={k: v for k, v in sorted(lines.items()) if v},
        reserve={k: v for k, v in sorted(reserve.items()) if v},
        net_assets={k: v for k, v in sorted(net_assets.items()) if v},
    )
