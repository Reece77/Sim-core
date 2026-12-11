# SC-0022: 1.0, the interface freeze and the 1.x compatibility promise

**Status:** accepted (Reece, 2026-12-11, with the brief's four defaults) · **Release:** 1.0.0 · **Amends:** SC-0011 decision 1 (what needs a major release from 1.0); completes SC-0006's "frozen at 1.0", SC-0016 decision 3 and SC-0019 decision 10 · **Brief:** `docs/tasks/sim-core-1.0.md`

## Context

SC-0011 froze the interfaces "at 1.0", and SC-0019 decision 10 moved 1.0 to after Plaza's PL-M7, so that `EffectType` would have a third consumer, and `AreaRule` and a second governing body a real one. PL-M7 merged on 2026-12-10. Plaza's three interface reports (PL-M3a with its addenda, PL-M5a and PL-M7) and the briefs the three games merged since 0.5 name the points to settle first. The brief reviews each public interface and gives a verdict: freeze it, settle a named point first, or mark it experimental.

SC-0011 decision 1 said that from 1.0 "any change to an interface or to any result is a major". Read literally, adding a function would need 2.0. This ADR says what a 1.x minor may add and what needs 2.0, and records it so a test enforces it.

## Decisions

1. **What is frozen.** Every public name of every public module of `simcore`, `simcore_db`, `simcore_llm` and `simcore_testing`, as recorded in `tests/surface/v1.0.0.json`.
   - A name is public when it has no leading underscore and its module has none. `simcore._lifted` is the one exception, public as data (SC-0018).
   - Recorded for each name:
     - its kind;
     - a function's parameters (name, kind, position, annotation, whether it has a default, the default's value), its return annotation and its type parameters;
     - a class's bases;
     - whether a class is a protocol, and its members: methods, class and static methods, properties, and a protocol's attributes;
     - a dataclass's fields (name, annotation, whether it has a default) and its `frozen` and `slots`;
     - a Pydantic model's fields;
     - an enum's members;
     - an error's `code`;
     - a module constant's or type alias's value;
     - where a re-exported name comes from.
   - About 1,240 names in 86 modules.
   - The surface file is the definition of "public". Nothing was renamed or hidden for 1.0, so every import a game makes today keeps working.

2. **Experimental, outside the freeze** (`simcore._experimental`, Reece 2026-12-11, default 1):
   - `simcore.markets`: one release old, one caller (PT), and an unsettled order of operations (PT-M24 decision 10: `value_of` clamps the multiple before the climate scales it).
   - `simcore.interfaces.Hooks`: no game calls it.

   An experimental entry may change in any minor with a CHANGELOG note. It joins the freeze in a minor release, by removing it from `EXPERIMENTAL` and recording it in that release's surface file. Nothing frozen becomes experimental before 2.0.

