# SC-0005: The phase registry

**Status:** accepted (2026-11-27; plan 2.4 item 1) · **Release:** 0.1.0 · **Builds on:** TST ADR-0006, ADR-0012

## Decision

1. **Twelve fixed slots** in ADR-0006's order: `decisions`, `actors`, `progress`, `operations`, `revenue`, `costs`, `financing`, `people`, `world`, `checks`, `report`, `requests` (`simcore.turn.SLOTS`, with both games' phase names beside each).
2. A game registers `(slot, name, fn, after=..., before=...)`. Inside a slot the order is a topological sort of the constraints with the **name as the tie-break**; a constraint on an earlier slot's phase is satisfied by the slots; one on a later slot's phase, an unknown name, a duplicate or a cycle fails. The order is frozen once and printed by `describe()`.
3. Registration order and import order cannot change the order (guarded over every permutation in `tests/unit/test_registries.py`, and by shuffling all three consumers).
4. A phase is a pure `TurnContext -> TurnContext`. The context carries state, decisions, the RNG factory, the game's balance and data, the chart, the running balances, entries, log and snapshot, and `scratch` for per-turn values one phase leaves for a later one. `advance_turn` runs the frozen order, builds the snapshot from KPI providers if no phase did, and moves the turn on.

## Consequences

- SC-2's acceptance test is that PT's registered order reproduces its hand-wired `turn.py`; `pt_like` and `tst_like` already show both games' twelve names landing in their own order.
