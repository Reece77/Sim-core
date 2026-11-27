# SC-0001: The package and its boundary

**Status:** accepted (2026-11-27, SC-1 session, from the accepted plan) · **Release:** 0.1.0

## Context

Reece decided (2026-11-26) that TST, PT and Plaza are written concurrently on a shared core rather than by copying (plan, "Why a shared core"). PT's port of TST's kernel had already drifted after nine days (plan finding 3).

## Decision

1. **One repository, one distribution (`simcore`), four import packages.** `simcore` is the pure core; `simcore_db` and `simcore_llm` are its impure helpers, installed through the `db` and `llm` extras; `simcore_testing` is the guard suites and golden framework the games reuse. The plan named three packages; the fourth exists so the guards are shared code, not a fourth copy of each test (SC-0010).
2. **The boundary.** `simcore` imports only the standard library's pure modules, numpy and pydantic. It never imports the other three packages, any game, the clock, the network or the filesystem (`tests/unit/test_purity.py`). It names no game concept (`tests/unit/test_no_game_nouns.py`).
3. **0.1 holds** the kernel (rng and stream registry, money, dmath, scale, calendar, log, errors, ledger, hidden values), composable state, the phase registry and turn runner, the interfaces and data registry, the case machinery and governing bodies (SC-0007), `simcore_db`, `simcore_llm`, `simcore_testing`, the UI shell and three fixture consumers.
4. **0.1 does not hold** PT's people, hiring, org, actions, automation, events, founder and family packages: they move in SC-2 (0.2), behind these interfaces, with PT's golden snapshots unchanged. Nothing for them is stubbed here.
5. **Sources.** Kernel from TST `3da2f5b` (money and dmath are byte-identical in both games; the RNG derivation is TST's, which covers PT's); the calendar from PT `0329497`; `db`, `llm` and the UI from TST's newest files (plan decision 4). Each moved file's docstring names its source and what changed.

## Consequences

- A game imports `simcore` for the pure core and its extras for persistence and the LLM; nothing in the core forces SQLAlchemy or the Anthropic SDK on a consumer.
- Moving a module in later needs an ADR only if it adds an extension point.
