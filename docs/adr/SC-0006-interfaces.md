# SC-0006: The interfaces

**Status:** accepted (2026-11-27; plan 2.1 and 2.4 item 5) · **Release:** 0.1.0 · **Stability:** 0.x until Plaza's PL-M3a runs on them; frozen at 1.0

## Decision

The extension points, each a `Protocol` exercised by all three fixture consumers:

1. **`KpiProvider`** (`key`, `kpis(state, entity) -> {name: int | float | None}`); `build_snapshot` merges providers, refusing a KPI named twice. Replaces both games' fixed snapshot dataclasses.
2. **`EffectType`** (`name`, `validate(effect) -> clamped effect`, `apply(state, effect)`), in an `EffectRegistry`. Every change proposed from outside the rules (an event choice, a case outcome, an LLM draft) is validated and clamped before it applies (TST ADR-0005).
3. **`AreaRule`** (`key`, `month(AreaContext) -> AreaOutcome`) with `run_areas`: each owned area's month in (area, entity) order, at an owner quality of skill plus noise drawn from the game's stream keyed (area index, entity) (PT's `auto_quality`).
4. **`WorkSource`** (`key`, `work(state, entity) -> WorkItem...`) with `gather_work`: integer units and values, sorted.
5. **`Hooks`**: one provider per named cross-system call (PT's `delegate_hiring`, `partner_flight`).
6. **`DataRegistry`**: each game registers its data sections' Pydantic models; loading fails on a missing, unknown or invalid section (TST ADR-0008). Reading YAML stays in the game's loader.

PT's law-specific views (`MatterBillingView`, ...) stay in PT. Plaza's heat (a sub-state, a KPI provider, an effect type and a phase) and territory (a sub-state, a work source, an area rule and a contest phase) are built on these in `tests/consumers/plaza_like.py`, from Plaza's design, not its code.
