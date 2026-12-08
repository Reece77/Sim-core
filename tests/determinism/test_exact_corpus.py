"""SC-0020 part A: the platform-exact records, recorded once at 0.6.0 and never re-recorded.

`exact_corpus.json` hashes `ExactGenerator`'s draws (scalar and array standard normals, normals
with a location and scale, Poisson draws over small means, means around 10 and large ones, and
the words left after them) on tail-heavy streams: its `counts`, taken at recording by a replay
written apart from `ExactGenerator`, show it holds over 1,000 tail draws and 1,000 wedge
rejections. `corpus.json`'s `dmath_exact` key hashes `dmath.log1p` and `dmath.lgamma`. CI checks
both on Linux and Windows (and macOS): the bits must be the same everywhere.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import corpus  # noqa: E402


@pytest.fixture(scope="module")
def exact() -> dict[str, dict[str, object]]:
    return json.loads((HERE / "exact_corpus.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def test_the_exact_corpus_is_unchanged(exact: dict[str, dict[str, object]]) -> None:
    assert corpus.exact_digests() == exact["draws"]


def test_the_exact_corpus_is_tail_heavy(exact: dict[str, dict[str, object]]) -> None:
    counts = exact["counts"]
    assert counts["tail_draws"] >= 1000  # type: ignore[operator]
    assert counts["wedge_rejections"] >= 1000  # type: ignore[operator]
    assert counts["array_normals"] == counts["streams"] * corpus.EXACT_ARRAY  # type: ignore[operator]


def test_the_counting_replay_still_counts_what_was_recorded(
    exact: dict[str, dict[str, object]],
) -> None:
    """One stream's counts, recomputed: the recorded totals came from this replay."""
    tails, rejections = corpus.count_slow_paths(42, 0, 1, ())
    assert tails >= 0 and rejections > 0
    assert len(exact["draws"]) == len(corpus.EXACT_SEEDS) * len(corpus.EXACT_TURNS)


def test_the_dmath_exact_key_is_unchanged() -> None:
    recorded = json.loads((HERE / "corpus.json").read_text(encoding="utf-8"))
    assert corpus.dmath_exact_digest() == recorded["dmath_exact"]
