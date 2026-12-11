"""Share markets (0.7, SC-0021): an entity's shares, their pricing and their monthly price.

Lifted from TST's `markets_public` (TST formulas.md 25, its M13 values) and generalised for a
second caller, PT's outside capital (PT-M24):

- `config`: the shared YAML schemas (a game's balance file holds them under its own keys);
- `formulas`: pure arithmetic, no state and no draws (draws come in as numbers);
- `register`: a share register (holdings by kind and holder) and splitting an amount by shares;
- `quote`: a listed entity's month-end price, with its hidden value and sentiment, stepped by
  `month_step` from the caller's `Fundamentals` and a stream the caller passes in;
- `offering`: pricing an offering of new shares (a listing, a placing).

A game supplies its fundamentals (run-rate revenue, growth, margin) through the `Fundamentals`
protocol, and keeps its own rules for who may list, when and why.

**Experimental (1.0, SC-0022):** outside the interface freeze (`simcore._experimental`). It may
change in any 1.x minor release, with a CHANGELOG note. It joins the freeze when TST adopts it or
a second game builds on it, once the order of the multiple's clamp and the climate is settled
(PT-M24 decision 10: `value_of` clamps before the climate scales the multiple).
"""
