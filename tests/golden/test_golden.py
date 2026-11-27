"""Golden snapshots of the three fixture consumers (the golden framework both games use,
from `simcore_testing.golden`). Seeds 1-3, 24 turns each: per turn, the state digest, each
sub-state's digest, the KPIs and the balances. Never edit the files by hand: regenerate with
`uv run pytest tests/golden --update-golden` and record why in CHANGELOG.md. A change here is
a change to a result: it ships only in a minor (0.x) or major release (SC-0011).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from simcore_testing.golden import Golden, GoldenMismatch
from tests.consumers import harness, plaza_like, pt_like, tst_like

GOLDEN_DIR = Path(__file__).resolve().parent / "snapshots"
GAMES = {m.GAME: m.consumer for m in (pt_like, tst_like, plaza_like)}


@pytest.mark.parametrize("game", sorted(GAMES))
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_golden(game: str, seed: int, golden: Golden) -> None:
    golden.check(f"{game}_seed_{seed:02d}", harness.play(GAMES[game](), seed, 24))


def test_the_framework_reports_the_first_difference(tmp_path: Path) -> None:
    Golden(tmp_path, update=True).check("x", [{"a": 1}, {"a": 2}])
    Golden(tmp_path).check("x", [{"a": 1}, {"a": 2}])
    with pytest.raises(GoldenMismatch, match="record 1 differs in \\['a'\\]"):
        Golden(tmp_path).check("x", [{"a": 1}, {"a": 3}])
    with pytest.raises(GoldenMismatch, match="missing"):
        Golden(tmp_path).check("y", [])
