# Changelog

Every release says which consumers' results move. A release that moves none is a patch; one that moves any (or changes an interface) is a minor while 0.x (SC-0011).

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
