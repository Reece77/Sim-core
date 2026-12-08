"""SC-0020 part A: Hypothesis properties of `ExactGenerator`."""

from __future__ import annotations

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.kernel.exact import ExactGenerator

seeds = st.integers(min_value=0, max_value=2**64 - 1)
finite = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False)
scales = st.floats(min_value=0.0, max_value=1e3, allow_nan=False)


def _gen(seed: int) -> ExactGenerator:
    return ExactGenerator(np.random.PCG64(seed))


@settings(max_examples=200, deadline=None)
@given(seeds, finite, scales, st.integers(min_value=1, max_value=50))
def test_normal_is_loc_plus_scale_times_the_standard_normal(
    seed: int, loc: float, scale: float, n: int
) -> None:
    a, b = _gen(seed), _gen(seed)
    for _ in range(n):
        assert a.normal(loc, scale) == loc + scale * b.standard_normal()
    assert a.bit_generator.state == b.bit_generator.state  # the same words


@settings(max_examples=200, deadline=None)
@given(seeds, st.integers(min_value=0, max_value=400), finite, scales)
def test_size_n_equals_n_scalar_draws(seed: int, n: int, loc: float, scale: float) -> None:
    a, b = _gen(seed), _gen(seed)
    assert a.standard_normal(n).tolist() == [b.standard_normal() for _ in range(n)]
    assert a.normal(loc, scale, size=n).tolist() == [b.normal(loc, scale) for _ in range(n)]
    assert a.bit_generator.state == b.bit_generator.state


@settings(max_examples=200, deadline=None)
@given(
    seeds,
    st.one_of(
        st.floats(min_value=0.0, max_value=12.0),
        st.floats(min_value=0.0, max_value=1e9),
    ),
    st.integers(min_value=0, max_value=30),
)
def test_poisson_is_a_non_negative_integer_and_size_n_is_n_draws(
    seed: int, lam: float, n: int
) -> None:
    a, b = _gen(seed), _gen(seed)
    draws = a.poisson(lam, size=n)
    assert draws.dtype == np.int64 and bool((draws >= 0).all())
    singles = [b.poisson(lam) for _ in range(n)]
    assert all(type(k) is int and k >= 0 for k in singles)
    assert draws.tolist() == singles
    assert a.bit_generator.state == b.bit_generator.state
