"""Guard 4 (plan section 6; SC-0002): the stream registry, and seeded RNG behaviour (TST
`test_rng.py`, ADR-0024's negative turns)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from simcore.kernel.errors import InvalidSeedError, StreamRegistrationError, UnknownStreamError
from simcore.kernel.rng import (
    CORE_RESERVED,
    CORE_STREAMS,
    CORE_TABLE,
    GAME_DEFINED_IDS,
    NEGATIVE_TURN_BASE,
    RngFactory,
    StreamTable,
    derive,
    spawn_key,
)
from simcore_testing.call_sites import PASSED_IN, check_call_sites, stream_calls

ROOT = Path(__file__).resolve().parents[2]

FROZEN_CORE = {
    "people_gen": 1,
    "hiring": 2,
    "morale": 3,
    "events": 6,
    "founder": 7,
    "growth": 8,
    "reveal": 9,
    "tags": 10,
    "resign": 11,
    "retire": 12,
    "actions": 13,
    "delegate": 14,
    "governance": 17,
    "poach": 19,
    "misc": 99,
}


def test_core_ids_are_frozen() -> None:
    """Ids 1-19 (and 99) never move: they are part of every draw."""
    assert dict(CORE_STREAMS) == FROZEN_CORE
    assert {4, 5, 15, 16, 18} == GAME_DEFINED_IDS
    assert (CORE_RESERVED.start, CORE_RESERVED.stop) == (200, 300)
    used = set(FROZEN_CORE.values())
    assert used.isdisjoint(GAME_DEFINED_IDS)
    assert not used & set(CORE_RESERVED)


@pytest.mark.parametrize(
    ("game", "kwargs", "message"),
    [
        ({"growth": 50}, {}, "core stream"),
        ({"mine": 8}, {}, "core range"),
        ({"mine": 4}, {}, "core range"),  # game-defined ids need legacy_reserved
        ({"mine": 99}, {}, "reserved"),
        ({"mine": 200}, {}, "reserved"),
        ({"mine": 299}, {}, "reserved"),
        ({"a": 30, "b": 30}, {}, "already used"),
        ({"a": 0}, {}, "positive int"),
        ({"a": True}, {}, "positive int"),
        ({}, {"aliases": {"board": "nonsense"}}, "core stream"),
        ({"board": 40}, {"aliases": {"board": "governance"}}, "clashes"),
        ({}, {"aliases": {"growth": "governance"}}, "clashes"),
    ],
)
def test_registration_refuses(
    game: dict[str, int], kwargs: dict[str, object], message: str
) -> None:
    with pytest.raises(StreamRegistrationError, match=message):
        StreamTable.build(game, **kwargs)  # type: ignore[arg-type]


def test_legacy_reserved_ids_and_aliases() -> None:
    table = StreamTable.build(
        {"market": 4, "finance": 16, "fx": 75, "late": 300},
        aliases={"board": "governance"},
        legacy_reserved=True,
    )
    assert table.id_of("market") == 4
    assert table.id_of("board") == table.id_of("governance") == 17
    assert table.id_of("late") == 300
    with pytest.raises(StreamRegistrationError):
        StreamTable.build({"mine": 7}, legacy_reserved=True)  # 7 is core, not game-defined


def test_an_alias_draws_what_its_core_stream_draws() -> None:
    table = StreamTable.build(aliases={"partnership": "governance"})
    rng = RngFactory(5, table)
    a = rng.stream(3, "partnership", 1, 2).integers(0, 2**62, 4)
    b = rng.stream(3, "governance", 1, 2).integers(0, 2**62, 4)
    assert a.tolist() == b.tolist()


def test_unknown_stream_and_bad_inputs() -> None:
    rng = RngFactory(1)
    with pytest.raises(UnknownStreamError):
        rng.stream(0, "nonsense")
    for bad in (-1, 2**64, True, 1.5):
        with pytest.raises(InvalidSeedError):
            RngFactory(bad)  # type: ignore[arg-type]
    with pytest.raises(InvalidSeedError):
        rng.stream(0, "growth", True)  # type: ignore[arg-type]
    with pytest.raises(InvalidSeedError):
        rng.stream(NEGATIVE_TURN_BASE, "growth")
    with pytest.raises(InvalidSeedError):
        rng.stream(0, "growth", -NEGATIVE_TURN_BASE)


def test_same_inputs_same_draws_and_streams_are_independent() -> None:
    a, b = RngFactory(42), RngFactory(42)
    assert a.stream(5, "growth", 3).random() == b.stream(5, "growth", 3).random()
    draws = {
        (t, n, k): RngFactory(42).stream(t, n, k).random()
        for t in (0, 1)
        for n in ("growth", "reveal")
        for k in (1, 2)
    }
    assert len(set(draws.values())) == len(draws)


def test_negative_turns_follow_adr_0024() -> None:
    """From 0 the spawn key is (turn, id, *key) (PT's and TST's derivation); before 0 a turn
    or key enters as NEGATIVE_TURN_BASE + |x|, which no reachable turn meets."""
    assert spawn_key(5, 8, 3) == (5, 8, 3)
    assert spawn_key(-24, 8, 3) == (NEGATIVE_TURN_BASE + 24, 8, 3)
    assert spawn_key(2, 8, -1) == (2, 8, NEGATIVE_TURN_BASE + 1)
    seq = np.random.SeedSequence(entropy=9, spawn_key=(3, 8, 1))
    assert derive(9, 3, 8, 1).random() == np.random.Generator(np.random.PCG64(seq)).random()


def test_every_core_call_site_uses_a_core_or_passed_in_name() -> None:
    """TST ADR-0013 in the core: a literal core name used once, or a name the caller passes
    (SC-0002 rule 4)."""
    files = sorted((ROOT / "simcore").rglob("*.py"))
    assert check_call_sites(files, ROOT, CORE_TABLE) == []
    passed = [w for f in files for n, w in stream_calls(f, ROOT) if n == PASSED_IN]
    assert passed, "the core's machinery takes its streams from the caller"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("a = rng.stream(t, 'growth', 1)\nb = rng.stream(t, 'growth', 2)\n", "already used"),
        ("name = 'growth'\na = rng.stream(t, name)\n", "a literal or a parameter"),
        ("a = rng.stream(t, 'nonsense')\n", "unknown stream"),
    ],
)
def test_call_site_scanner_catches(tmp_path: Path, source: str, expected: str) -> None:
    module = tmp_path / "bad.py"
    module.write_text(source)
    problems = check_call_sites([module], tmp_path, CORE_TABLE)
    assert any(expected in p for p in problems), problems


def test_call_site_scanner_accepts_parameters(tmp_path: Path) -> None:
    module = tmp_path / "ok.py"
    module.write_text("def f(rng, t, stream):\n    return rng.stream(t, stream, 1)\n")
    assert check_call_sites([module], tmp_path, CORE_TABLE) == []
    assert check_call_sites([module], tmp_path, CORE_TABLE, allow_passed_in=False) != []
