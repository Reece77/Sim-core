# SC-0016: A game's own root as its state root; the log item and the inbox's render half

**Status:** accepted (2026-12-01; SC-2c) · **Release:** 0.4.0

## Context

PT-M19a cut three moves that SC-0012 carried to 0.3 and 0.3 did not take (PT-M19a's cuts 3-5):

3. **`GameState` as a `CoreState`.** Partner Track's state cache hashes its root dataclass by module, name and fields in order (`ptk.balance.state_cache.Digester`). A `CoreState` root (meta, turn, a mapping of sub-states) has another class and another shape, so every recorded hash would move, and the alias table of SC-0012 renames classes but cannot reshape one. `KpiProvider` and `build_snapshot` were typed on `CoreState`, so PT's snapshots were cut with it.
4. **`LogItem.entity_id`.** sim-core's `LogItem` has had `entity_id` and a string `link_kind` since 0.1; PT kept its own with `firm_id` and its `LinkKind` literal.
5. **The inbox's render half.** `simcore_db.inbox.render` took sim-core's own `InboxTemplate` only; PT's templates are its own Pydantic model, and PT's row builder filtered and rendered in one function.

The exit test is unchanged: no consumer's results move, and PT's golden snapshots and `state_hashes.json` are unchanged on 0.4.

## Decision

1. **A state root is a protocol, and a game may keep its own root.** `simcore.state.StateRoot` is what the core's machinery needs of a state: `turn`, `sub(T)`, `with_sub(value)`, `with_turn(turn)`. `CoreState` satisfies it, and so does any frozen dataclass that mixes in `RootState`: it declares `__substates__` (its `SubStateRegistry`) and holds each registered sub-state as its own field named by the sub-state's key. The mixin adds no field and no slot, so the root's class, module and field order are the game's own and a digest by class and fields does not move. `check_root(cls)` refuses a root that is not frozen, has no `int` `turn`, or lacks a registered sub-state's field of its type. `root_digest` and `root_sub_digests` are the root's canonical digests.
2. **KPI providers take the game's root.** `KpiProvider.kpis` and `LedgerKpiProvider.ledger_kpis` take `state: Any` (an implementation types it as its own root), and `build_snapshot` reads a `StateRoot`. This is backwards compatible: a provider typed on `CoreState` still conforms.
3. **The turn stays typed on `CoreState` in 0.x.** `advance_turn` runs a `RootState` at run time (it calls `with_turn` only), and every fixture consumer replays identically on its own root. Typing `TurnContext` generically would make every bare `TurnContext` annotation in a game an error under `mypy --strict` (`disallow_any_generics`), which 3.12 cannot avoid without a TypeVar default (PEP 696, 3.13). Until 1.0, a game whose phases take its own root keeps the `cast` it uses today.
4. **The log item is sim-core's.** Nothing in the core changes: a game re-exports `simcore.kernel.log.LogItem` and `inbox_item` (`firm_id` becomes `entity_id`) and checks `link_kind` against its own literal where it writes inbox rows.
5. **The inbox's render half takes the game's templates.** `render` reads any template with a `title` and a `body` (`TemplateText`), and `render_items(items, entity_id, templates)` returns the entity's templated items with their text, in emission order (`RenderedItem`). The rows, queries and read state stay each game's.

## Consequences

- PT adopts cuts 3-5 with no fixture change: a local adoption on 0.4 (`GameState(RootState)` with `__substates__ = SUB_STATES`, sim-core's `LogItem`, the inbox through `render_items`) passes PT's golden snapshots and all nine state-cache runs (docs/adoption.md, 0.4).
- Plaza and TST may keep `CoreState`; a game that already has a root (TST's 225 fields) can become a state root without restructuring it, which is what SC-3 needs.
- At 1.0 (after PL-M3a), `TurnContext` may become generic over the root, if the games' Python allows TypeVar defaults by then.
