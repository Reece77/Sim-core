# SC-0013: Currencies, conversion and the monthly translation of foreign books

**Status:** accepted (2026-11-28; PT-M19, sub-task 2) · **Release:** 0.3.0 · **Extends:** SC-0004

## Context

SC-0004 made currency a dimension of every ledger line (balances keyed by entity, account and currency; every entry balances within each currency) and gave `translate`, which converts one entity's balances at one set of rates. Partner Track's world framework (PT-M19) keeps each office's books in its own currency and reports the firm in US dollars each month: income and expenses at the month's average rate, the balance sheet at the closing rate, the difference in a translation reserve (IAS 21; ASC 830). `translate` alone cannot do that: it has one rate per currency and no memory of the rates at which net assets arrived. Plaza and TST may later keep foreign books too (a casino abroad; TST's v6 regions), so the mechanism is general.

## Decision

1. **Currencies are data.** `Currency(code, minor_units)` and a `CurrencyTable` with the reporting currency. Amounts stay integer minor units of their own currency (two decimals for most, none for the yen). Rates are exact rationals, reporting units per unit, as `translate` takes them.
2. **Conversion rounds once, half to even:** `to_reporting`, `from_reporting` and `convert` (through the rates, with the minor units' scale).
3. **Flows at the period's average rate:** `translate_flows` gives one entity's movements on chosen accounts (a game's income and expenses) in the reporting currency, each (account, currency) total converted once.
4. **The balance sheet at the closing rate, with a translation reserve.** A `TranslationHistory` holds, per entity, book and foreign currency, the historical reporting value of the net assets held in that currency: each period's change in them (the sum of the period's lines on net-asset accounts) at that period's average rate (`roll_history`). `consolidate` shows the reporting currency's balances as they are, foreign net-asset balances at the closing rate, the foreign currency's other balances (equity, income, expenses, intra-entity positions) gathered at their history on a declared historical account, and the reserve (closing value less history) on a declared reserve account. Every book still sums to zero; which accounts are net assets is the game's predicate.
5. **Pure and additive.** Nothing in 0.2 changes; no stream is added; the core still has no game nouns. A single-currency game never imports the module.

## Consequences

- A minor release (an interface is added). No consumer's results move: every fixture consumer's golden files and `tests/determinism/` are unchanged.
- Partner Track (PT-M19) adopts sim-core's entry type (`entity_id`, `dims`), balances keyed by currency (PT-M19a's cuts 1-2) and this module in the same milestone, with one recorded re-record of its golden snapshots and state cache (its CHANGELOG).
- Hedging, intra-period spot rates and per-account historical rates for equity are out (a later minor if a game needs them).
