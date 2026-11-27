"""Guard 3 (plan section 6): the determinism corpus, and both games' recorded draws.

`corpus.json` hashes the derivation over seeds, turns (negative ones included), ids 1-299
and keys, plus fixed `money` and `dmath` results. `game_streams.json` holds TST's and PT's
own stream tables with digests of draws recorded from each game's own `RngFactory`
(TST `3da2f5b`, PT `0329497`). Neither file is ever re-recorded: a difference here moves
every game's results, so it can never ship as a patch (SC-0011).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

from simcore.kernel.rng import CORE_STREAMS, RngFactory, StreamTable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import corpus  # noqa: E402


@pytest.fixture(scope="module")
def recorded() -> dict[str, object]:
    return json.loads((HERE / "corpus.json").read_text(encoding="utf-8"))


def test_stream_corpus_is_unchanged(recorded: dict[str, object]) -> None:
    assert corpus.stream_digests() == recorded["streams"]


def test_money_corpus_is_unchanged(recorded: dict[str, object]) -> None:
    assert corpus.money_digest() == recorded["money"]


def test_dmath_corpus_is_unchanged(recorded: dict[str, object]) -> None:
    assert corpus.dmath_digest() == recorded["dmath"]


GAMES = json.loads((HERE / "game_streams.json").read_text(encoding="utf-8"))["games"]


@pytest.mark.parametrize("game", sorted(GAMES))
def test_each_game_table_registers_and_reproduces_its_draws(game: str) -> None:
    """The game's whole table, less the core rows, registers under SC-0002, and every one of
    its stream names draws exactly what the game's own RngFactory drew."""
    spec = GAMES[game]
    table = StreamTable.build(
        spec["streams"], aliases=spec["aliases"], legacy_reserved=spec["legacy_reserved"]
    )
    for name, digest in sorted(spec["draws"].items()):
        h = hashlib.sha256()
        for seed in (0, 42, 2**64 - 1):
            rng = RngFactory(seed, table)
            for turn in spec["turns"]:
                for key in spec["keys"]:
                    g = rng.stream(turn, name, *key)
                    h.update(
                        g.integers(0, 2**63, size=3, dtype="int64").tobytes()
                        + float.hex(float(g.random())).encode()
                    )
        assert h.hexdigest() == digest, f"{game}: stream {name!r} moved"


def test_core_names_keep_the_games_ids() -> None:
    for spec in GAMES.values():
        overlap = set(spec["streams"]) & set(CORE_STREAMS)
        assert not overlap
