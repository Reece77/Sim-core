# SC-0009: Persistence and LLM helpers

**Status:** accepted (2026-11-27; plan 2.3, decision 4) · **Release:** 0.1.0

## Decision

1. **`simcore_db`** takes TST's newest files at `3da2f5b` (plan finding 3: PT's AS IS copies of `db/backup.py` are stale). Made game-neutral by parameters, not by forking behaviour: the fsync switch's environment variable (`session.make_engine(path, sync_env)`), the save suffix (every `backup` function's `suffix=`), and the migrations folder and current-turn SQL (`migrate.Migrator`). Added `turns.run_in_transaction` (one turn, one transaction: committed or rolled back whole) and `turns.SaveLocks` (the save's write lock; `SaveBusyError`), and the render half of the inbox (`inbox.render`). sim-core owns no table: each game keeps its models, mappers and Alembic chain.
2. **`simcore_llm`** takes TST's newest `llm/` (base, Claude adapter, offline adapters, settings and meter). Prompt kinds are strings each game defines; the classify schema is built from a game's own moves (`classify_schema`); the Claude adapter is told which text kinds use the story model; the mock takes game text hooks (TST's COO answer). The Anthropic SDK is imported only when the Claude adapter is built.
3. The meter's spend is real money in fractional cents (TST ADR-0005 section 6), not game money; it keeps TST's float.
4. History pruning and the inbox queries stay each game's (they are shaped by its tables): a follow-up when two games' tables agree.
