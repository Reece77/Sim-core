# sim-core 1.0.0: the interface freeze

**Status:** approved by Reece on 2026-12-11 with all four defaults (questions 1-4 below); built and released as 1.0.0 (SC-0022).

Dec 10, 2026 · written by the sim-core 1.0 session for Reece, before any code (Reece, 2026-12-03: "1.0 after Plaza's PL-M7"; PL-M7 merged as `pl-m7-done`, Plaza `main` `090b2cd`).

**Goal:** freeze sim-core's public interfaces. Each one is either frozen as it is, frozen after one named point is settled, or marked experimental and left outside the freeze. ADR SC-0022 states what a 1.x minor may add and what needs 2.0, and a test fails on any change to a frozen signature that breaks that promise.

**Release:** 1.0.0. Every change in it is additive, a typing-only widening, a documentation rule or a guard fix. **No consumer's results move.** `tests/determinism/` and every fixture consumer's golden files stay unchanged. The CI `downstream` jobs run TST, PT and Plaza, each at its current `main`, with the candidate installed in place of its pin (SC-0018).

**Sources read:**
- sim-core: CLAUDE.md, SC-0001 to SC-0021, `docs/adoption.md` and `CHANGELOG.md` (to 0.7.0).
- Plaza's three reports: `docs/reports/PL-M3a-core-interfaces.md` (with its PL-M3b, PL-M3c and PL-M4 addenda), `PL-M5a-effects.md` and `PL-M7-core-interfaces.md`.
- Every brief merged in the three games since 0.5 (2026-12-03):
  - TST: M59b, M61-M63, M65, M66, M67r-A and M67r-B;
  - PT: PT-M20, PT-M23, PT-M23a and PT-M24 to PT-M27;
  - Plaza: PL-M3a1 to PL-M8b.
- Open issue Reece77/Sim-core#2.

**Consumers at the time of writing:**

| Game | `main` | Pin | Uses of sim-core (import lines) |
| --- | --- | --- | --- |
| TST | `acc561a` | v0.6.0, `exact=True` | kernel (money 221, the rest ~110), `turn`, `state`, `simcore_db`, `simcore_llm`, `simcore_testing`; nothing from `interfaces`, people, hiring, org, events, governance, cases or markets |
| PT | `cc4722d` | v0.7.0 | kernel, people, hiring, org and seats, events, markets, `turn`, `state` (`RootState`), `simcore_db`, `simcore_llm`; no `interfaces` and no `governance`; `cases` in one test only |
| Plaza | `090b2cd` | v0.5.0 | kernel, `state` (`CoreState`), `turn`, `interfaces` (20), `data`, `actions`, `governance`, `cases`, people, hiring, org, events, `simcore_db`, `simcore_llm`, `simcore_testing` |

## Interface by interface

**Verdicts:**
- **Freeze**: frozen as 1.0.0 stands.
- **Settle, then freeze**: a named point changes in 1.0.0 first. Every such change is additive or a typing widening, and moves no result.
- **Experimental**: outside the freeze. It may change in any 1.x minor, with a CHANGELOG note.

