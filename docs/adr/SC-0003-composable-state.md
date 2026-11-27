# SC-0003: Composable state

**Status:** accepted (2026-11-27; plan 2.4 item 1) · **Release:** 0.1.0

## Decision

1. A game's state is a `CoreState`: `SaveMeta` (name, master seed, game id, the month of turn 0, the first turn played, status), the turn, and a mapping of **registered sub-states**, sorted by key. TST's 225-field `GameState` and PT's 25-field one become groups of sub-states.
2. A sub-state is a frozen dataclass declared with `SubStateSpec(key, type, empty, version)`. Access is by type (`state.sub(T)`); `with_sub(value)` returns a new state; an unregistered type is refused. The registry freezes when the first state is built.
3. **One canonical codec** (`simcore.state.codec`) is both the save mapper contract and the digest: ints, strings, bools, None, floats (by `repr`, so bit-exact), literals, `type` aliases, optionals, tuples, mappings and nested frozen dataclasses. Anything else is refused when the sub-state registers.
4. `encode_state`/`decode_state` round-trip a state; a save missing a registered sub-state, carrying an unknown one or at another schema version fails to load. `state_digest` is sha256 over the canonical JSON; `sub_digests` says which sub-state moved.
5. The core owns no entity sub-states in 0.1; people, employments and reveals join in 0.2.

## Consequences

- A game keeps its own tables and mappers; the codec's output is what it may store as a blob, or what its mapper must round-trip to (checked by `tests/consumers/test_consumers.py`'s reload test).
- A sub-state's schema change bumps its `version` and ships with a migration in the game.
