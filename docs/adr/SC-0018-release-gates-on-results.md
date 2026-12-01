# SC-0018: A release gates on consumers' results, not on their adoption

**Status:** accepted (Reece, 2026-12-01; SC-2c) · **Release:** 0.4.0 · **Amends:** SC-0010 decision 4 (the downstream check)

## Context

CI's `downstream` job (plan guard 12) runs Partner Track at a fixed commit with the candidate in place of its pin. In 0.4 it also ran PT's `test_no_lifted_module_has_a_copy_in_ptk`, which asserts that PT defines no public name a lifted sim-core module defines. A release that lifts new code fails that guard by construction until PT adopts the release: on 0.4, 61 clashes, all PT code 0.4 lifts and PT has not yet deleted. PT's golden snapshots and all nine state-cache runs passed, as PT stands and with every 0.4 lift adopted together.

## Decision (Reece, 2026-12-01)

1. **A release's downstream exit test is unchanged results** on every consumer at its `main`: golden snapshots, state cache and determinism, plus the consumer's tests of the core's behaviour (PT's `test_core_adoption.py` and `test_core_cases.py`).
2. **Each consumer's no-copy guard is enforced in that consumer, at its pinned version**, not by a sim-core release. The `downstream` job deselects `tests/unit/test_core_adoption.py::test_no_lifted_module_has_a_copy_in_ptk`, with that reason in the workflow.
3. **sim-core publishes what it lifted, as data:** `simcore._lifted` lists the modules each release lifted (`LIFTED`, append-only), with `lifted_in(version)` and `lifted_through(version)`, so a consumer's guard checks against exactly the version it pins. A test fails if a module of a lifted package is not listed, or a listed release has no CHANGELOG section.

## Consequences

- 0.4 releases with PT's results unchanged; PT's adoption milestone (PT-M19c) re-enables its guard at its new pin, reading `lifted_through(simcore.__version__)` rather than scanning whole packages.
- A release that lifts code still cannot move a consumer's results: that remains the gate.