| Interface | Who runs it | Reported friction | Verdict |
| --- | --- | --- | --- |
| **`simcore.interfaces`: `KpiProvider`, `LedgerKpiProvider`, `build_snapshot`, `KpiValue`** | Plaza (eight providers), fixtures | Plaza PL-M7d: `KpiValue` cannot hold a band, so Plaza stores the band's index. The protocols' `key: str` refuses a frozen dataclass under mypy (S5). | **Settle S5**. `KpiValue` stays numbers only: a band is an index, by rule. |
| **`Effect`, `EffectType`, `EffectRegistry`, `clamp_param`** | Plaza (heat, enforcement, conflict, events: three registries, seven types), cases, fixtures | PL-M5a and PL-M7 points 1 to 6 | **Settle S1-S6**: a `source` field, a param-kind helper, a clamp signal, the money/log rule, read-only `name`, and state typing. Params stay flat scalars, by rule (point 2). Bounds built from data need nothing (point 6). |
| **`AreaRule`, `AreaContext`, `AreaOutcome`, `run_areas`** | Plaza's `RivalHolding` (PL-M7a), fixtures | `key: str` refuses a frozen dataclass (PL-M7 decision 3). `run_areas` keys its stream (rule index, entity), which can meet another call site's keys on the same stream (PL-M7 decision 2). `AreaContext.data` (0.5) is used, with `data=GameData`. | **Settle S5 and S6.** Rule (documented): the stream passed to `run_areas` is that call site's own. |
| **`WorkSource`, `WorkItem`, `gather_work`** | Plaza (`PlazaTaxes`), fixtures | Not a fit for a site's or a route's month (PL-M3b, PL-M3c). Plaza posts those itself, which is correct. | **Settle S5 and S6.** |
| **`Hooks`** | fixtures only; no game calls it | none | **Experimental.** It has no real consumer, and PT's `delegate_hiring` hook goes through `simcore.hiring.hook`. |
| **`DataRegistry`, `DataSet`** | Plaza | none | **Freeze.** |
| **The governing body** (`Body`, `Member`, `Motion`, `tally`, `ballot_noise`, `with_confidence`, `remove_leader`, `succeed`, `confidence_utility`) | Plaza: the player's council (PL-M6) and every rival's (PL-M7) | Plaza builds a `Body` when needed rather than storing it (its choice). Motion ids are spaced per council so draws do not move (keying by motion id, by design). Integer weights were adopted so the tally is exact. | **Freeze.** Documented: the motion-id space is the game's, and the noise key is (motion, member). PT's votes are not on `Body` (its own `VoteKindSpec`), as since 0.2. |
| **Cases** (`CaseKind`, `StageDef`, `ResponseDef`, `OutcomeDef`, `Case`, `CaseView`, `DrawPolicy`, `IntegerDraws`, `UniformSlots`, `open_case`, `respond`, `advance`, `case_view`) | Plaza: five kinds (PL-M5b); PT's `test_core_cases.py` | Plaza draws its own drop roll on its own stream before the core's draws. That is supported and needs no change. | **Freeze.** |
| **The stream table** (`StreamTable`, `RngFactory`, `derive`, `derive_bits`, `spawn_key`, `turn_key`, the core rows 1-19 and 99, the reserved 200-299) | all three | none since 0.6 | **Freeze**, as SC-0002 already does for the derivation, forever. A 1.x minor may add a core row in 200-299. |
| **The exact generator** (`RngFactory(..., exact=True)`, `generator_type`, `ExactGenerator`, `MathKit`, `dmath.log1p`/`lgamma`) | TST (opted in) | TST M67r-A follow-up 6: audit the other libm-backed distributions. PT needs an exact `beta` before it opts in. | **Freeze.** The draws are pinned by `exact_corpus.json`. A 1.x minor may add exact methods (`beta` ...). Until then, `draw_guard` bans the rest. |
| **Books and bridges** (`Book`, `Chart`, `BookBridge`, `bridge_transfer`, `LedgerEntry`, `LedgerLine`, `apply_entries`, `translate`, `ReportingUnit`, `simcore.kernel.currency`) | all three; Plaza's laundering bridges (PL-M4), PT's currencies | `BookBridge` has one fixed `leakage_bp`. Plaza declares one bridge per channel (Reece's PL-M4 decision 2). | **Freeze.** Rule (documented): varying leakage means more bridges. |
| **The phase registry and turn** (`SLOTS`, `PhaseRegistry`, `PhaseSpec`, `TurnContext`, `TurnResult`, `advance_turn`) | all three | PT casts its phases because `TurnContext` is typed on `CoreState` (SC-0016 decision 3 deferred the generic context to 1.0). | **Settle S7**: freeze as typed, and record that a later 1.x minor may make `TurnContext` generic with a default (a typing widening). See question 3. |
| **State** (`CoreState`, `SaveMeta`, `SubStateSpec`, `SubStateRegistry`, `StateRoot`, `RootState`, `check_root`, the codec, the digests) | all three | none | **Freeze.** The codec's output is a result (SC-0003): it never changes in 1.x. |
| **Hidden values** (`hidden_field`, `@view`, `check_public`, `PublicFacts`, `quote_player`) | all three | TST M67r-B: mypy does not see `hidden_field()` as a field specifier, so TST spells it `field(metadata=HIDDEN)`. Plaza PL-M5b: `@view` refuses a view field that repeats a hidden field's name (by design, SC-0008 decision 2). | **Settle S8** (the typing of `hidden_field`). The name rule is frozen. |
| **People** (`simcore.people.*`) | PT, Plaza | Plaza PL-M1b's two leftovers: a stream for a lateral recruit's starting strain, and `people_month` reading `judgment_of_talent` by name. Neither has been asked for since. | **Freeze.** Both leftovers can arrive as keyword arguments with defaults in a 1.x minor. |
| **Hiring** (`simcore.hiring.*`, `RecruitingContext` and its five protocols, `HiringText`, `SearchRequest`, `WorkedHoursRule`, `retire_unhired`) | PT, Plaza | All of 0.5's fixes have been adopted by Plaza (PL-M4). | **Freeze.** SC-0019 decision 1 becomes a 1.x rule: a context protocol never gains a required member. New needs get a new optional protocol. Core action dataclasses stay each game's. |
| **Org** (`simcore.org.*`: models, seats, `AuthorityKinds`, pitches, reports, delegates, actions, `seat_models`) | PT, Plaza | none | **Freeze.** |
| **Events** (`simcore.events.*`: models, `EventCatalog`, `EffectHandlers`, `TargetScheme`, `Director`, `DirectorWorld`, `ContentRules`, templates, validate, render, modifiers, colleagues) | PT, Plaza | Plaza PL-M8, PL-M8b: every drawn category needs a minor, a major and a critical template, and a trigger needs a minor one, so Plaza merged categories and declared minor templates that never play. `TargetScheme` has no site, route or war word, so Plaza encodes the war in `area`. There is no per-effect log line or source (PL-M8 decision 13). | **Freeze.** Relaxing the severity rule changes the director's choices, so it can come only as a 1.x opt-in (a catalog flag, default off). It is listed as a candidate, not built here. The scheme's extras already carry other words. |
| **Actions** (`ActionRegistry`, `action_payload`) | PT, Plaza | none | **Freeze.** |
| **Kernel arithmetic and the rest** (`money`, `dmath`, `scale`, `calendar`, `log`, `errors` and their `code` strings, `fastcopy`) | all three | none | **Freeze.** Error codes are part of the interface. |
| **Markets** (`simcore.markets.*`) | PT only (since 0.7.0, 2026-12-09); TST still runs its own `markets_public` | PT-M24 decision 10: `value_of` clamps the multiple before the climate, so PT divides its bounds by the climate first (`ptk/sim/capital/market.py:84-89`). | **Experimental.** It is one release old and has one caller, with an unsettled order-of-operations point. It is frozen when TST adopts it or a second game builds on it, after the clamp order is decided. |
| **`simcore._lifted`** (`LIFTED`, `lifted_in`, `lifted_through`) | PT's no-copy guard | none | **Freeze** as a data contract (append-only). It gains `("1.0.0", ())`. |
| **`simcore_db`** (`session`, `migrate`, `backup`, `turns`, `inbox`) | all three | Plaza PL-M3a1: a row-sync helper, a rule-of-two follow-up | **Freeze.** The row sync is a 1.x candidate. |
| **`simcore_llm`** (`base`, `prompts`, `offline`, `settings`, `anthropic_adapter`) | all three | none | **Freeze.** |
| **`simcore_testing`** (`purity`, `call_sites`, `money_guard`, `draw_guard`, `golden`, `plugin`) | all three | TST M67r-A decision 21: the money guard read the float properties of sim-core's people and org protocols (`min`, `max`, `base`, `total`) as float function names, giving 15 false hits on TST's builtin `max(...)`. | **Settle S9.** |

## Points to settle in 1.0.0

None of these moves a result. Each one has a unit test and is exercised by all three fixture consumers (CLAUDE.md §6).

- **S1. `Effect.source`** (PL-M5a 1, PL-M7 1, PL-M8 decision 13).
  - Add `source: str = ""` as the last field of `simcore.interfaces.Effect`, and a `source=` keyword on `Effect.of`.
  - `clamp_param` keeps it. Today it rebuilds `Effect(type, target, params)` and would drop it, so it moves to `dataclasses.replace`.
  - No game holds an `interfaces.Effect` in its state (Plaza's are built and applied within a phase; PT and TST don't import it), so no digest moves. The downstream gate confirms this.
  - `simcore.events.models.Effect` is a different record, held in PT's digest. It is not touched.
- **S2. `require_param(effect, name, kind) -> int | float | str`** (PL-M5a 3, PL-M7 3).
  - `kind` is `int`, `float` or `str`.
  - `int` refuses `bool` and `float`.
  - `float` accepts an `int` and returns it as a float.
  - A missing or wrong param raises `InvalidEffectError`.
- **S3. A clamp signal** (PL-M5a 5, PL-M7 5).
  - Add `EffectRegistry.check(effect) -> Checked(effect, clamped: tuple[str, ...])`. It runs the type's `validate` unchanged and names the params whose values changed.
  - `validate` and `apply` keep their signatures, so no `EffectType` implementation changes.
  - Plaza's conflict phase can read `checked.effect` and `checked.clamped` instead of validating twice.
- **S4. Effects move no money and write no log** (PL-M5a 4, PL-M7 4, PL-M5b decision 3).
  - Decided by rule, as Plaza recommends and already does. `EffectType.apply` returns state only. A cost or a report is the caller's, beside the effects.
  - Stated in SC-0022, the `EffectType` docstring and `docs/adoption.md`.
  - Plaza's silent drop of `lose_member`'s inbox item is the caller's to report. Its war report already does.
- **S5. Read-only names on the protocols** (PL-M7 decision 3; reproduced: mypy `--strict` refuses a frozen dataclass as an `AreaRule` or `KpiProvider`, "expected settable variable, got read-only attribute").
  - `key`/`name` become read-only properties on `KpiProvider`, `LedgerKpiProvider`, `EffectType`, `AreaRule` and `WorkSource`.
  - A plain attribute still satisfies a read-only member, so every existing implementation conforms.
  - A typed fixture (a frozen dataclass of each), checked by mypy in `make check`, proves it.
- **S6. State typing on the interfaces** (completes SC-0016 decision 2).
  - Today these are typed `CoreState`:
    - `EffectType.apply`;
    - `EffectRegistry.apply`;
    - `AreaContext.state` and `AreaOutcome.state`;
    - `run_areas`;
    - `WorkSource.work`;
    - `gather_work`.
  - A game with its own `RootState` (PT) could not use them without a cast.
  - The protocol members and dataclass fields take `state: Any`, as `KpiProvider` does since 0.4. The functions become generic over `S: StateRoot` and return `S`. No generic class is added, so no bare annotation in a game becomes a `mypy --strict` error.
  - Checked by running Plaza's and PT's `mypy` at their `main` with the candidate installed (local; the CHANGELOG records the result).
- **S7. `TurnContext` stays typed on `CoreState`.**
  - A generic context would make every bare `TurnContext` in a game an error on Python 3.12, which has no TypeVar defaults (SC-0016 decision 3).
  - It is frozen as typed. SC-0022 classifies a later generic context with a default (`typing_extensions.TypeVar(default=...)`) as a typing widening a 1.x minor may make (question 3).
- **S8. `hidden_field()` as a field specifier** (TST M67r-B harness 1).
  - Reproduce TST's mypy complaint on a fixture. If an overload-typed `hidden_field` (returning the field's type, as `dataclasses.field` is typed) fixes it, ship it: storage and metadata are unchanged, so no result moves.
  - If no typing fixes it, document `field(metadata=HIDDEN)` as the supported spelling and export `HIDDEN`.
  - Either way, `check_public` and `@view` treat both spellings alike (test).
