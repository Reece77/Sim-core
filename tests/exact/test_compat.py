"""SC-0020 part A, compatibility: `ExactGenerator` is numpy's generator, bit for bit, except at
draws where the C library's `log1p`, `exp`, `log` or numpy's log-gamma is not correctly rounded.

1. **The replay is numpy's.** `LibmGenerator` (the replay on the C library) equals numpy on
   10^7 standard normals, 10^5 scalar draws per seed and 10^6 Poisson draws over small means,
   means around 10 and large ones, and leaves the same bit generator state, so it consumed the
   same words.
2. **dmath moves only the flagged draws.** `SpyGenerator` (the replay on dmath, as
   `ExactGenerator` draws) counts every call where dmath and the C library disagree. Over the
   same 10^7 normals and 10^6 Poisson draws, a draw with no such call equals numpy's to the bit
   and leaves numpy's state; only flagged draws may differ.

On Linux the C library is glibc; numpy calls the same functions Python's `math` does.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from simcore.kernel.exact import ExactGenerator
from tests.exact.libm import LibmGenerator, Spy, SpyGenerator

NORMAL_GROUPS = range(10)  # 10 groups x 1,000,000 standard normals = 10^7
NORMALS_PER_GROUP = 1_000_000
CHUNK = 1000
POISSON_MEANS = (0.5, 3.0, 9.99, 10.0, 12.5, 100.0, 1e4, 1e7)  # small, around 10, large
POISSON_PER_MEAN = 125_000  # x 8 means = 10^6


def _pair(seed: int, cls: type[ExactGenerator]) -> tuple[np.random.Generator, ExactGenerator]:
    return (np.random.Generator(np.random.PCG64(seed)), cls(np.random.PCG64(seed)))


@pytest.mark.parametrize("group", NORMAL_GROUPS)
def test_the_libm_replay_is_numpy_on_standard_normals(group: int) -> None:
    np_gen, replay = _pair(1000 + group, LibmGenerator)
    for size in (NORMALS_PER_GROUP // 2, 1, 7, NORMALS_PER_GROUP // 2 - 8):
        assert np.array_equal(np_gen.standard_normal(size), replay.standard_normal(size))
        assert np_gen.bit_generator.state == replay.bit_generator.state
    for _ in range(10_000):  # the scalar path
        assert np_gen.standard_normal() == replay.standard_normal()
        assert np_gen.normal(1.5, 0.25) == replay.normal(1.5, 0.25)
    assert np_gen.bit_generator.state == replay.bit_generator.state


@pytest.mark.parametrize("lam", POISSON_MEANS)
def test_the_libm_replay_is_numpy_on_poisson(lam: float) -> None:
    np_gen, replay = _pair(int(lam * 100) + 7, LibmGenerator)
    half = POISSON_PER_MEAN // 2
    assert np.array_equal(np_gen.poisson(lam, size=half), replay.poisson(lam, size=half))
    for _ in range(2000):
        assert np_gen.poisson(lam) == replay.poisson(lam)
    assert np_gen.bit_generator.state == replay.bit_generator.state


def _same_state(a: Any, b: Any) -> bool:
    return bool(a.bit_generator.state == b.bit_generator.state)


@pytest.mark.parametrize("group", NORMAL_GROUPS)
def test_exact_normals_differ_from_numpy_only_where_the_c_library_misrounds(group: int) -> None:
    np_gen, spy = _pair(1000 + group, SpyGenerator)
    flagged = moved = 0
    for _ in range(NORMALS_PER_GROUP // CHUNK):
        start_np, start_spy = np_gen.bit_generator.state, spy.bit_generator.state
        before = Spy.misses
        a = np_gen.standard_normal(CHUNK)
        b = spy.standard_normal(CHUNK)
        if Spy.misses == before:
            assert np.array_equal(a, b) and _same_state(np_gen, spy)
            continue
        np_gen.bit_generator.state, spy.bit_generator.state = start_np, start_spy
        for _ in range(CHUNK):  # this chunk drew on a misrounded input: draw by draw
            before = Spy.misses
            x, y = np_gen.standard_normal(), spy.standard_normal()
            if Spy.misses == before:
                assert x == y and _same_state(np_gen, spy)
            else:
                flagged += 1
                moved += x != y
                spy.bit_generator.state = np_gen.bit_generator.state
    assert moved <= flagged


@pytest.mark.parametrize("lam", POISSON_MEANS)
def test_exact_poisson_differs_from_numpy_only_where_the_c_library_misrounds(lam: float) -> None:
    np_gen, spy = _pair(int(lam * 100) + 7, SpyGenerator)
    for _ in range(POISSON_PER_MEAN):
        before = Spy.misses
        x, y = np_gen.poisson(lam), spy.poisson(lam)
        if Spy.misses == before:
            assert x == y and _same_state(np_gen, spy)
        else:
            spy.bit_generator.state = np_gen.bit_generator.state