3. **A 1.x minor may:**
   - add a module, function, class, protocol, constant, error (with a new `code`), core stream row (200-299) or re-export;
   - add a parameter that has a default: keyword-only, or after every existing positional parameter;
   - give a parameter a default it lacked;
   - add a method or property to a concrete class;
   - append a field that has a default to an **appendable record**:
     - every Pydantic model (a game's data schema, never held in state);
     - the dataclasses in `tools/surface.py`'s `APPENDABLE`: `HiringAccounts`, `HiringKeys`, `HiringText`, `SearchRequest` and `AreaContext`, which a game builds to call the core;
   - add opt-in behaviour whose default gives the old result to the bit (as 0.6's `exact=True`);
   - add exact methods to `ExactGenerator`;
   - promote an experimental entry into the freeze;
   - deprecate a name, in its docstring and the CHANGELOG. It is removed only in 2.0.

   A **widening** needs an allowance in that minor's surface file (`allowed`: name, change, reason):
   - a parameter's annotation widened;
   - a class or function made generic with a default for its type parameter (as `TurnContext` may become: decision 8);
   - a constant extended where the extension changes no result (such as a guard's `EXACT_CALLS`, which only reduces hits).

   The allowance is reviewed like code. It never covers a removal, a protocol member or a change to a state record's fields.

4. **2.0 is needed to:**
   - remove or rename a public name or module, or move a re-export;
   - remove, rename or reorder a parameter, or change its kind;
   - add a required parameter;
   - remove a default or change its value;
   - narrow a parameter's annotation or change a return annotation, without an allowance;
   - change a class's bases, or turn a protocol into a class or back;
   - **add a member to a protocol**. Games implement protocols structurally (SC-0019 decision 1), so a new need gets a new, optional protocol;
   - change **any field of a record that is not appendable**: add one (even with a default), remove, rename, move or retype one, or change `frozen` or `slots`. Partner Track's and Plaza's state digests hash a held record's class and its fields in order (SC-0012), so a new field moves their digests even at its default;
   - change an error's `code`, an enum's members, a constant's value or a type alias;
   - change any result on the default path: a draw, a rounding, an order, the codec's output or a digest. SC-0011's determinism contract stands (Reece 2026-12-11, default 2). A fix that would move a result ships as an opt-in in a minor, as 0.6's exact draws did.

   **Never, not even in 2.0:** the derivation and the stream ids (SC-0002).

5. **A patch** changes no interface and no result (SC-0011 decision 2).

6. **The enforcement** (`tools/surface.py`, `tests/unit/test_surface.py`, CI's `check` job):
   - **One file per minor.** `tools/surface.py --write` records `tests/surface/v<major>.<minor>.0.json` for the version in `simcore.__version__`, keeping its `allowed` list. A patch release uses its minor's file.
   - **The tests:**
     - the live surface must equal the current minor's file (so a minor cannot ship an unrecorded addition);
     - the live surface must be compatible, under decisions 3 and 4, with every recorded file of the same major;
     - experimental entries must be absent;
     - the recording must be the same in every process. Sets are sorted and object addresses removed, so a hash seed cannot move it.
   - **The test of the test.** Each rule of decision 4 is shown to fail on a seeded break: a removed name, a required parameter, a reorder, a changed default, a protocol member, a field appended to `Case`, a changed error code, a changed return, a retyped field, a changed constant, a removed method and a changed alias. Each change decision 3 permits is shown to pass.
   - **A released file is never rewritten.** `--write` refuses when the tag `v<major>.<minor>.0` exists. CI's `check` job fetches the tags and fails if any surface file differs from its tag's copy.

7. **The points settled in 1.0.0** (the brief's S1-S9). Each is additive, a typing widening, documentation or a guard fix, and none moves a result:
   1. **`Effect.source`** (`str = ""`, the last field) with `Effect.with_source` and `Effect.param`. `clamp_param` keeps the source. `Effect.of` is unchanged, so a param may still be named `source` (Plaza's `add_heat` has one). No game holds a `simcore.interfaces.Effect` in its state, so no digest moves. `simcore.events.models.Effect`, which PT's digest holds, is a different record and is not touched.
   2. **`require_param(effect, name, kind)`** for `int`, `float` and `str`: `int` refuses a bool and a float; `float` accepts an int and returns a float.
   3. **The clamp signal.** `EffectRegistry.check(effect) -> Checked(effect, clamped)` names the params the type changed, through `clamped_params(proposed, validated)`, so no `EffectType` implementation changes. `validate` and `apply` keep their signatures.
   4. **Effects move no money and write no log, by rule.** `EffectType.apply` returns the state root only. A cost or a report is the caller's, beside the effects, as Plaza already does (PL-M5b decision 3, PL-M7 decision 19).
   5. **Read-only names.** `key` on `KpiProvider`, `LedgerKpiProvider`, `AreaRule` and `WorkSource`, and `name` on `EffectType`, are read-only properties. A frozen dataclass satisfies them under `mypy --strict` (PL-M7 decision 3), and so does a plain attribute.
   6. **State typing.** `EffectType.apply` and `WorkSource.work` take the game's root as `Any`, as `KpiProvider` has since 0.4. `EffectRegistry.apply` is generic over the root and returns the type it is given. `gather_work` takes a `StateRoot`. No generic class is added, so no bare annotation in a game becomes an error.

      The areas (`AreaContext.state`, `AreaOutcome.state`, `run_areas`) **stay typed on `CoreState`**, as `TurnContext` does (point 7). The first candidate widened those fields to `Any`. The exit test's mypy run on Plaza at its `main` then failed: `rivals_holdings.py:155`, "Returning Any from function declared to return CoreState". A field the caller reads is a return, so widening it narrows what the caller can type. That is why decision 4 treats any change to a field's annotation as 2.0. A test now runs Plaza's pattern under `mypy --strict`.
   7. **`TurnContext` and the areas stay typed on `CoreState`** (Reece 2026-12-11, default 3). Python 3.12 has no TypeVar defaults, and `typing_extensions` is not on TST ADR-0001's list. A later minor may make it generic with a default, as an allowed widening, once that dependency is accepted. Until then, PT keeps its cast.
   8. **`hidden_field()` as a field specifier** was already settled in 0.4: type checkers see `dataclasses.field`, and `tests/unit/test_hidden_mypy.py` runs mypy on it. TST's `field(metadata=HIDDEN)` spelling (M67r-B) dates from its v0.3.0 pin. 1.0 tests that the two spellings are one marker (`HIDDEN_METADATA`).
   9. **The money guard.** `declared_floats` returns module-level and nested float functions only. Float methods and properties are `declared_float_methods`, matched only when called on an object (`terms.base()`). A protocol's float `max` no longer makes the builtin `max(...)` float (TST M67r-A decision 21). The guard flags fewer lines, never more.

8. **Rules documented rather than changed.** Each is stated in its docstring:
   - **Effects:** params are flat scalars; one change spread over several targets is several effects (PL-M5a point 2).
   - **KPIs:** a KPI is a number or None, and a band is stored as its index (PL-M7d decision 7).
   - **Areas:** the stream given to `run_areas` is that call site's own, because its keys (rule index, entity) can meet another site's keys (PL-M7 decision 2).
   - **Governance:** motion ids are the game's, so two bodies on one stream keep separate ranges (PL-M7 sub-task 5).
   - **Bridges:** a bridge's leakage is fixed, so leakage that varies by channel means one bridge per channel (PL-M4 decision 2).
   - **Views:** `@view` refuses a field named like a hidden field of its source, by design (SC-0008 decision 2; PL-M5b decision 10).

9. **Candidates for 1.x minors, not built here:**
   - an opt-in relaxation of the director's rule that every drawn category has templates of every severity (Plaza PL-M8, PL-M8b), which would change choices by default;
   - an exact `beta` and the audit of the other libm-backed draws (TST M67r-A follow-up 6; PT);
   - the automation, founder and family lift (SC-0021 decision 6);
   - `simcore.markets`' clamp order and its promotion into the freeze;
   - Plaza PL-M1b's people leftovers (a lateral recruit's starting-strain stream; `judgment_of_talent` by name), as keywords with defaults;
   - a row-sync helper in `simcore_db` (Plaza PL-M3a1);
   - PT's risk cases on `Case` and votes on `Body`; core action dataclasses.

   **Not changed:** the release job's refusal of a malformed `Release-Tag` (PT-M24 follow-up), because failing loudly is the intended behaviour.

## Verification

- The settled points' unit tests (`tests/unit/test_v10_interfaces.py`, including a mypy `--strict` run over frozen-dataclass implementations of every protocol), and all three fixture consumers' own effect types (`tests/consumers/test_effects_v10.py`).
- `tests/unit/test_surface.py`: the promise, and the test of the test.
- `tests/determinism/` and every fixture consumer's golden files unchanged.
- The downstream jobs: each consumer at its `main` of 2026-12-11 (TST `acc561a`, PT `7694fdb`, Plaza `dd9abc6`), with 1.0.0 in place of its pin. Results are in the CHANGELOG.

## Consequences

- Games upgrade from any 0.5-0.7 pin with no change and no result moving (`docs/adoption.md`, 1.0). Plaza may then:
  - set `source` on its effects;
  - replace `_int_param` and `_str_param` with `require_param`;
  - replace its double validation with `check`;
  - make `RivalHolding` a frozen dataclass.
- Every minor from now on records its surface file at release, and the `check` job holds tagged files to their tags.
- SC-0011's "a major from 1.0" now means decision 4 of this ADR. Its determinism contract is unchanged.
