"""The multi-book, multi-currency double-entry ledger (TST ADR-0003, PT ADR PT-0003; SC-0004).

Debits are positive, credits negative, amounts are integer minor units (cents). From PT's
`ledger.py` at `0329497`, which already refused an entry mixing its main book with the
personal (`9`) or third-party money (`C`) book; here the books are declared data:

- a `Book` is a code and an account prefix; a `Chart` holds one game's books, and an account
  belongs to the book with the longest matching prefix (exactly one book has prefix "" and
  takes every other account);
- every entry belongs to one book, and every line's account must be in it: an entry that
  touches two books is refused;
- every entry balances **within each currency** it uses; a single-currency game never names
  a currency (`DEFAULT_CURRENCY`);
- movement between books is a declared `BookBridge`: two linked entries, one in each book,
  with any leakage kept on the sending side;
- `translate` turns one entity's balances into a reporting currency at exact rational rates,
  putting the rounding into a declared translation account so each book still sums to zero.

Accounts and their meanings stay each game's (its chart of accounts data).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Final

from simcore.kernel.errors import BookError, UnbalancedEntryError
from simcore.kernel.money import BP_DENOMINATOR, Cents, pct_of, round_half_even

type AccountCode = str
type CurrencyCode = str
# (entity_id, account, currency) -> balance in that currency's minor units
type LedgerBalances = Mapping[tuple[int, AccountCode, CurrencyCode], Cents]

DEFAULT_CURRENCY: Final = "USD"


@dataclass(frozen=True, slots=True)
class Book:
    code: str  # "main", "personal", "held_for_others", ...
    prefix: str  # account prefix; "" for the default book
    owner: str = "entity"  # whose book it is: "entity", "person", "third_party", ...


@dataclass(frozen=True, slots=True)
class BookBridge:
    """A declared way for money to leave one book and arrive in another.

    The sending entry credits `from_account` (the sending book's asset) and debits
    `from_contra` with the whole amount; the receiving entry debits `to_account` and credits
    `to_contra` with the amount less `leakage_bp` of it. The two share a link id.

    The leakage is fixed per bridge (SC-0022): a game whose leakage varies by channel declares
    one bridge per channel, and a fee that varies by actor is the game's, posted before the
    bridge (PL-M4 decision 2)."""

    code: str
    from_book: str
    to_book: str
    from_account: AccountCode
    from_contra: AccountCode
    to_account: AccountCode
    to_contra: AccountCode
    leakage_bp: int = 0


@dataclass(frozen=True, slots=True)
class LedgerLine:
    account: AccountCode
    amount: Cents  # debit positive, credit negative
    currency: CurrencyCode = DEFAULT_CURRENCY
    dims: tuple[tuple[str, str | int], ...] = ()  # reporting dimensions, sorted by name


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    turn: int
    entity_id: int
    memo: str
    lines: tuple[LedgerLine, ...]
    book: str = ""  # the book's code; "" = the chart's default book
    link: str | None = None  # a bridge's shared id

    def __post_init__(self) -> None:
        if len(self.lines) < 2:
            raise UnbalancedEntryError(f"entry {self.memo!r} needs at least two lines")
        totals: dict[str, int] = {}
        for line in self.lines:
            if isinstance(line.amount, bool) or not isinstance(line.amount, int):
                raise UnbalancedEntryError(
                    f"entry {self.memo!r}: amount for {line.account} must be int minor units"
                )
            totals[line.currency] = totals.get(line.currency, 0) + line.amount
        for currency, total in sorted(totals.items()):
            if total != 0:
                raise UnbalancedEntryError(
                    f"entry {self.memo!r} does not balance in {currency}: lines sum to {total}"
                )

    @classmethod
    def transfer(
        cls,
        *,
        turn: int,
        entity_id: int,
        memo: str,
        debit: AccountCode,
        credit: AccountCode,
        amount: Cents,
        book: str = "",
        currency: CurrencyCode = DEFAULT_CURRENCY,
    ) -> LedgerEntry:
        """A two-line entry moving `amount` from the credit account to the debit account."""
        return cls(
            turn=turn,
            entity_id=entity_id,
            memo=memo,
            lines=(LedgerLine(debit, amount, currency), LedgerLine(credit, -amount, currency)),
            book=book,
        )


@dataclass(frozen=True, slots=True)
class Chart:
    """One game's books and bridges.

    The default book (the one an entry naming book `""` posts to) is the book with the empty
    prefix, which then catches every account no other prefix claims. 0.4: a chart may instead
    give every book a prefix and name its default with `default_book`, or name none; then an
    account no prefix claims is refused (a mistyped account cannot fall silently into a book),
    and without `default_book` every entry must name its book."""

    books: tuple[Book, ...]
    bridges: tuple[BookBridge, ...] = ()
    default_book: str | None = None  # 0.4: the default's code, when no book has prefix ""
    _by_prefix: tuple[tuple[str, Book], ...] = field(default=(), repr=False, compare=False)

    def __post_init__(self) -> None:
        codes = [b.code for b in self.books]
        prefixes = [b.prefix for b in self.books]
        if not self.books:
            raise BookError("a chart needs at least one book")
        if len(set(codes)) != len(codes) or len(set(prefixes)) != len(prefixes):
            raise BookError("book codes and prefixes must be unique")
        empty = [b.code for b in self.books if b.prefix == ""]
        if self.default_book is not None:
            if self.default_book not in codes:
                raise BookError(f"default book {self.default_book!r} is not a book")
            if empty and empty[0] != self.default_book:
                raise BookError(
                    f"book {empty[0]} has the empty prefix, so it is the default, "
                    f"not {self.default_book}"
                )
        ordered = tuple(sorted(((b.prefix, b) for b in self.books), key=lambda pb: -len(pb[0])))
        object.__setattr__(self, "_by_prefix", ordered)
        for bridge in self.bridges:
            if bridge.from_book == bridge.to_book:
                raise BookError(f"bridge {bridge.code}: from and to are the same book")
            if not 0 <= bridge.leakage_bp <= BP_DENOMINATOR:
                raise BookError(f"bridge {bridge.code}: leakage must be 0..10000 bp")
            pairs = (
                (bridge.from_account, bridge.from_book),
                (bridge.from_contra, bridge.from_book),
                (bridge.to_account, bridge.to_book),
                (bridge.to_contra, bridge.to_book),
            )
            for account, book in pairs:
                if self.book_of(account).code != book:
                    raise BookError(f"bridge {bridge.code}: {account} is not in book {book}")

    @property
    def has_default(self) -> bool:
        return self.default_book is not None or any(b.prefix == "" for b in self.books)

    @property
    def default(self) -> Book:
        for b in self.books:
            if b.prefix == "" or b.code == self.default_book:
                return b
        raise BookError("this chart has no default book: an entry must name its book")

    def book(self, code: str) -> Book:
        if code == "":
            return self.default
        for b in self.books:
            if b.code == code:
                return b
        raise BookError(f"unknown book {code!r}")

    def book_of(self, account: AccountCode) -> Book:
        for prefix, book in self._by_prefix:
            if account.startswith(prefix):
                return book
        raise BookError(f"no book for {account}: no book's prefix matches it")

    def bridge(self, code: str) -> BookBridge:
        for b in self.bridges:
            if b.code == code:
                return b
        raise BookError(f"unknown bridge {code!r}")

    def check(self, entry: LedgerEntry) -> None:
        """Refuse an entry with a line outside its own book."""
        book = self.book(entry.book)
        for line in entry.lines:
            if self.book_of(line.account) is not book:
                raise BookError(
                    f"entry {entry.memo!r} is in book {book.code} but {line.account} belongs to "
                    f"book {self.book_of(line.account).code}"
                )


SINGLE_BOOK: Final = Chart(books=(Book("main", ""),))


def apply_entries(
    balances: LedgerBalances, entries: Iterable[LedgerEntry], chart: Chart = SINGLE_BOOK
) -> dict[tuple[int, AccountCode, CurrencyCode], Cents]:
    """Return a new balance mapping with the entries posted (each checked against `chart`).
    The input is not modified."""
    result = dict(balances)
    for entry in entries:
        chart.check(entry)
        for line in entry.lines:
            key = (entry.entity_id, line.account, line.currency)
            result[key] = result.get(key, 0) + line.amount
    return result


def account_balance(
    balances: LedgerBalances,
    entity_id: int,
    account: AccountCode,
    currency: CurrencyCode = DEFAULT_CURRENCY,
) -> Cents:
    return balances.get((entity_id, account, currency), 0)


@dataclass(frozen=True, slots=True)
class BridgeTransfer:
    sent: LedgerEntry
    received: LedgerEntry
    leaked: Cents


def bridge_transfer(
    chart: Chart,
    code: str,
    *,
    turn: int,
    entity_id: int,
    memo: str,
    amount: Cents,
    link: str,
    currency: CurrencyCode = DEFAULT_CURRENCY,
) -> BridgeTransfer:
    """The two linked entries of a declared bridge. `amount` > 0 leaves the sending book;
    `amount - leakage` arrives (leakage rounded half to even)."""
    bridge = chart.bridge(code)
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise BookError(f"bridge {code}: amount must be positive int minor units")
    leaked = pct_of(amount, bridge.leakage_bp)
    arrived = amount - leaked
    sent = LedgerEntry(
        turn=turn,
        entity_id=entity_id,
        memo=memo,
        lines=(
            LedgerLine(bridge.from_contra, amount, currency),
            LedgerLine(bridge.from_account, -amount, currency),
        ),
        book=bridge.from_book,
        link=link,
    )
    lines = (
        (
            LedgerLine(bridge.to_account, arrived, currency),
            LedgerLine(bridge.to_contra, -arrived, currency),
        )
        if arrived
        else ()
    )
    if not lines:
        raise BookError(f"bridge {code}: nothing arrives after leakage")
    received = LedgerEntry(
        turn=turn, entity_id=entity_id, memo=memo, lines=lines, book=bridge.to_book, link=link
    )
    chart.check(sent)
    chart.check(received)
    return BridgeTransfer(sent, received, leaked)


# --- Currencies (the dimension PT-M19's world framework extends) --------------------------


@dataclass(frozen=True, slots=True)
class ReportingUnit:
    entity_id: int
    functional_currency: CurrencyCode


def translate(
    chart: Chart,
    balances: LedgerBalances,
    entity_id: int,
    rates: Mapping[CurrencyCode, Fraction],
    reporting: CurrencyCode,
    translation_account: Mapping[str, AccountCode],
) -> dict[tuple[str, AccountCode], Cents]:
    """One entity's balances in `reporting` minor units, by (book code, account).

    Each balance is converted at its currency's exact rate (reporting units per unit; the
    reporting currency's own rate is 1), rounded half to even once. The rounding left in a
    book goes to that book's `translation_account`, so each translated book sums to zero as
    the untranslated one does. The input is not modified."""
    out: dict[tuple[str, AccountCode], Cents] = {}
    for (eid, account, currency), amount in sorted(balances.items()):
        if eid != entity_id or amount == 0:
            continue
        rate = Fraction(1) if currency == reporting else rates[currency]
        if rate <= 0:
            raise BookError(f"rate for {currency} must be positive")
        value = round_half_even(amount * rate.numerator, rate.denominator)
        key = (chart.book_of(account).code, account)
        out[key] = out.get(key, 0) + value
    for book in chart.books:
        residual = sum(v for (b, _), v in out.items() if b == book.code)
        if residual:
            cta = translation_account.get(book.code)
            if cta is None or chart.book_of(cta) is not book:
                raise BookError(f"book {book.code} needs a translation account in the book")
            key = (book.code, cta)
            out[key] = out.get(key, 0) - residual
    return {k: v for k, v in sorted(out.items()) if v}
