# Architecture Decision Records

Each ADR records one decision agents must not re-decide. To change one, write a new ADR that supersedes it; never edit an accepted ADR's decision. Plan of record: `docs/sim-core-plan.md` in `Reece77/LawGame` (accepted 2026-11-26).

## sim-core's own

| ADR | Decision | Status |
| --- | --- | --- |
| [SC-0001](SC-0001-the-package.md) | One repository, one distribution, four import packages; the pure core and its boundary; what 0.1 holds | Accepted |
| [SC-0002](SC-0002-rng-stream-policy.md) | The derivation is TST's to the bit; stream ids 1-19 core, 4/5/15/16/18 game-defined, 200-299 reserved; aliases; streams passed in | Accepted |
| [SC-0003](SC-0003-composable-state.md) | `CoreState` with registered sub-states; one canonical codec for saves and digests | Accepted |
| [SC-0004](SC-0004-multi-book-ledger.md) | Books as declared data; one book per entry; balance per currency; bridges; translation | Accepted |
| [SC-0005](SC-0005-phase-registry.md) | Twelve fixed slots; phases registered with after/before; a name-tie-broken topological order | Accepted |
| [SC-0006](SC-0006-interfaces.md) | KpiProvider, EffectType, AreaRule, WorkSource, Hooks, DataRegistry; 0.x until PL-M3a | Accepted |
| [SC-0007](SC-0007-cases-and-governing-bodies.md) | Generic staged cases and governing bodies, built in 0.1 | Accepted |
| [SC-0008](SC-0008-hidden-values.md) | `hidden_field`, registered views, the prompt allowlist | Accepted |
| [SC-0009](SC-0009-persistence-and-llm.md) | `simcore_db` and `simcore_llm` from TST's newest files, made game-neutral | Accepted |
| [SC-0010](SC-0010-guard-suites-and-ui.md) | `simcore_testing` carries the guards games reuse; the UI shell vendored by manifest | Accepted |
| [SC-0011](SC-0011-versioning-and-releases.md) | SemVer with determinism as the contract; tags from a trailer in CI; the fixed corpus | Accepted |
| [SC-0012](SC-0012-the-0-2-lift.md) | 0.2: people, hiring's and org's models and formulas, the action registry, case draw policies, exact weights and the UI additions lifted from PT; the rest cut to 0.3 | Accepted |
| [SC-0013](SC-0013-currencies-and-translation.md) | 0.3: currencies with minor units, exact conversion, flows at the average rate, the balance sheet at the closing rate with a translation reserve | Accepted |
| [SC-0014](SC-0014-events-subjects-and-targets.md) | 0.4: the events framework; fixed subject slots (entity, people, unit, party, project, area); targets in the game's words; registered vocabulary, handlers and content validators | Accepted |
| [SC-0015](SC-0015-recruiting-context.md) | 0.4: hiring's phases and actions behind a recruiting-context provider (pay, morale, search, intake, books) | Accepted |
| [SC-0016](SC-0016-state-roots-log-and-inbox.md) | 0.4: a game's own root as its state root; the log item and the inbox's render half (PT-M19a's cuts 3-5) | Accepted |
| [SC-0017](SC-0017-org-seats-authority-pitches.md) | 0.4: org's phases and actions; seats as data, authority as registered acts, pitches and reports | Accepted |
| [SC-0018](SC-0018-release-gates-on-results.md) | A release gates on consumers' results, not their adoption; no-copy guards run in each consumer at its pin, against `simcore._lifted` (amends SC-0010 4) | Accepted |
| [SC-0019](SC-0019-the-games-reports-0-5.md) | 0.5: the games' reports (hiring's end reason, energy, actor, retirement, worked hours; area data; work docstrings); Sim-core#2; the 1.0 freeze after PL-M7 (amends SC-0011 1) | Accepted |
| [SC-0020](SC-0020-platform-exact-draws-0-6.md) | 0.6: platform-exact draws (`RngFactory(..., exact=True)`, `ExactGenerator`, `dmath.log1p`/`lgamma`, the draw guard, the exact corpus, the Windows job); the 0.1.0 streams digest is glibc's; the automation, founder and family lift moves to 0.7 | Accepted |
| [SC-0023](SC-0023-conversations-1-1.md) | 1.1: conversations (`simcore.talks`: closed move sets, published effect tables, hidden draws on the caller's stream, outcomes clamped to each output's step, the meeting pattern) lifted from TST's talks and meetings for PT-M28; experimental | Accepted |
| [SC-0022](SC-0022-the-1-x-compatibility-promise.md) | 1.0: the interface freeze; what a 1.x minor may add and what needs 2.0, enforced by recorded surface files (`tests/surface/`); `simcore.markets` and `Hooks` experimental; Plaza's effect points settled (amends SC-0011 1) | Accepted |
| [SC-0021](SC-0021-share-markets-0-7.md) | 0.7: share markets (`simcore.markets`: config, formulas, a share register, a listed price stepped from a game's `Fundamentals`, offering pricing) lifted from TST's `markets_public`; the automation, founder and family lift moves to the next minor | Accepted |

## Inherited (they apply here as written)

| From | ADR | Subject |
| --- | --- | --- |
| TST | 0001 | Technology stack and the dependency list |
| TST | 0002 | Pure simulation core; derived, seeded streams |
| TST | 0003 | Money as integer cents; double-entry ledger (extended by SC-0004) |
| TST | 0004 | One SQLite file per save; one transaction per turn; backups |
| TST | 0005 | The LLM proposes, the engine disposes |
| TST | 0006 | Monthly turns; the twelve phases (as slots, SC-0005) |
| TST | 0007 | Hidden information and reveal (made mechanical by SC-0008) |
| TST | 0012 | The turn function's inputs and result |
| TST | 0013 | One stream name per call site, keyed by entity |
| TST | 0014 | Immediate actions and pending items |
| TST | 0023 | Conversations; prompts from an allowlist; the player's text is untrusted |
| TST | 0024 | Turns before turn 0 are negative |
| PT | PT-0002 | Turn 0 is a value each game passes (the calendar) |
| PT | PT-0012 | PT's stream table (stays PT's record; SC-0002 sets the shared rules) |
