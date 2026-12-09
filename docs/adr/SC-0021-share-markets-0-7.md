# SC-0021: 0.7, share markets (`simcore.markets`) lifted from Tech Startup Tycoon

**Status:** accepted (PT-M24 lane A, 2026-12-09; Reece named it the only phase-2 session that writes sim-core) · **Release:** 0.7.0 (tagged by CI on the release commit d40ebd4; merged to main in #8) · **Requested by:** Partner Track's PT-M24 (outside capital), sub-task 3: "`sim-core`'s lifted market code"

## Context

Partner Track's PT-M24 needs private equity, a listing, a share price from results and sentiment, dividends, raises and a take-private. Tech Startup Tycoon has all of this in `tst/sim/markets_public/` (TST formulas.md 25, its M13 values). The plan (`docs/sim-core-plan.md` in Reece77/LawGame) names `markets_public/` as a TST module that enters sim-core rather than being ported again. With PT-M24, two games use it, so the rule of two is met.

## Decisions

1. **A new package, `simcore.markets`, with five modules**, the arithmetic of TST's unchanged:
   - `config`: `Bounds`, `MultipleBalance`, `DemandBalance`, `FirstDayBalance`, `SentimentBalance`, `AnalystsBalance` and `EarningsBalance`, keeping only the fields the formulas read. A game whose section has more fields types it with a subclass. New: `DealBalance` (a buyback's premium, a placing's discount, a take-private's premium bounds), in bp, where TST's `CapitalBalance` used floats.
   - `formulas`: every formula of TST's `markets_public/formulas.py` except `demand_word` and `ceo_score`, which read TST-only content (its IPO words and its CEO scopes). New: `premium_price_cents`, `discount_price_cents`, `take_private_premium` (midpoint plus z quarter-spans, clamped; the caller draws z), `earnings_multiple` and `revenue_multiple`. A test pins every lifted formula to TST's own output, computed with TST's module at its M13 values.
   - `register`: TST's cap table (`finance/captable.py`) made generic. A `Holding` is (kind, holder id, shares), and holder kinds and their order are the game's. Operations: `issue`, `transfer`, `cancel`, `share_bp` and `split_by_shares`, which hands out every unit (rounded down by shares, with the remainder one unit at a time to the largest holdings).
   - `quote`: a listed entity's month-end price. `Quote` holds `sentiment` and `value_cents` as `hidden_field`s (TST 25.8). `month_step` draws one standard normal from the generator the caller passes, moves sentiment as TST's AR(1), re-reads value from the game's `Fundamentals`, and prices V_f / shares x S. Also `jumped` (an earnings jump) and `with_shares` (a placing or a buyback).
   - `offering`: TST's IPO pricing steps 3-5 (new shares, offer price, book demand from one draw, the first day's return, gross and fee) as `price_offering(Terms, climate, gen, ...)`.
2. **One extension point, the `Fundamentals` protocol** (`run_rate_cents`, `growth`, `margin`). TST's would be ARR. PT's is the last twelve months' fees and profit. Plaza's is whatever it trades on. No existing protocol gains a member (SC-0019 decision 1). All three fixture consumers exercise it (`tests/consumers/test_markets.py`).
3. **Not lifted:** who may list, when and why, and the events around it: TST's IPO chain (banks, the S-1, the roadshow, pulls), analysts' guidance and consensus, activists and takeovers, its board seats, and its buyback and dividend actions. These read TST's state, stages and content; each game keeps its own. A second caller for any of them would bring it into a later release.
4. **No stream is added.** The core draws only on the generator it is given (rule 3). A game names its own stream for each call site.
5. **Lifted, so listed** in `simcore._lifted` under 0.7.0: the package and its five modules. TST's no-copy guard reads that list at TST's own pin, so TST, which pins v0.3.0, is unaffected until it adopts 0.7 (SC-0018). `test_lifted` adds `simcore.markets` to the packages whose every module must be listed.
6. **The automation, founder and family lift (SC-0020 part B) is not in 0.7.** It waits for its second caller, Plaza's PL-M17/M18, and takes the next minor release after this one. That keeps SC-0020's reasoning; only the release number moves.

## Consequences

- A minor release (an interface is added). No consumer's results move: nothing existing changes, `tests/determinism/` and every fixture consumer's golden files are unchanged, and the downstream jobs run each game's `main` at its pin.
- Partner Track adopts 0.7 in PT-M24 and builds its listing, private equity and take-private on `simcore.markets`. Tech Startup Tycoon may replace `markets_public`'s formulas with these whenever it adopts 0.7, and its results do not move (the pinned-value test).
