# Changelog

Every release says which consumers' results move. A release that moves none is a patch; one that moves any (or changes an interface) is a minor while 0.x (SC-0011). From 1.0, SC-0022 says what a minor may add and what needs 2.0.

## [1.1.0] - 2026-12-13 (SC-0023: conversations)

PT-M28's lift (Reece's brief, 2026-12-12): TST's talks and meeting pattern, made generic, for Partner Track's conversations. This is an additive minor release under SC-0022. **No consumer's results move:**
- nothing that exists changes, and no stream row is added;
- `tests/determinism/` and every fixture consumer's golden files are unchanged;
- the downstream jobs run each consumer at its recorded ref, with 1.1.0 in place of its pin.

### Added

- **`simcore.talks`** (SC-0023), lifted from TST's `tst/sim/talks/` and `tst/sim/meetings/` with the game's kinds turned into data:
  - `config`: `MoveRules`, `TalkKind`, `Output`, `TalksConfig`, `MeetingKind`, `MeetingsConfig` and `Band`;
  - `models`: `Move`, `Prompt`, `Answer`, `Outcome`, `Talk`, the hidden `TalkHidden`, the view `TalkView`, and `TalkRuleError`;
  - `engine`: the move checks, the public and hidden strengths, `play`, `outcome`, `skip`, `replay`, `used` and `fixed_rounds`;
  - `opening`: `skill_factor`, `trait_factors`, the draws and `open_talk`, on a generator the caller passes;
  - `bounds`: `clamp`, `bounded`, `limits`, `checked` and `checked_deltas`;
  - `meetings`: `Item`, `MeetingHidden`, `Meeting`, `MeetingView`, `MeetingOutcome`, `play_item`, `outcome`, `skip`, `replay`, `draw_priorities` and `open_meeting`.
- **Experimental** (`simcore._experimental`): one caller (PT). It is frozen once TST adopts it.
- **`LIFTED`** gains `("1.1.0", ...)` with the package's seven modules.
- **`tests/surface/v1.1.0.json`**: v1.0.0's surface unchanged, with one allowance, `simcore._lifted.LIFTED`'s appended entry.
- **Tests:**
  - `tests/unit/test_talks.py`: hand-worked outcomes, the checks, the views and pinned draws;
  - `tests/property/test_talks.py`: every outcome within its step, for any claimed moves and hidden draws;
  - `tests/consumers/test_talks.py`: the three fixture consumers' own talks and meetings.

### Changed

- **Version 1.1.0.**
- The downstream refs are unchanged (PT `7694fdb`, TST `acc561a`, Plaza `dd9abc6`).

## [1.0.0] - 2026-12-11 (SC-0022: the interface freeze)

Reece's 1.0 (2026-12-03: after Plaza's PL-M7, which merged on 2026-12-10). The interfaces are frozen and the 1.x promise is enforced by a test (SC-0022); the brief is `docs/tasks/sim-core-1.0.md`, approved by Reece on 2026-12-11 with its four defaults. **No consumer's results move:** every change is additive, a typing widening, documentation or a guard that flags fewer lines; `tests/determinism/` and every fixture consumer's golden files are unchanged; the downstream jobs run each consumer's `main` of 2026-12-11 with the candidate (below). Nothing is lifted (`LIFTED` gains `("1.0.0", ())`).

### Added

- **SC-0022 and its enforcement:**
  - `tools/surface.py`: records the frozen public surface, about 1,240 names in 86 modules.
  - `tests/surface/v1.0.0.json`: the surface as recorded.
  - `tests/unit/test_surface.py`: the live code must be compatible with every recorded file of its major and equal to its own minor's. One seeded break per rule must fail, and each permitted change must pass.
  - CI's `check` job fails if a tagged surface file differs from its tag.
