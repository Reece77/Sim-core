# SC-0015: Hiring's phases and actions behind a recruiting-context provider

**Status:** accepted (2026-12-01; SC-2c) · **Release:** 0.4.0

## Context

SC-0012 lifted hiring's models and formulas in 0.2 and cut its phases and actions: they import ten Partner Track domain modules (pay scales, offices, the macro's lateral market, pro bono, rankings, reputation) and read the whole game state. The core may know no game's pay scales, offices or markets, and every draw must stay PT's to the bit.

## Decision

1. **The phases read state through `HiringHolder`.** A protocol for `turn`, sim-core's people and hiring tuples (people, employments, reveals, searches, candidates, offers, person states) and the game's id lookups (`person`, `person_state`, `reveal`, `candidate`, `search`, `offer`, `pending_offer_for`, `employment_of`, `staff`, `staff_ids`, `next_id(kind)`). PT's `GameState` already satisfies it, keeping its memoised lookups and its id rules; a game without its own can inherit `HiringRecords`. Phases write only through `simcore.hiring.records`' upserts.
2. **Everything game-shaped is the recruiting context.** `RecruitingContext[S, E, L]` combines five protocols, each method taking the state so the game may read anything it holds:
   - `PayRules`: the turn-0 start and the entities that run payroll; pay policy; `market_pay` where a person works, `scale_pay`, `starting_salary`, `intake_salary`, `market_bonus`; payroll's `salary_account`, `benefits`, places and `place_of`, and `cost_lines` from the core's `PayrollTally` (so the game writes its own overheads); placement fee, bonus month, severance, policy limits.
   - `MoraleRules`: favoured interests, hours target, sponsor; `extra_morale_terms`, added one at a time after the core's four terms to keep the float order; `morale_factor` (PT's event modifiers), `market_pull` (PT's lateral market), resignation factor and who may resign.
   - `SearchRules`: channel terms, batch closing, level mix, tier weights; `new_person` (the game's generator); `standing` and `pitch_bonus` for offer scores (PT's prestige, rankings and pro bono); the checks on searches, offers and lay-offs; energy.
   - `IntakeRules`: the general form of PT's campus season (intake windows, groups with their stream keys, tiers and counts, expiry, adjusters, trial months, level and knowledge).
   - `HiringBooks[E, L]`: `entry(...)` and `inbox(...)` build the game's own `LedgerEntry` and `LogItem` from plain `Posting`s, so values and types stay the game's.
   - Configuration: the balance sections, `HiringKeys` (attribute, tag and knowledge-action names), `HiringText` (template keys, memos and messages, so "firm" stays PT's word) and `HiringAccounts`.
3. **Streams are the caller's.** Every drawing step takes its stream names (`stream=`, `morale_stream=`, `resign_stream=`); PT passes its own, and no core stream row is added.
4. **Actions** (`open`/`close_search`, `check_candidate`, `scout`, `make`/`withdraw_offer`, `set_pay_policy`, `lay_off`, `spend_energy`, `Outcome`) take explicit fields (`SearchRequest`). The action dataclasses, their payload kinds and the delegate request protocol stay each game's: they are its decision log's vocabulary. The delegate hook's read views (`SearchView`, `CandidateView`, `HireView`) are the core's.

## Consequences

- PT's England and Wales scales, levels, offices, overheads, summer pay and campus calendar become one `PTRecruiting` provider. A local adoption on 0.4 passes PT's golden snapshots and all nine state-cache runs, and its other tests, except PT's own no-copy adoption guard, which flags PT's thin adapters keeping its function names (`resolve_offers`, `payroll`, `spend_energy`, ...). PT's adoption either moves callers onto the core and deletes the adapters, or lists them in its guard: PT's decision.
- No class in PT's digest moves (the models came in 0.2), so `LIFTED` gains nothing.
- Plaza recruits on the same phases with its own provider; a core action set and dispatcher for a game with no saved decision log is a follow-up.
