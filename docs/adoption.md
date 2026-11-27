# Adopting sim-core

What each game changes to run on a release. Measured against TST `main` `3da2f5b` and PT `main` `0329497`. Plan steps: PT adopts in **SC-2** (as "PT-M19a", alone, after PT-M18 merges and before PT-M19's code); TST in **SC-3** (its M56 slot, after M57 closes v6). Both must leave their golden snapshots and state caches **unchanged** (plan decision 8): any move that cannot is cut to the next release.

## Both games

1. **Depend on a tag.** `simcore[db,llm] @ git+https://github.com/Reece77/sim-core@v0.1.0` in `backend/pyproject.toml`, locked in `uv.lock`. CI and cloud sessions need read access to this private repository: a fine-grained read-only token as an Actions secret (plan decision 3), used by `uv sync` through a git credential. Add a test that fails on a non-tag pin.
2. **Streams.** Drop the core rows from `STREAM_IDS` and build the table at start-up with `StreamTable.build(own_rows, aliases=...)`; construct `RngFactory(seed, TABLE)`. Recorded in `tests/determinism/game_streams.json`: TST's 54 own rows (with `aliases={"board": "governance"}` and `legacy_reserved=True`) and PT's 59 (with `aliases={"partnership": "governance"}`) register cleanly and draw exactly as today. Neither table needs a renumbering. TST and PT draw the same for `retire` 12, which PT does not use yet.
3. **Money and deterministic maths:** import `simcore.kernel.money` and `simcore.kernel.dmath` instead of the games' copies (byte-identical apart from the errors import). Delete the copies (a "no shadow copies" test, plan guard 15).
4. **Errors:** game errors subclass `simcore.kernel.errors.SimError` (or the matching generic one: `NotFoundError`, `InvalidDataError`, ...); the API's code mapping is unchanged because the `code` strings are the same.
5. **Ledger** (SC-0004):
   - `LedgerEntry.company_id`/`firm_id` becomes `entity_id`; an entry names its `book` (the default book is `""`).
   - Reporting dimensions move into `LedgerLine.dims`: TST's `division_id`, PT's `practice` and `office_id`. Mappers write them to the same columns as today.
   - Balances are keyed `(entity, account, currency)`. A single-currency game adds `"USD"` in its mapper; account balances do not change.
   - Each game declares a `Chart`. The personal book (`9`) is a book; PT's client-money book (`C`, today `ClientBookEntry` beside the ledger) becomes a book, and its transfer to the firm for a paid bill a `BookBridge`.
6. **State and turn** (SC-0003, SC-0005): `GameState` becomes a `CoreState` with registered sub-states; `turn.py`'s `PHASES` tuple becomes registrations into the twelve slots. The acceptance test is the registered order reproducing today's tuple exactly (as `tests/consumers/{pt,tst}_like.py` show) and the golden snapshots and state cache unchanged. Fields of `TurnContext` that phases pass to each other (PT's `work`, `unserved`, `hiring_hook`, the rival moves) become `scratch` keys or stay on a game subclass of the context; `TurnResult`'s extra outputs (PT's client and personal books, TST's many) become scratch values the game's persist step reads.
7. **Snapshots:** `CompanySnapshot`/`FirmSnapshot` fields become `KpiProvider`s; the persisted `turn_snapshot` row keeps its columns (the provider names the same KPIs).
8. **Log items:** `LogItem.company_id`/`firm_id` becomes `entity_id`; `link_kind` is a `str` the game checks against its own `LinkKind` literal.
9. **Calendar:** TST calls `turn_to_ym(turn)` with no start, which keeps meaning January 2010 (the default). PT already passes `start` at every call site (checked: no call without it), so the default's change from 2005 to 2010 moves nothing; PT may drop its `DEFAULT_START`. TST keeps its `START_YEARS` check and `from_2010` series helper (game data rules).
10. **Hidden values** (SC-0008): mark hidden fields with `hidden_field()` (potential, hidden traits, true grades, a case's true odds, a rival's true values); make API response models and prompt inputs views; build prompts with `PublicFacts`. This changes no draw.
11. **Guards:** replace the games' purity, call-site and money-guard tests with calls into `simcore_testing` (their own roots and banned packages), and the golden `--update-golden` option with `simcore_testing.plugin`. The games keep their own golden scripts and snapshot files.
12. **Persistence and LLM:** take `simcore_db` (pass the game's suffix, sync variable and migrations folder) and `simcore_llm` (pass the story text kinds and the mock's text hooks) instead of local copies. Each keeps its own tables, mappers, Alembic chain, inbox queries and history pruning.

## Partner Track (SC-2)

- **Re-copying ends.** The six stale AS IS files of plan finding 3 (`llm/base.py`, `llm/anthropic_adapter.py`, `llm/offline.py`, `llm/settings.py`, `config.py`, `db/backup.py`) are replaced by `simcore_llm` and `simcore_db` (TST's newest), not re-copied. `VENDORED.md` shrinks to the UI files and the TST modules v3 still ports; `tools/check_vendored.py` checks `frontend/src/core/` against sim-core's `ui/MANIFEST.json`.
- **RNG:** PT's `RngFactory` refused negative turns and keys; sim-core accepts them (TST ADR-0024). Every draw PT makes today is unchanged; PT keeps refusing negative turns at its own boundary if it wants to.
- **Cases and votes:** checked against PT's code.
  - *Vote noise matches; weights do not:* PT's noise is `rng.stream(turn, "vote", vote_id, person_id).normal(0.0, sd)`, exactly `simcore.governance.ballot_noise` with `stream="vote"`, and its pass rule is the same comparison (`yes * 10000 >= threshold * (yes + no)`). But PT weighs ballots by `points: float` (lockstep points) where `Body` takes integer weights, so a fractional point total could tally differently. SC-2 either shows PT's points are always whole (then `int(points)` reproduces every vote) or widens `Member.weight` to exact rationals (a 0.2 interface change).
  - *Cases do not, yet:* PT's risk cases draw floats (`gen.random()`, `gen.normal(...)`) for stage lengths, drops, offers and outcomes, in its own order (`risk_case`: drop, offer, stage length, trial), while 0.1's machinery draws integers in a fixed order. SC-2 therefore adds a per-kind draw policy to `CaseKind` (stage length, outcome and range placement supplied by the game, with 0.1's draws as the default): an interface addition, so part of the 0.2 minor. If PT's three kinds cannot reproduce their draws through it, they wait for 0.3 under the plan's cut line; Plaza uses the default draws either way.
- **The SC-2 lift** (people, hiring, org with seats, authority and pitches, the actions and automation frameworks, events, founder, family) is not in 0.1; it is SC-2's work behind the 0.1 interfaces, released as 0.2. The plan's cut line (automation, founder and family to 0.3) still applies.
- **UI:** PT's `lib/format.ts` adds `formatHours` and `formatBpShort`; its `lib/attr.ts` takes `{lo, hi}` ranges and adds a strain band; `AttributeRange.tsx` follows. Either sim-core 0.2 takes PT's additions (`formatHours`, `formatBpShort`, a strain band) and settles one range shape, or PT keeps these three as ported files. `slug.ts`, `MoraleBar.tsx`, `ScreenState.tsx` and `ScreenErrorBoundary.tsx` are new to PT.
- **PT-M19:** the multi-currency ledger is built on SC-0004's currency dimension and `translate`, as a sim-core minor release made in PT-M19's lane.

## Tech Startup Tycoon (SC-3)

- **Only the kernel and registries** (plan decision 6): rng with the table above, money, dmath, ledger with its 1-book-plus-personal chart and `division_id` in `dims`, `simcore_db`, `simcore_llm`, the 225 state fields registered as sub-states in groups, and the 92 phase imports registered in the twelve slots. TST's own people, org, automation, events, founder and family stay TST's (SC-4 is deferred).
- **Golden snapshots and M30's state cache unchanged** is the exit test. The state digest TST's cache uses is TST's own; registering sub-states must not change what it hashes.
- **Ids 4, 5, 15, 16 and 18** stay TST's through `legacy_reserved=True`; no other game may use them.
- **Turn time:** the registries add one mapping lookup per sub-state access and one indirection per phase; TST's timing budgets (`make check-timing`) must hold.
- **No TST file changes in SC-1.** This report is for the TST session Reece authorises for SC-3.

## Plaza (PL-M0)

- Start on sim-core 0.2 (or 0.1 for the kernel, books, cases and governance if PL-M0 runs before SC-2 finishes). Register Plaza's streams from 20, avoiding 200-299. `tests/consumers/plaza_like.py` is a worked example of heat, territory, the dirty/clean books with a leaky bridge, investigations and the council; Plaza's real providers replace it, and its first territory milestone (PL-M3a) is the gate for freezing the interfaces at 1.0.
