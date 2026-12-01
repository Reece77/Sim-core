# SC-0017: Org's phases and actions; seats, authority and pitches

**Status:** accepted (2026-12-01; SC-2c) · **Release:** 0.4.0

## Context

SC-0012 cut org's phases, rules, delegates, reports and actions, and seats, authority and pitches, from 0.2: sixteen domain imports and law-shaped seat data. PT's seat models are already digested under recorded names (`LIFTED`), so they may move if their field order and values are kept.

## Decision

1. **Seats are data.** Pydantic `SeatSchema`, `SeatsSchema`, `Guardrail` and `AuthorityDef`; who may hold a seat, its slots and its pitch kinds are strings, and a game subclasses the schema to narrow them and add fields (PT's `SeatDef`). Scoring (`weighted_score`, `shown_score`, `score_effect`, `fit_band_of`, `committee_effect`) takes its balance terms as protocols.
2. **The leadership sub-state is the core's** (`simcore.org.seat_models`): `SeatHolder`, `SeatAuthority`, `SeatDecision`, `Pitch`, `EntityLeadership` and `LeadershipState`, with PT's field order; `firm_id` → `entity_id`, `exco_*` → `committee_*`, `firms` → `entities`.
3. **Authority is a registry of acts.** `AuthorityKinds` registers the acts a holder may take; a game's one-off kinds cannot be registered (`OneOffError`). `run_holders` draws on the caller's stream keyed (seat index, entity, slot): the quality uniform first, then the rule's own draws on the same generator; the rules are game callables on a `HolderMonth`. PT's write-downs, waivers, rate policy, RFP pitches and plan creation are registered handlers.
4. **Pitches** (`draw_month_pitches`, `settle_pitch`, `decline_pitch`, `score_due_pitches`) run the cycle; candidates, quality, execution and measurement are the game's callables. **Reports** give the quarter's reporting holders and voice; the text requests stay the game's, so org does not depend on events.
5. **Org's phase, rules, actions and delegates** are general operations on `OrgState` (`build_org_view`, `supervisor_terms`, `put_unit`, `place_member`, `nudged_morale`, ...) and `work_plans` over a game-supplied `Delegation` protocol, returning `DelegateStep`s the game turns into its own replayable actions.
6. Core names differ from PT's wrappers where PT's no-copy guard would otherwise flag a PT name (`weighted_score` beside PT's `true_score`).

## Consequences

- PT keeps entering practices, its unit kinds, phase wiring, each seat's rule bodies, pitch kinds and reports' facts, and its action dataclasses (their replay payloads hold `firm_id` and `practice`). A local adoption on 0.4 passes PT's golden snapshots, the nine state-cache runs and 113 org-area tests; the save mapper keeps the stored JSON keys, so no migration is needed.
- Plaza's council seats and TST's executive seats can use the same machinery with their own data.
