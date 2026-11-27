# Changelog

Every release says which consumers' results move. A release that moves none is a patch; one that moves any (or changes an interface) is a minor while 0.x (SC-0011).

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