- **`simcore._experimental`**: `simcore.markets` and `simcore.interfaces.Hooks` are outside the freeze (Reece 2026-12-11).
- **`simcore.interfaces`** (Plaza's PL-M5a and PL-M7 reports):
  - `Effect.source` (default `""`), `Effect.with_source` and `Effect.param`;
  - `require_param(effect, name, kind)`;
  - `EffectRegistry.check(effect) -> Checked(effect, clamped)` and `clamped_params`.
- **`simcore_testing.money_guard.declared_float_methods`.**
- **Tests:**
  - `tests/unit/test_v10_interfaces.py`, including a mypy `--strict` run of frozen-dataclass implementations of every protocol;
  - `tests/consumers/test_effects_v10.py`: all three fixture consumers' effect types through `check`, `source` and `require_param`.

### Changed

- **Protocol names:** `key` (on `KpiProvider`, `LedgerKpiProvider`, `AreaRule` and `WorkSource`) and `name` (on `EffectType`) are read-only properties. Every existing implementation still conforms, and a frozen dataclass now does too (PL-M7 decision 3).
- **State typing:**
  - `EffectType.apply` and `WorkSource.work` take the game's state root as `Any`;
  - `EffectRegistry.apply` is generic over it;
  - `gather_work` takes a `StateRoot`;
  - the areas (`AreaContext`, `AreaOutcome`, `run_areas`) stay on `CoreState`, as `TurnContext` does. Widening their fields broke Plaza's `mypy --strict` in the exit test (SC-0022 decision 7.6).
- **`clamp_param`** keeps an effect's `source`.
- **The money guard:** `declared_floats` no longer counts methods as float functions, so a protocol's float `max` property does not make the builtin `max(...)` float (TST M67r-A decision 21). Fewer hits, never more.
- **Docstrings state SC-0022's rules:**
  - effects move no money and write no log;
  - params are flat scalars;
  - a KPI band is an index;
  - `run_areas` needs a stream of its own;
  - motion ids are the game's;
  - one bridge per leakage rate;
  - `simcore.markets` is experimental.
- **CI `downstream`:** each consumer's `main` of 2026-12-11:
  - PT `7694fdb`, which pins v0.7.0;
  - TST `acc561a`, which pins v0.6.0 with exact draws;
  - Plaza `dd9abc6`, which pins v0.5.0.
- **CI:**
  - `downstream (Tech Startup Tycoon)` gets 120 minutes, up from 60;
  - `check` fetches tags, to hold released surface files to their tags.
- **Version 1.0.0.** SC-0011 decision 1 is amended by SC-0022.

### Downstream (the exit test, SC-0018)

Each consumer at its `main` of 2026-12-11, with the 1.0.0 candidate installed in place of its pin. CI ran the candidate's library code (run `48713582414`, `3e72922`), and so did a local run with the same tests:

| Consumer (pin) | `main` | Golden snapshots | State cache | Other gates | mypy (local) |
| --- | --- | --- | --- | --- | --- |
| Partner Track (v0.7.0) | `7694fdb` (PT-M27's brief) | unchanged | nine runs unchanged | `test_core_adoption.py` (less the no-copy guard family, SC-0019 decision 12) and `test_core_cases.py` pass. Locally 116 passed, 1 skipped (PT's state-cache re-record test) | clean, 327 files |
| Tech Startup Tycoon (v0.6.0, `exact=True`) | `acc561a` (M67r-A) | unchanged | M30's nine 360-month runs unchanged | M56's stream, kernel, phase and sub-state tests pass (less the two no-copy checks). 115 passed, 1 skipped (the `--update-state-cache` recorder), both in CI and locally. Its own money-guard test passes on 1.0's guard | clean, 999 files |
| Plaza (v0.5.0) | `dd9abc6` (PL-M9a) | unchanged, twice | unchanged, twice | stream tests pass (8 passed in each process); locally its whole suite, less timing and nightly, passes (943) | clean, 153 files |

**The exit test found one break, fixed before release.** The first candidate (`bb92237`) typed `AreaContext.state` and `AreaOutcome.state` as `Any`, and Plaza's `mypy --strict` failed (`rivals_holdings.py:155`, returning `Any` from a function declared `CoreState`). The areas stay typed on `CoreState` (SC-0022 decision 7.6), and a sim-core test now runs that pattern. No result moved in any run.

**CI:**
- TST's downstream job took 59 minutes 21 seconds against its 60-minute limit, because TST draws with `exact=True` since v0.6.0. Its limit is now 120 minutes.
- The surface recorder renders paths relative to the checkout, after CI's first `check` run recorded `money_guard.SIM` as an absolute path.

### Not in this release (1.x candidates, SC-0022 decision 9)

- An opt-in relaxation of the director's severity rule (Plaza PL-M8, PL-M8b).
- An exact `beta` and the libm audit (TST M67r-A follow-up 6; PT).
- The automation, founder and family lift.
- `simcore.markets`' clamp order and its promotion into the freeze.
- Plaza PL-M1b's people leftovers.
- A `simcore_db` row-sync helper.
- PT's risk cases on `Case` and votes on `Body`; core action dataclasses.
- A `TurnContext` generic over the root. It waits for `typing_extensions` to be accepted as a dependency (Reece 2026-12-11).

## [0.7.0] - 2026-12-09 (SC-0021: share markets)

Partner Track's PT-M24 (outside capital) needs Tech Startup Tycoon's share market, so this release lifts it (SC-0021). It is a minor release because it adds an interface. **No consumer's results move.** Nothing existing changes and no stream is added. `tests/determinism/` and every fixture consumer's golden files are unchanged. The downstream jobs run Partner Track, Tech Startup Tycoon and Plaza at their pinned `main` against the candidate. TST pins v0.3.0 and is unaffected, and its no-copy guard reads `LIFTED` at its own pin (SC-0018).

### Added

- `simcore.markets` (lifted from TST `tst/sim/markets_public/` and `finance/captable.py`):
  - `config`: `Bounds`, `MultipleBalance`, `DemandBalance`, `FirstDayBalance`, `SentimentBalance`, `AnalystsBalance`, `EarningsBalance`, and the new `DealBalance`.
  - `formulas`: TST formulas.md 25's arithmetic, unchanged and pinned to TST's own output. New: `premium_price_cents`, `discount_price_cents`, `take_private_premium`, `earnings_multiple` and `revenue_multiple`.
  - `register`: a generic share register, with `Holding`, `issue`, `transfer`, `cancel`, `share_bp`, and `split_by_shares` (the parts sum exactly to the amount), plus `RegisterError` (`share_register`).
  - `quote`: `Quote` (hidden sentiment and value), the `Fundamentals` protocol, `value_of`, `month_step` (one draw on the caller's generator), `jumped` and `with_shares`.
  - `offering`: `Terms`, `Offering`, and `price_offering` (one draw).
- `LIFTED` gains its 0.7.0 entry: `simcore.markets` and its five modules.
- Tests:
  - unit tests pinning the formulas to TST's values;
  - the register;
  - the seeded month step and offering;
  - Hypothesis properties (a split hands out every unit within one of its exact share; register operations keep it whole; prices of at least one unit);
  - the `Fundamentals` protocol in all three fixture consumers.

### Not in this release

- SC-0020's part B (the automation, founder and family lift) moves to the next minor release, with Plaza's PL-M17/M18 as its second caller (SC-0021 decision 6).
- TST's IPO chain, analysts' guidance, activists, takeovers and capital actions stay in TST (SC-0021 decision 3).

## [0.6.0] - 2026-12-08 (SC-0020: platform-exact draws)

TST M67r-A's decision 19: numpy's normal and Poisson call the platform's C library (`log1p`, `exp`, `log`, numpy's log-gamma) on rare paths, and MSVC and glibc round those differently, so one seed gave TST different games on Linux and Windows. A minor release: new interfaces. **No consumer's results move unless it opts in:** the default generator is numpy's own, the derivation and every stream id are unchanged, `tests/determinism/` is unchanged apart from the new `exact_corpus.json` and the `dmath_exact` key of `corpus.json`, every fixture consumer's golden files are unchanged, and the downstream jobs ran Partner Track, Tech Startup Tycoon and Plaza at their pinned `main` with the candidate: golden snapshots, state caches and determinism unchanged (run `48078691819`). A game that opts in moves only at draws where its platform's C library was not correctly rounded. Nothing is lifted: the automation, founder and family lift (brief part B) moves to 0.7 (SC-0020).

### Added

- `RngFactory(seed, table, exact=False)`, `RngFactory.exact` and `RngFactory.generator_type`; `derive(..., exact=False)` and `derive_bits` (the derivation's `PCG64`).
- `simcore.kernel.exact.ExactGenerator`: numpy's `Generator` on the same bit generator with `standard_normal`, `normal` and `poisson` replayed from numpy 2.5 on the same words, with `dmath` in place of the C library (tail, wedges, both Poisson regimes); `MathKit`, `EXACT_MATH`, `POISSON_LAM_MAX`. numpy's ziggurat tables in `simcore.kernel._ziggurat`, with numpy's BSD-3 notice.
- `dmath.log1p`, `dmath.lgamma` (correctly rounded), and `log1p_uncached`, `exp_uncached`, `log_uncached` for draws whose inputs never repeat.
- `simcore_testing.draw_guard`: `check_draws`, `LIBM_METHODS`, `EXACT_METHODS`, `BUILDERS`. A game turns it on when it opts in.
- `tests/determinism/exact_corpus.json` (315 tail-heavy streams: 4,725,000 array normals, 1,139 tail draws, 31,577 wedge rejections) and `corpus.json`'s `dmath_exact` key, each recorded once; `tools/corpus.py --write-exact` and `--write-dmath-exact` refuse to re-record.
- Tests: the replay on the C library equals numpy on 10^7 normals and 10^6 Poisson draws with the same state after; dmath moves only draws where a C-library value was misrounded, found independently (`tests/exact/`); Hypothesis properties; unit tests of the factory, numpy's interface and errors, `log1p` and `lgamma` against exact references, and the guard.
- CI: `determinism (Windows)`, required by `release`, and `determinism (macOS, informational)`. Both pass the exact corpus and `dmath_exact`. The 0.1.0 `streams` digest holds glibc's rounding of numpy's own normal (one of its 15 tail draws is misrounded there) and never matches another platform: it stays strict on Linux and is shown, not required, on Windows (SC-0020 decision 8, Reece 2026-12-08).
- `tools/bench_exact.py`.

### Timings (`tools/bench_exact.py`; one Xeon core at 2.1 GHz, best of five)

| Call | numpy | ExactGenerator | ratio |
| --- | ---: | ---: | ---: |
| `standard_normal()` | 0.42 us | 0.97 us | 2.3x |
| `normal(10, 2.5)` | 0.49 us | 1.58 us | 3.2x |
| `standard_normal(size=10)` | 0.71 us | 9.97 us | 14.0x |
| `standard_normal(size=1_000)` | 12.14 us | 327.82 us | 27.0x |
| `standard_normal(size=1_000_000)` | 11.47 ms | 329.77 ms | 28.8x |
| `poisson(3)` | 0.38 us | 1.44 us | 3.8x |
| `poisson(25)` | 0.33 us | 44.16 us | 134.5x |
| `poisson(1e4)` | 0.43 us | 18.81 us | 43.7x |
| `poisson(25, size=1_000)` | 43.63 us | 43879.16 us | 1005.7x |

The full replay is kept (SC-0020 decision 5): with `exact=True`, TST's runnable turn-time guards stay within budget (7 of 9; the 2069 and 2100 save guards need an hour's save each and were not built): 782 ms a month with 236 products, 950 ms a month integrating the largest allowed acquisition.

### TST adoption probe (TST `m67r-a` `5d65a32`, `exact=True`)

- TST's `determinism` workflow (M30's three strategies on seeds 1-3 for 120 months, its custom game and `poisson/42`), replayed in sim-core's temporary probe workflow: Linux and Windows `compare` **identical on all ten runs**, `full_integrator/2` included (run `48075613082`).
- Golden snapshots: **0 of 10 seeds move** (24 months each).
- M30's state cache: **1 of 9 runs moves**, `full_integrator/2`, from **turn 97** (the tail draw of decision 19); the other eight are unchanged over 360 months.
- TST's sim package passes the draw guard.

