# SC-0012: The 0.2 lift from Partner Track

**Status:** accepted (2026-11-28; plan step 2, PT-M19b) · **Release:** 0.2.0

## Context

The plan's step 2 lifts Partner Track's general modules into sim-core behind the 0.1 interfaces, with Partner Track's golden snapshots and `tests/fixtures/state_hashes.json` unchanged and never re-recorded (plan decision 8). Two facts shape what can move.

1. **PT's state digest names each dataclass by its module.** `ptk.balance.state_cache.Digester` hashes `dc:{module}.{qualname}` and the fields in order, so moving any class held in the state changes every hash although no value changes. Reece decided (2026-11-28) that PT's digester encodes each lifted class under the name it was recorded under, through an explicit one-to-one table (`LIFTED`, with a test that each side is unique, each class exists and no live PT class carries a recorded name). A lifted class therefore keeps its **field order and values exactly**; only its module and its field names may change.
2. **No game nouns in `simcore/`.** Lifted code takes general names: an entity, an area (PT's practices), a tier, admissions, a unit kind, a channel. A field rename moves no digest (fields are hashed by value, in order).

## Decision

1. **Lifted in 0.2, behaviour unchanged to the bit** (PT's golden snapshots and state cache prove it):
   - `simcore.people`: models, formulas, generation (a role's tier draw, portability and admissions are passed in), growth, reveal, strain (the starting-strain stream is passed in) and the people phase (on any state holding sim-core's people tuples; the strain factor is passed in). Balance sections that are generic are shared Pydantic schemas (`simcore.people.config`); what the code reads of a game's own data is declared as `Protocol`s.
   - `simcore.hiring`: the search, candidate, offer, per-person state and pay-policy models, and the offer, morale and resignation formulas (their balance terms as `Protocol`s).
   - `simcore.org`: the unit, membership, plan, org-person, nudge and org-state models, and the span, manager-quality, morale-term, mentoring, raise and pitch formulas.
   - `simcore.actions`: the dispatcher as `ActionRegistry` (kinds and handlers, lookup by exact class, a fallback, payloads for replay).
   - `simcore.kernel.fastcopy` (PT-M18's `replace`), and the errors those modules raise (`InvalidPersonError`, `UnknownKnowledgeActionError`, `InvalidActionError`, PT's codes).
2. **Cases:** `CaseKind.draws`, a per-kind `DrawPolicy` (the month's draws, a stage's end, the outcome's side, the shown range's placement). `IntegerDraws`, the default, is 0.1's draws exactly; `UniformSlots` is PT's risk cases' (one vector of uniforms a month, each decision its own slot), and PT shows it reproduces its claims', discipline cases' and inquiries' stage ends and outcomes from PT's own streams (`tests/unit/test_core_cases.py` in PT).
3. **Governing bodies:** `Member.weight` is exact, `int` or `Fraction`. PT's lockstep points are not always whole (they step by 2.5 and a promise adds any amount), so an integer weight could not tally them; `Fraction(points)` is exact.
4. **UI:** one range shape, `{lo, hi}` (PT's, and the engines' `Span`), the strain band beside the morale band, PT's `byStrength`, and `formatHours` and `formatBpShort`.
5. **Cut to 0.3**, each because moving it would mean redesigning an interface in the milestone whose exit test is "no result moves", not because a draw cannot be reproduced:
   - hiring's phases and actions (searches, campus, payroll, morale and departures, tag reveals, the delegate hook): ten PT domain imports (pay scales, offices, the macro's lateral market, pro bono, rankings, reputation) and the whole game state; they need a recruiting-context provider;
   - org's phases, rules, delegates, reports and actions, and seats, authority and pitches: sixteen domain imports and law-shaped seat data;
   - the events framework (director, triggers, effects, templates, rendering, colleagues, the LLM text kinds, PT's event service and validator): its records carry a client, a matter and a practice in digest order, and its triggers and effects are law's; it needs a subject/target design;
   - `automation/`, `founder/` and `family/` (the plan's cut line);
   - PT's risk cases on `Case` and its votes on `Body`: their records carry more than `Case`/`Motion` (merit ranges, sizes, demands, offers; float tallies) and are in PT's digest, and claimants' drops and offers are monthly events the machinery does not run. The draw policy and exact weights they need are in 0.2.
6. PT-M19a's cuts 1-2 (the entry type with `entity_id`/`dims`, balances keyed by currency) go to PT-M19 as a feature change with a recorded re-record, as its brief says. Cuts 3-5 (`GameState` as a `CoreState`, `LogItem`'s `entity_id`, the inbox's render half) stay cut: the first changes the root's digest structure, which the alias table cannot hide; the other two were not attempted.

## Consequences

- Plaza can start on people, hiring's and org's models and formulas, the action registry, cases with either draw policy, and bodies with exact weights. It writes its own recruiting, org and event phases until 0.3.
- TST (SC-3) takes the kernel and registries only, as before; nothing here changes what TST would adopt.
- Every interface stays 0.x (SC-0006) until Plaza's PL-M3a.
