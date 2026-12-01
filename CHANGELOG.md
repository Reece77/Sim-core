# Changelog

Every release says which consumers' results move. A release that moves none is a patch; one that moves any (or changes an interface) is a minor while 0.x (SC-0011).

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