### Not in this release

- Part B, the lift of Partner Track's `automation/`, `founder/` and `family/` (6,496 lines; 17 of 30 modules read PT's `GameState`; 841 game-noun hits): moved to 0.7 (Reece, 2026-12-08), to be shaped with Plaza's PL-M17/M18 as the second caller (SC-0020). `LIFTED` gains `("0.6.0", ())`.
- An exact `beta` (Partner Track's two claim draws): when PT opts in.

## [0.5.0] - 2026-12-03 (SC-0019: the games' reports; Sim-core#2)

Plaza's PL-M1b and PL-M3a reports and TST's requests in Reece77/Sim-core#2. A minor release: interfaces are added and widen backwards-compatibly (SC-0011). **No consumer's results move:** no protocol gains a required member, every new behaviour is a default that equals 0.4's or an opt-in, no stream is added, every fixture consumer's golden files and `tests/determinism/` are unchanged, and the downstream job runs Partner Track, Tech Startup Tycoon and Plaza at their current `main` with golden snapshots and state caches unchanged (below). Nothing is lifted.

### Added

- `simcore.hiring` (PL-M1b's report):
  - `HiringText.resign_reason` (default `"resigned"`): the end reason a resignation writes, in the game's words.
  - `SearchRequest.actor_id` (default None): `open_search` sets it to the acting person before `SearchRules.check_search` and `on_search_opened` read the request, so a game's check can read the sponsor; a request naming another actor is refused (`InvalidActionError`).
  - `phases.retire_unhired(state, *, after_months)` and `records.without_people`: an opt-in step that retires recruits who were never hired (candidate `expired` at least `after_months` ago, never offered, never employed), with their candidate record, person state and reveals; offers and employments are untouched and the highest person id is kept, so ids are never reused. Returns the retired ids.
  - `context.WorkedHoursRule` (optional, `runtime_checkable`): a context with `worked_tenths(work)` decides which hours count toward morale's hours term; `phases.area_worked_tenths` is the default (PT's), and `hours_ratio` takes `worked_tenths=` (PL-M3a's note 1).
- `simcore.interfaces.AreaContext.data` (default None), filled by `run_areas(..., data=...)`; the rule's constructor remains an alternative (PL-M3a's note 2).
- Sim-core#2 (TST M56, M57r-A/B): `simcore.kernel.money.times_over(amount, divisor, *rates)` (exact, rounded half to even once) and `ceil_div`; `simcore.kernel.errors.SaveTooNewError` (`save_too_new`), raised by `simcore_db.migrate.Migrator.ensure_current` for a revision its migrations folder does not know, before any backup or upgrade; `simcore_testing.purity.find_violations`/`scan_package(..., allowed=...)`; `simcore_testing.money_guard.REVIEW_10_ALIASES` and `WIDE_ALIASES` with `scan(..., aliases=...)`.
- ADR SC-0019. Tests: each change on all three fixture consumers (`tests/consumers/test_hiring_v05.py`, `test_areas_v05.py`), a Hypothesis property that retirement never touches a hired or offered person and never lowers the next id, a property that `times_over` is the exact rational rounded once, the migrator's refusal leaving the save byte-identical, and the guards' new parameters.

### Changed

- `starting_pay` gives founders an energy record only when the context's `energy_per_month` is positive; 0 means the game tracks no energy (PL-M1b's report). PT and every fixture consumer track energy, so nothing they hold changes.
- `simcore_testing.money_guard.EXACT_CALLS` gains `times_over` and `round_half_even` (fewer false hits, never more). The default aliases are unchanged: the wider set is opt-in, because on `simcore/` it flags seven scores and attributes named `value`.
- Docstrings: `WorkSource` and `WorkItem` describe the items of value an entity takes in a month (fees for work, a tax, a contract's revenue; `units` is 1 when an item has no measure); `hours_ratio` says whose hours count; `simcore.interfaces` says the 1.0 freeze follows Plaza's PL-M7 (Reece, 2026-12-03; SC-0011's freeze point amended).
- CI `downstream`: each consumer at its current `main` (see the workflow's `*_REF`).
- `simcore._lifted.LIFTED` gains `("0.5.0", ())`.

### Downstream (the exit test)

Each consumer at its current `main`, with the 0.5.0 candidate installed in place of its pin, in CI (run `47190685537`); Partner Track and Plaza also locally, with the same results:

| Consumer (pin) | `main` | Golden snapshots | State cache | Other gates |
| --- | --- | --- | --- | --- |
| Partner Track (v0.4.0) | `52353a9` (PT-M21) | unchanged | nine runs unchanged | `test_core_adoption.py` (less the no-copy guard family, SC-0019 decision 12) and `test_core_cases.py` pass |
| Tech Startup Tycoon (v0.3.0) | `b6e86ef` | unchanged | M30's nine 360-month runs unchanged | stream corpus and M56's core tests pass (less the two no-copy checks) |
| Plaza (v0.4.1) | `d579dbf` (PL-M3a) | unchanged, twice | unchanged, twice | stream tests pass |

Plaza was also run locally with 0.5's options adopted (`HiringText(resign_reason="deserted")` in place of its `_desertions` rename, and no energy-record strip after `starting_pay`): golden snapshots, the state cache, the stream tests and every unit test pass unchanged. No Plaza file was committed.

### Not in this release

- `automation/`, `founder/` and `family/` move in 0.6 (SC-0019 decision 11): a lift of about 6,500 lines needs its own local PT adoption to show PT's results unchanged, and no consumer needs them before Plaza's v2.
- The 1.0 freeze: after Plaza's PL-M7 (Reece, 2026-12-03).
- Plaza's other PL-M1b points (a stream for a lateral recruit's starting strain in `lateral_batches`; `people_month` reading `judgment_of_talent` by name) were not in this brief.
- Still cut from 0.4: PT's risk cases on `Case` and votes on `Body`; core action dataclasses and dispatchers for hiring and org; `TurnContext` generic over the root.

## [0.4.1] - 2026-12-01 (SC-0018's downstream gate on all three consumers)

A patch: **no library code changes** and no consumer's results move. The release gate now runs every consumer, each at a pinned `main` commit recorded in `.github/workflows/check.yml`, with the candidate installed in place of its sim-core pin. Only results gate the release; each consumer's no-copy adoption guard is deselected, as SC-0018 decision 2 rules, and enforced in the consumer at its own pin.

### Changed

- CI `downstream` is three parallel jobs, each required by `release`:
  - `downstream (Partner Track)`: unchanged (PT `main` `3a12483`, after PT-M19): golden snapshots, the nine state-cache runs, `test_core_adoption.py` less `test_no_lifted_module_has_a_copy_in_ptk`, and `test_core_cases.py`.
  - `downstream (Tech Startup Tycoon)` (new; TST `main` `6c80f56`, after M56): golden snapshots, M30's nine 360-month state-cache runs (`tests/balance/test_m30_state_cache.py`), the stream corpus (`test_m56_streams.py`) and M56's core tests (`test_m56_kernel.py`, `test_m56_phases.py`, `test_m56_substates.py`), deselecting TST's two no-copy checks (`test_no_module_carries_a_copy_of_a_kernel_function`, `test_the_thin_module_holds_only_what_sim_core_lacks`). About 28 minutes on four cores; limit 60.
  - `downstream (Plaza)` (new; Plaza `main` `06a8f65`, after PL-M1a): golden snapshots, the state cache and the stream tests, run twice in separate processes as Plaza's own determinism job does. Plaza at PL-M1a has no no-copy guard, so nothing is deselected. Limit 30 minutes.
- `simcore._lifted.LIFTED` gains `("0.4.1", ())`: this release lifts nothing.

### Not in this release

TST M56's requests (Reece77/Sim-core#2: `money.times_over` and `ceil_div`, `Migrator`'s `SaveTooNewError`, an allow-list for the purity scanner, the money guard brought up to TST's M57r-A guard) add or change interfaces, which SC-0011 makes a minor release while 0.x, though none would move a result. Reece ruled (2026-12-01) that they wait for 0.5.0; the issue stays open.

## [0.4.0] - 2026-12-01 (SC-2c; SC-0014 to SC-0018)

The lifts SC-0012 cut from 0.2, from Partner Track at `main` `3a12483` (after PT-M19), and the issues the games reported. A minor release: interfaces are added and three widen backwards-compatibly. **No consumer's results move:** nothing in 0.1-0.3 changes behaviour, no stream is added, every fixture consumer's golden files and `tests/determinism/` are unchanged, and Partner Track's golden snapshots and `state_hashes.json` are unchanged on 0.4, both as PT stands and with every lift below adopted together in a local PT tree (docs/adoption.md, 0.4).

### Added

- `simcore.events` (SC-0014): the events framework (records, catalog, template schema, director with slots, severity caps, cooldowns and storylines, effect resolution, modifiers, colleague pairs, render, describe, draft validation). Subjects are fixed general slots (`entity_id`, `person_ids`, `unit_id`, `party_id`, `project_id`, `area`); targets are strings in the game's words (`TargetScheme`); triggers, effects and text kinds are the game's registrations; `ContentRules` registers subject, effect and text validators. Errors `UnknownEventError`, `EventActionError`, `CriticalEventOpenError` (PT's codes).
- `simcore.hiring` phases and actions (SC-0015): `context` (`HiringHolder`, `RecruitingContext` with `PayRules`, `MoraleRules`, `SearchRules`, `IntakeRules`, `HiringBooks`, keys, text and accounts), `records`, `phases` (searches, intake, offers, payroll, morale, departures, tag reveals), `actions`, `rules`, `hook` (the delegate's read views); `formulas.policy_pay_cents` and `prorated`. Seven errors with PT's codes.
- `simcore.org` (SC-0017): `seat_models` (the leadership sub-state), `seats` (seat schema and scoring), `authority` (`AuthorityKinds`, `run_holders`), `pitches`, `reports`, `rules` (`OrgView`, supervisors and mentors), `actions`, `phase`, `delegates` (`work_plans` over a game's `Delegation`). Eight errors with PT's codes.
- `simcore.state` (SC-0016; PT-M19a's cut 3): `StateRoot`, `RootState` (a game's own frozen root as its state root, over its own fields), `check_root`, `root_digest`, `root_sub_digests`.
- `simcore_db.inbox` (PT-M19a's cut 5): `TemplateText`, `RenderedItem`, `render_items`.
- `simcore.interfaces.LedgerKpiProvider`: KPIs that read the closing balances; `advance_turn` passes them (Plaza's PL-M0 report).
- `Chart.default_book` and `Chart.has_default`: a chart may give every book a prefix and name its default, or have none; an account no prefix claims is then refused (Plaza's PL-M0 report).
- `simcore.kernel.hidden.HIDDEN_METADATA`.
- `simcore._lifted` (SC-0018): the modules each release lifted (`LIFTED`, `lifted_in`, `lifted_through`), for consumers' no-copy guards at their pinned version.
- Tests: each new extension point exercised by all three fixture consumers (events in each game's words, hiring a year on each consumer's own state and context, seats, authority and pitches, ledger KPIs, named default books, each consumer replayed on its own `RootState`); seeded draw-order tests for the director, authority and hiring; Hypothesis properties for the new invariants; a mypy run proving `hidden_field()` is a field specifier.

### Changed

- `hidden_field()` is `dataclasses.field` to type checkers, so mypy's dataclass plugin reads it as a field specifier (PT-0019's core issue 1); at run time it adds the marker as before. sim-core's people models use it (metadata unchanged). Ruff users add `simcore.kernel.hidden.hidden_field` to `flake8-bugbear.extend-immutable-calls`.
- `KpiProvider.kpis` takes `state: Any` (the game's root) and `build_snapshot` reads any `StateRoot`; a provider typed on `CoreState` still conforms.
- `Chart` no longer requires an empty-prefix book (`tests/unit/test_ledger.py`'s chart test now checks the 0.4 rules: at most one empty prefix, a named default must be a book and agree with the empty prefix, at least one book).
- `simcore_db.inbox.render` takes any `TemplateText`.
- `ui/lib/slug.ts`: `toSaveSlug(name)` (was `companyName`); manifest updated.
- `docs/adoption.md`: sim-core is public, so no token or secret is needed; PT keeps its January 2005 calendar default in `ptk/sim/dates.py`.
- CI `downstream` (SC-0018, Reece 2026-12-01): runs PT `main` `3a12483` (was PT-M19's branch commit) and deselects PT's no-copy adoption guard, which a release lifting new code fails by construction (61 clashes on 0.4, all code PT still holds); PT enforces it at its own pin (PT-M19c). Golden snapshots, the nine state-cache runs, `test_core_adoption.py`'s other tests and `test_core_cases.py` still gate the release.

### Cut to 0.5

`automation/`, `founder/` and `family/` (Reece: Plaza does not need them until its v2). PT's risk cases on `Case` and its votes on `Body` (SC-0012's reasons stand). Core action dataclasses and a dispatcher for hiring and org (each game's decision-log vocabulary stays its own in 0.4).

## [0.3.0] - 2026-11-28 (PT-M19; SC-0013)

Currencies and the monthly translation of foreign books. A minor release: an interface is added. **No consumer's results move:** nothing in 0.2 changes, no stream is added, and every fixture consumer's golden files and `tests/determinism/` are unchanged. Partner Track's own results move in PT-M19 for its own reasons (its entry type, balances keyed by currency, offices' books in their own currencies), recorded in its CHANGELOG.

### Added

- `simcore.kernel.currency`: `Currency` (ISO code and minor units) and `CurrencyTable` (with the reporting currency); `to_reporting`, `from_reporting` and `convert`, exact through rational rates and rounded half to even once; `translate_flows` (a period's movements on chosen accounts at the period's average rate); `TranslationHistory` and `roll_history` (each entity's, book's and foreign currency's net assets at historical rates); `consolidate` (the reporting currency's balances, foreign net assets at the closing rate, the rest at history, and the translation reserve, every book summing to zero).
- Tests: examples, every fixture consumer's chart consolidating a foreign currency, and a Hypothesis property that consolidation reconciles (each book sums to zero, the reserve is the net assets at closing less their history, the reporting currency's balances are unchanged).

## [0.2.0] - 2026-11-28 (SC-2b, PT-M19b)

The lift from Partner Track (SC-0012). A minor release: interfaces are added and two change (`CaseKind` gains `draws`; `Member.weight` widens to exact rationals). **No consumer's results move:** 0.1's draws are the default draw policy, every fixture consumer's golden files and `tests/determinism/` are unchanged, and Partner Track's golden snapshots and `state_hashes.json` are unchanged on 0.2 (its digest encodes each lifted class under its recorded name, Reece's decision of 2026-11-28).

### Added

- `simcore.people`: generated people, the reveal, growth with learning, area familiarity, strain and burnout, and the people phase, lifted from PT's `ptk/sim/people/` (the founding-partner build stays PT's). Shared balance schemas in `simcore.people.config`; a game's roles, levels and keys as `Protocol`s; a role's tier draw, portability and admissions, the starting-strain stream and the strain factor are passed in.
- `simcore.hiring`: search, candidate, offer, per-person state and pay-policy models; the offer, morale and resignation formulas (PT's).
- `simcore.org`: unit, membership, hiring-plan, org-person, nudge and org-state models; the span, manager-quality, morale-term, mentoring, raise and pitch formulas (PT's).
- `simcore.actions`: `ActionRegistry` (kinds and handlers by exact class, a fallback, replay payloads) and `action_payload`, from PT's dispatcher.
- `simcore.kernel.fastcopy` (PT-M18's `replace`); `InvalidPersonError`, `UnknownKnowledgeActionError`, `InvalidActionError` (PT's codes).
- `simcore.cases`: `DrawPolicy`, `IntegerDraws` (the default: 0.1's draws) and `UniformSlots` (PT's risk cases' vector-a-month draws), on `CaseKind.draws`.
- `ui/`: `formatHours`, `formatBpShort`, `strainBand`, and `lib/attr.test.ts`.
- Tests: the three fixture consumers' people (generation, the jumped sub-stream for appended areas, clamps through growth, strain and reveal, the people phase on a consumer's own state), hiring and org shapes; the action registry; `fastcopy`; draw policies and exact weights.

### Changed

- `Member.weight`, `Body.total_weight`, `Motion.yes_weight`/`no_weight`: `int | Fraction` (exact), so a points-weighted body tallies without rounding.
- `ui/lib/attr.ts`: ranges are `{lo, hi}` (was `{min, max}`); `byStrength` sorts items that are ranges with a label. Plaza's copy changes at its upgrade (docs/adoption.md).

### Cut to 0.3 (SC-0012)

Hiring's and org's phases and actions, seats, authority and pitches; the events framework; `automation/`, `founder/`, `family/`; PT's risk cases and votes on `Case` and `Body`; PT-M19a's cuts 3-5.

## [0.1.0] - 2026-11-27 (SC-1)

The first release: the package Partner Track's SC-2 and Plaza's PL-M0 start from. No game depends on it yet, so no consumer's results move.

### Added

- `simcore.kernel`: the RNG derivation (TST `3da2f5b`, unchanged to the bit) with a stream registry and the stream policy (SC-0002); `money` and `dmath` (byte-identical in both games; imports only changed); the calendar (PT `0329497`, turn 0 as a value, default January 2010, negative turns); attribute scales; log items; base errors; hidden-value markers and views (SC-0008); the multi-book, multi-currency ledger with bridges and translation (SC-0004).
- `simcore.state`: `CoreState`, registered sub-states, the canonical codec, state and sub-state digests (SC-0003).
- `simcore.turn`: twelve slots, the phase registry, `TurnContext`, `advance_turn` (SC-0005).
- `simcore.interfaces` and `simcore.data`: `KpiProvider` and snapshots, `EffectType` and its registry, `AreaRule` and `run_areas`, `WorkSource` and `gather_work`, `Hooks`, `DataRegistry` (SC-0006).
- `simcore.cases` and `simcore.governance`: staged cases with hidden true odds and shown ranges; governing bodies with weighted motions, keyed vote noise, removal and succession (SC-0007).
- `simcore_db`: engine and session factory, the `Migrator`, online backups, the one-transaction turn and the save's write lock, inbox rendering, from TST's newest files (SC-0009).
- `simcore_llm`: adapter base, Claude, template and mock adapters, settings and the monthly meter from TST's newest files; the public-facts prompt allowlist (SC-0008, SC-0009).
- `simcore_testing`: the purity scanner, stream call-site check, float-money guard and golden framework with its pytest plugin (SC-0010).
- `ui/`: TST's display formatters, attribute ranges, slugs and four components, with `MANIFEST.json`.
- Guards: purity; no game nouns; the determinism corpus (recorded once, never re-recorded); TST's and PT's full stream tables with draws recorded from each game's own `RngFactory`; stream registry and call sites; Hypothesis properties for the ledger, clamps, cases, votes, succession and the codec; phase registry; sub-states; hidden values; persistence; LLM.
- Three fixture consumers (`pt_like`, `tst_like`, `plaza_like`), each run 24 turns twice, in any registration order, through a save and reload; one test for each of Plaza's five requirements on `plaza_like`; golden snapshots of all three (seeds 1-3, 24 turns), first recorded in this release.
- CI: `check`, a two-process determinism job, and the `release` job that tags a commit carrying a `Release-Tag:` trailer.

### Decisions beyond the plan

- Cases and governing bodies are in 0.1, not 0.2 (SC-0007), so that each Plaza requirement has a test now. They are new code; PT's `risk/` and `partnership/` move onto them in SC-2.
- A fourth import package, `simcore_testing`, so the guard suites are shared rather than copied (SC-0001, SC-0010).
- Stream aliases are registered by the games (`board`, `partnership`), so the core names no game's body (SC-0002).
- The plan's downstream check waits for a consumer to pin sim-core (SC-0010).
