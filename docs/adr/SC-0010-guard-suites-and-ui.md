# SC-0010: Shared guard suites and the UI shell

**Status:** accepted (2026-11-27; plan sections 3 and 6) · **Release:** 0.1.0

## Decision

1. **`simcore_testing`** holds the guards every game runs, as code a game calls with its own roots and banned packages: the purity scanner (from both games' `test_sim_purity.py`), the stream call-site check (`test_rng_call_sites.py`, accepting passed-in names), TST's float-money guard (`money_guard.py`), and the golden framework with a pytest plugin (`--update-golden`, a `golden` fixture). Games replace their copies in SC-2 and SC-3.
2. **sim-core's own guards** (all in `make check`): purity; no game nouns; the determinism corpus and both games' recorded draws; the stream registry and call sites; ledger, clamp, case, vote and codec properties; the phase registry; sub-states; hidden values; consumer contracts (`pt_like`, `tst_like`, `plaza_like`: 24 turns twice, any registration order, reload and resume); golden snapshots of all three; persistence and LLM tests.
3. **The UI shell** lives in `ui/` with `MANIFEST.json` (sha256 per file): TST's `formatMoney` and formatters, attribute ranges, slugs, their tests and four components, unchanged. Games copy it into `frontend/src/core/` and check the copy against the pinned tag's manifest (`tools/ui_manifest.py --check`). The screens that import a game's generated client wait for a client-neutral shape.
4. The downstream check (plan guard 12, running each consumer's golden snapshots against a candidate) starts once a consumer pins sim-core (SC-2), with the read token of plan decision 3.
