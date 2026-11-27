# SC-0002: The RNG stream policy

**Status:** accepted (2026-11-27; plan section 4 and decision 7) · **Release:** 0.1.0

## Decision

1. **The derivation never changes.** `SeedSequence(entropy=master_seed, spawn_key=(turn_key(turn), id, *key))`, generator `PCG64`, exactly TST `tst/sim/rng.py` at `3da2f5b`: a negative turn or key part enters as `2**32 + |x|` (TST ADR-0024); from 0 everything enters as itself, which is PT's derivation too. `simcore.kernel.rng.derive` is the derivation by id.
2. **Ids 1-19 are the core's, with TST's names and meanings:** `people_gen` 1, `hiring` 2, `morale` 3, `events` 6, `founder` 7, `growth` 8, `reveal` 9, `tags` 10, `resign` 11, `retire` 12, `actions` 13, `delegate` 14, `governance` 17, `poach` 19; `misc` 99 is for tests everywhere.
3. **Id 17 is `governance`.** TST registers `board` and PT `partnership` as **aliases** of it, so neither game's draws move and the core names no game's body.
4. **Ids 4, 5, 15, 16 and 18 are game-defined** (TST's `market`, `rivals`, `product_dev`, `finance`, `rival_spawn`). The core never draws on them; a table registers them only with `legacy_reserved=True`, which only TST passes.
5. **Ids 200-299 are reserved** for streams the core adds later.
6. **Each game registers its own table at start-up** with `StreamTable.build(game, aliases=..., legacy_reserved=...)`, in 20-199 or from 300. Registration fails on a core name, a core or reserved id, an alias clash or a duplicate. Two games may use the same id for different streams: a save belongs to one game.
7. **Core machinery draws only on a core name or a stream the caller passes in** (cases, votes, areas). PT's `vote` 28, `risk_case` 141 and `auto_quality` 60 stay PT's, and Plaza's stay Plaza's. The call-site guard accepts a name that is a parameter of the enclosing function.
8. **A shared world later** would add a game-namespace part to the spawn key only in shared-world saves. Nothing is built for it.

## Verification

`tests/determinism/corpus.json` hashes draws over seeds, turns (-24..719), ids 1-299 and keys; `game_streams.json` holds TST's and PT's full tables (54 and 59 own rows after the core rows are removed) with draws recorded from each game's own `RngFactory`. Both register under these rules and reproduce every draw (9,714 draw sets checked against both games' code in the SC-1 session). Neither file is ever re-recorded.
