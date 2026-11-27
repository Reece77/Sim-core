# SC-0011: Versioning and releases

**Status:** accepted (2026-11-27; plan section 3, decision 9) · **Release:** 0.1.0

## Decision

1. **SemVer with determinism as the contract.** A patch changes no result: no draw, rounding, order or digest. Any change to an interface **or to any result** is a minor release while 0.x and a major from 1.0, with a CHANGELOG note saying which consumers' snapshots move and why. Interfaces freeze at 1.0, after Plaza's PL-M3a runs on them.
2. **What proves a patch:** `tests/determinism/` (never re-recorded), the consumers' golden files unchanged, and, from SC-2, each consumer's own golden snapshots and state cache run against the candidate.
3. **Consumers pin tags only** (`simcore @ git+https://github.com/Reece77/sim-core@vX.Y.Z`, locked to its commit); a test in each game fails on a branch pin (SC-2, SC-3).
4. **Tagging.** Cloud sessions cannot push tags. A release commit carries the trailer `Release-Tag: vX.Y.Z`; CI's `release` job, after every check passes on that push, verifies the tag matches `pyproject.toml` and `simcore.__version__` and that it does not exist, then creates the annotated tag. A tag is never moved or deleted.
5. Bugs flow sim-core-first: a core bug is fixed here, released, and taken up by each game in its own milestone.