- **S9. The money guard's protocol properties** (TST M67r-A decision 21).
  - `simcore_testing.money_guard` treats a name as float-returning only if it is a public **module-level function** of sim-core whose return annotation is `float`. Protocol and class properties are no longer counted.
  - The guard then flags fewer lines, never more.
  - Test: TST's case, `max(...)` beside a protocol with a float `max` property, gives no hit.

## SC-0022: the 1.x compatibility promise (to be written)

SC-0022 amends SC-0011 decision 1, which made "any change to an interface" a major release from 1.0.

**What is frozen:**
- Every public name (no leading underscore, plus `simcore._lifted`) of every module of `simcore`, `simcore_db`, `simcore_llm` and `simcore_testing`, except the experimental modules.
- What the freeze covers for each name:
  - its kind;
  - a function's parameters (name, kind, order, default present, default value, annotation) and its return annotation;
  - a class's bases;
  - a dataclass's fields (name, order, annotation, default present) and its `frozen`/`slots`;
  - a protocol's members;
  - a constant's value (`SLOTS`, the core stream rows, `LIBM_METHODS`, `EXACT_METHODS`);
  - an error's `code`.
- **Experimental in 1.0.0:** `simcore.markets` and `simcore.interfaces.Hooks`, listed in `simcore._experimental`. Each module's docstring says so.

