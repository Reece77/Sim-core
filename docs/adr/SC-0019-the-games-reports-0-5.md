# SC-0019: 0.5, the games' reports; the 1.0 freeze moves to after PL-M7

**Status:** accepted (Reece, 2026-12-03) · **Release:** 0.5.0 · **Amends:** SC-0011 decision 1 (when interfaces freeze)

## Context

Plaza reported five points against `simcore.hiring` at PL-M1b (`docs/tasks/PL-M1b-recruitment-and-morale.md`, "Reported to Reece", and its follow-up on never-hired recruits) and three notes against `simcore.interfaces` at PL-M3a (`docs/reports/PL-M3a-core-interfaces.md`). Reece's brief for 0.5.0 (2026-12-03) takes four of them:

1. hiring: the resignation's end reason comes from the context, not a hard-coded "resigned"; `starting_pay` sets founder energy only if the game tracks it; `SearchRules.check_search` receives the actor;
2. an opt-in rule that retires never-hired recruits after a game-chosen number of months, off by default;
3. `AreaContext` gains game data (or the constructor pattern is documented); `WorkSource` and `WorkItem` docstrings generalised;
4. `hours_ratio`: document whose hours count, or let the context say.

Reece also ruled on 2026-12-01 (0.4.1's CHANGELOG) that TST's requests in Reece77/Sim-core#2 wait for 0.5.0.

The exit test is that every consumer's golden snapshots and state caches are unchanged in the downstream job.

## Decisions

1. **No protocol gains a required member.** PT's and Plaza's recruiting contexts are structural (they do not subclass sim-core's protocols), so a new required method would break both at their pins. Every widening is one of: a dataclass field with a default that keeps 0.4's behaviour; an optional, `runtime_checkable` protocol a context may also implement; or a keyword argument with a default. A game that changes nothing gets 0.4's results to the bit.
2. **End reason:** `HiringText.resign_reason` (default `"resigned"`) is the `Employment.end_reason` that `morale_and_departures` writes. The text is already the context's (`ctx.text`), so the reason "comes from the context" without a new method.
3. **Energy:** a context whose `energy_per_month` is 0 tracks no energy; `starting_pay` then gives founders no energy record. Every game that tracks energy has a positive allowance (PT's balance, every fixture consumer), so nothing else changes. `spend_energy` already skips a person with no energy record.
4. **Actor:** `SearchRequest.actor_id` (default None). `open_search` sets it to the acting person before `check_search` and `on_search_opened` read the request; a request that names a different actor is refused (`InvalidActionError`). `check_search`'s signature is unchanged.
5. **Retiring never-hired recruits:** `simcore.hiring.phases.retire_unhired(state, *, after_months)`, a step the game calls (and so off until it does), with `records.without_people`. A person is retired when their candidate record is `expired` at least `after_months` months ago, no offer was ever made to them, and they hold no employment; their person, candidate, person state and reveals go. Offers and employments are never touched, so no foreign key dangles. The person with the highest id is kept so `max + 1` ids are never reused (SC-0002). It draws nothing and returns the retired ids so the game can drop its own rows.
6. **Area data:** `AreaContext.data: object = None`, filled from `run_areas(..., data=...)`. The machinery does not read it and draws nothing new. Closing over data in a rule's constructor stays supported and is documented, as `WorkSource` implementations do.
7. **Work docstrings:** `WorkSource` and `WorkItem` describe "the items of value an entity takes in this month" (fees for work, a tax, a contract's revenue); `units` is 1 for an item with no measure.
8. **Hours:** `area_worked_tenths(work)` names the default reading (area hours, less unpaid hours, plus credited ones; `other_tenths` never count). A context that also implements `WorkedHoursRule.worked_tenths(work)` decides instead; `hours_ratio` takes `worked_tenths=` and `morale_terms` passes the context's when it has one.
9. **Sim-core#2 (TST M56, M57r-A/B):** `money.times_over` and `money.ceil_div`; `SaveTooNewError` (`code = "save_too_new"`) raised by `Migrator.ensure_current` before any backup for a revision its migrations do not know; `purity.find_violations`/`scan_package(..., allowed=...)`; the money guard's `EXACT_CALLS` gain `times_over` and `round_half_even`, and TST's seventeen review-10 aliases are `REVIEW_10_ALIASES`/`WIDE_ALIASES`, passed with `scan(..., aliases=WIDE_ALIASES)`. The wider aliases are opt-in because on `simcore/` they flag seven scores and attributes named `value` (not money), and a default change would tighten every game's guard at its upgrade.
10. **The 1.0 freeze moves (Reece, 2026-12-03):** interfaces freeze at 1.0 after Plaza's PL-M7, when `EffectType` has a third consumer (PL-M3a exercised neither `EffectType` nor `AreaRule`). Until then they may change in a minor release, as SC-0011 already allows while 0.x.
11. **`automation/`, `founder/` and `family/` move in 0.6, not 0.5.** They are about 6,500 lines in PT. A lift is only shown not to move results by adopting it in a local PT tree with PT's golden snapshots and nine state-cache runs unchanged, as 0.2 and 0.4 did; that work is a release of its own. No consumer needs them before Plaza's v2, and TST's versions have diverged from PT's (plan section 1: 0.08-0.12 of lines shared), so there is no second caller to shape their interfaces yet. 0.5 therefore lifts nothing (`LIFTED` gains `("0.5.0", ())`).

12. **PT's no-copy guard family is deselected whole in the downstream job.** PT-M19c (after 0.4.1) added two checks beside `test_no_lifted_module_has_a_copy_in_ptk`: `test_the_guard_reads_the_lifted_modules_of_pts_pin` and `test_every_homonym_is_live`. Both read the lifted names through `_core_names()`, which asserts that the installed sim-core is PT's pinned version, so every candidate with a new version fails them by construction (on 0.5.0: `('0.5.0', '0.4.0')`). They are adoption checks, enforced in PT at its pin (SC-0018 decision 2), and the job deselects them with that reason. PT's golden snapshots, nine state-cache runs, the rest of `test_core_adoption.py` and `test_core_cases.py` still gate the release.

## Consequences

- No consumer's results move on 0.5.0: every change is additive or behind an opt-in, and the downstream job runs PT, TST and Plaza at their current `main` with the candidate installed.
- Plaza can drop its `_desertions` rename and its energy-record strip by setting `HiringText(resign_reason="deserted")` and keeping `energy_per_month` 0; it can call `retire_unhired` when it chooses, which then moves its own results (its decision, its CHANGELOG).
- TST can delete `money_ext`'s `times_over` and `ceil_div`, its migrator patch and its own purity and money guards in favour of sim-core's.
