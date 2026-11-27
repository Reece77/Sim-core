# SC-0004: The multi-book, multi-currency ledger

**Status:** accepted (2026-11-27; plan 2.4 item 2) · **Release:** 0.1.0 · **Extends:** TST ADR-0003, PT ADR PT-0003

## Decision

1. **Books are declared data.** `Book(code, prefix, owner)`; a `Chart` holds a game's books and bridges. An account belongs to the book with the longest matching prefix; exactly one book has prefix "" (the default). PT declares its firm book, personal `9` and client money `C`; TST its company book and personal `9`; Plaza `clean` and `dirty`.
2. **An entry belongs to one book** (`LedgerEntry.book`) and every line's account must be in it: `Chart.check` refuses anything else, as PT's ledger already did for `9` and `C`. `apply_entries` checks every entry against the chart.
3. **Currency is a dimension of every line** (`LedgerLine.currency`, default `USD`), balances are keyed `(entity, account, currency)`, and an entry balances within each currency. A single-currency game never names one.
4. **Bridges.** `BookBridge(code, from_book, to_book, from_account, from_contra, to_account, to_contra, leakage_bp)`; `bridge_transfer` returns two linked entries, the sending one for the whole amount and the receiving one for the amount less leakage (half to even, kept on the sending side). PT's bill paid from client money and Plaza's laundering are bridges.
5. **Translation.** `translate` converts one entity's balances to a reporting currency at exact rational rates, rounding each account once and putting each book's residual into its declared translation account, so every translated book still sums to zero. `ReportingUnit` names an entity's functional currency. PT-M19's world framework builds on this in a minor release of sim-core.
6. Reporting dimensions are `dims` on a line (sorted name-value pairs): PT's practice and office, TST's division.

## Consequences

- TST and PT rename `company_id`/`firm_id` to `entity_id`, put their dimensions in `dims`, and key balances by currency (`docs/adoption.md`).
- Integer minor units only: the money guard (SC-0010) scans the core for float arithmetic on money.