**A 1.x minor may:**
- add a module, function, class, protocol, constant, error (with a new code) or core stream row (200-299);
- add a parameter that has a default, keyword-only or after every existing positional;
- add a method or property to a concrete class;
- append a defaulted field to a **parameter record**: a dataclass a game builds to call the core, never one held in state. The 1.0 list is `HiringText`, `SearchRequest`, `AreaContext` and the `*Balance`/config models. The list is recorded in the surface file;
- widen a parameter's annotation, or make a class generic with a default, listed in that release's surface file with a reason;
- add opt-in behaviour whose default equals the old result (as `exact=True` did);
- add exact methods to `ExactGenerator`;
- promote an experimental module into the freeze;
- deprecate a name, in its docstring and the CHANGELOG. It is removed only in 2.0.

**2.0 is needed to:**
- remove or rename a public name or module;
- remove, rename or reorder a parameter;
- add a required parameter;
- remove a default or change its value;
- narrow a parameter's annotation or widen a return annotation;
- add a member to a protocol (games implement them structurally, SC-0019 decision 1);
- change a **state record's** fields in any way (add, remove, rename, reorder, retype). State records are every dataclass in `*.models`, `org.seat_models`, `cases.Case`, `governance.Body`/`Member`/`Motion` and the state classes. PT's and Plaza's digests hash class and fields in order, so even a defaulted new field moves them;
- change an error's `code`, `SLOTS` or a constant;
- change any result on the default path: a draw, rounding, order, codec output or digest (SC-0011's determinism contract, unchanged).

**Never, not even in 2.0:** the derivation and the stream ids (SC-0002).

**Patch:** no interface change and no result change, as today.

**Experimental modules** may change in any minor with a CHANGELOG note. A game that uses one accepts that.

### The test that enforces it

- **Recording the surface.** `tools/surface.py --write` records the frozen surface as `tests/surface/v1.0.0.json`, built by `inspect` from the live modules, with annotations as their source strings.
  - It is recorded once at 1.0.0 and never re-recorded, like `tests/determinism/`.
  - Each later minor adds its own `v1.N.0.json` at release, so names added in 1.1 are protected from 1.2 on.
  - The tool refuses to overwrite an existing file.
- **`tests/unit/test_surface.py`:**
  - checks the live code against every recorded file under the rules above;
  - fails if the current version's minor has no recorded file, so no minor releases without recording;
  - fails if an experimental module appears in a recorded file, or a frozen one is missing.
- **The test of the test:** one seeded break per rule, each applied to a copy of the recorded surface, each of which must fail:
  - a name removed;
  - a required parameter added;
  - a parameter reordered;
  - a default changed;
  - a protocol member added;
  - a field appended to a state record;
  - an error code changed;
  - a return annotation changed.
  - One allowed change of each permitted kind must pass.

## The exit test (SC-0018)

- **Every consumer at its `main`, unchanged.** The `downstream` jobs' refs move from 0.5's commits to TST `acc561a`, PT `cc4722d` and Plaza `090b2cd` (the release says so, as the workflow requires). On each:
  - golden snapshots;
  - state cache (TST's nine M30 runs, PT's nine runs, Plaza's twice);
  - stream and determinism tests;
  - PT's core-adoption and core-case tests, with SC-0019 decision 12's deselections.
- Locally, recorded in the CHANGELOG:
  - each game's `mypy` on the candidate (S5, S6 and S8 change annotations only);
  - Plaza's full unit suite on the candidate.
- **sim-core's own guards:**
  - `tests/determinism/` (corpus, exact corpus, both games' streams) unchanged and never re-recorded;
  - every fixture consumer's golden files unchanged;
  - the Windows determinism job green.
- **Adoption** (`docs/adoption.md`, 1.0): upgrading from any 0.5-0.7 pin changes nothing. A game takes S1-S3 and S5 when it chooses (Plaza: `source`, `require_param` in place of `_int_param`/`_str_param`, `check` in place of the double validation, `RivalHolding` as a frozen dataclass).

## Release

1. Build on `claude/sim-core-1-0-0-freeze-j94gnd`:
   - S1-S9 with tests;
   - SC-0022, and the ADR index;
   - `tools/surface.py`, `tests/surface/v1.0.0.json` and `tests/unit/test_surface.py`;
   - `simcore._experimental`;
   - the docstrings;
   - the downstream refs;
   - `docs/adoption.md`;
   - CHANGELOG `[1.0.0]`;
   - `LIFTED` gains `("1.0.0", ())`;
   - version `1.0.0` in `pyproject.toml` and `simcore.__version__`.
2. Push, and wait for `check`, `determinism`, `determinism (Windows)` and the three `downstream` jobs to go green.
3. The release commit carries `Release-Tag: v1.0.0`. CI's `release` job tags it.
4. Open a pull request into `main` and merge it with a merge commit, as 0.5 to 0.7 did. Confirm `v1.0.0` with `git ls-remote --tags origin v1.0.0`.
5. Never write to TST, PT or Plaza. Their adoption is their own milestone.

## Out of scope (1.x candidates, listed in SC-0022)

- An opt-in relaxation of the director's severity rule (Plaza PL-M8, PL-M8b).
- An exact `beta` and the audit of other libm-backed draws (TST M67r-A follow-up 6, PT).
- The automation, founder and family lift (SC-0021 decision 6; Plaza PL-M17/M18 as the second caller).
- `simcore.markets`' clamp order and its promotion into the freeze.
- Plaza PL-M1b's two people leftovers.
- A row-sync helper in `simcore_db` (Plaza PL-M3a1).
- PT's risk cases on `Case` and votes on `Body`; core action dataclasses.
- Not changed, after review: the release job's refusal of a malformed `Release-Tag` (PT-M24 follow-up). Failing loudly on a malformed release marker is the intended behaviour.

## Questions for Reece (proposed default first)

1. **Experimental set.** Default: `simcore.markets` and `Hooks` stay outside the freeze. Alternative: freeze `markets` now, after deciding the clamp-before-climate order (which would move PT's results if changed by default, so only an opt-in is possible either way).
2. **Result changes in 1.x.** Default: SC-0011 stands, so a change to any default-path result is 2.0, and a fix that moves results ships as an opt-in in a minor (as 0.6 did). Alternative: allow a minor that moves results, named in the CHANGELOG, which weakens what "1.x" promises consumers.
3. **`TurnContext` generic.** Default: not in 1.0. It stays typed on `CoreState`, and PT keeps its cast. A later minor may make it generic with a default once `typing_extensions` is declared as a dependency. It is installed already through pydantic, but it is not on ADR-0001's list, so adding it is your decision.
4. **Issue Reece77/Sim-core#2** (TST's 0.4 requests) shipped in 0.5.0 and is still open. Default: close it with a comment pointing to 0.5.0's CHANGELOG.

## Decisions made

1. **The freeze covers names, not modules wholesale.** About 760 public names across 90 modules. Nothing is renamed or hidden for 1.0: every name a game imports today stays where it is, so no adoption is forced.
2. **The surface file is the definition of "public"** rather than an `__all__` in every module. That avoids touching 90 files and changing no import.
3. **State records are classified by rule** (`*.models`, `seat_models`, `Case`, the governance records, the state classes) and recorded in the surface file. Parameter records that may grow are an explicit, short list.
4. **Reece's answers (2026-12-11):**
   - `simcore.markets` and `Hooks` are experimental;
   - SC-0011 stands for results;
   - `TurnContext` stays typed on `CoreState`, with no `typing_extensions`;
   - Sim-core#2 is closed with a pointer to 0.5.0.

### While building (2026-12-11)

5. **S1:** `Effect.of` gains no `source=` keyword, because Plaza's `add_heat` already has a param called `source`. The cause is set with `Effect(...).with_source(...)`, and `Effect.param(name)` reads a param.
6. **S6, narrowed by the exit test.** The first candidate typed `AreaContext.state` and `AreaOutcome.state` as `Any` and made `run_areas` generic. Plaza's mypy at its `main` then failed (`rivals_holdings.py:155`, returning `Any` from a function declared `CoreState`), because a field the caller reads acts as a return. The areas revert to `CoreState`, like `TurnContext`, and a test runs Plaza's pattern under `mypy --strict`. The protocols' state parameters (`Any`), `EffectRegistry.apply` (generic) and `gather_work` (`StateRoot`) keep the widening, since a widened parameter cannot narrow a caller.
7. **S8 was already settled in 0.4.** TST's `field(metadata=HIDDEN)` spelling dates from its v0.3.0 pin (`deaec50`). mypy `--strict` accepts `hidden_field()` without a default before a required field. 1.0 adds a test that both spellings are one marker.
8. **S9:** methods are matched only when called on an object; a bare name (`max(...)`) is matched against module-level and nested functions only. No attribute call that matched before stops matching, so the guard flags fewer lines, never more.
9. **The surface records re-exports**, so a name importable from a frozen module stays importable. It also records constants, type aliases (by source text, since some name types imported for type checking only), enums and errors' codes. Values are rendered canonically (sorted sets and mappings, no addresses), so the file is the same under any hash seed (tested).
10. **Appendable records:**
    - every Pydantic model;
    - `HiringAccounts`, `HiringKeys`, `HiringText`, `SearchRequest` and `AreaContext`.

    Every other dataclass's fields are frozen exactly, including those that no game holds today, which is the conservative reading of "state record".
11. **How a released file is protected.** The CHANGELOG section exists before a release as well as after, so it cannot mark a file as released. The tag can: `--write` refuses when the tag exists, and CI's `check` job (now fetching tags) fails if a tagged surface file differs from its tag.
12. **Downstream refs.** PT and Plaza merged after the brief was written (PT `7694fdb`, the PT-M27 brief; Plaza `dd9abc6`, PL-M9a). The refs are each `main` on 2026-12-11, with pins unchanged (PT v0.7.0, TST v0.6.0, Plaza v0.5.0).
