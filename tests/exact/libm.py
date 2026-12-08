"""The replay on the platform's C library: `ExactGenerator`'s algorithms with numpy's own maths.

`LibmGenerator` must equal numpy's `Generator` to the bit on every draw and leave the same
state (the same words consumed); that proves the replay is numpy's. `SpyGenerator` draws with
`dmath` (as `ExactGenerator` does) and counts every call where `dmath` and the C library differ,
so a test can name, independently of the draws, the draws allowed to differ from numpy.
"""

from __future__ import annotations

import math
from typing import ClassVar

from simcore.kernel.exact import EXACT_MATH, ExactGenerator, MathKit

_A = (
    8.333333333333333e-02,
    -2.777777777777778e-03,
    7.936507936507937e-04,
    -5.952380952380952e-04,
    8.417508417508418e-04,
    -1.917526917526918e-03,
    6.410256410256410e-03,
    -2.955065359477124e-02,
    1.796443723688307e-01,
    -1.39243221690590e00,
)


def numpy_loggam(x: float) -> float:
    """numpy's `random_loggam` (SPECFUN), line for line, on the C library's `log`."""
    if x in (1.0, 2.0):
        return 0.0
    n = int(7 - x) if x < 7.0 else 0
    x0 = x + n
    x2 = (1.0 / x0) * (1.0 / x0)
    lg2pi = 1.8378770664093453e00
    gl0 = _A[9]
    for k in range(8, -1, -1):
        gl0 *= x2
        gl0 += _A[k]
    gl = gl0 / x0 + 0.5 * lg2pi + (x0 - 0.5) * math.log(x0) - x0
    if x < 7.0:
        for _ in range(1, n + 1):
            gl -= math.log(x0 - 1.0)
            x0 -= 1.0
    return gl


LIBM_MATH = MathKit(
    log1p=math.log1p,
    exp=math.exp,
    log=math.log,
    log_const=math.log,
    exp_const=math.exp,
    lgamma=numpy_loggam,
)


class LibmGenerator(ExactGenerator):
    _kit: ClassVar[MathKit] = LIBM_MATH


class Spy:
    """Counts the calls where dmath and the C library give different doubles."""

    misses = 0

    @classmethod
    def wrap(cls, exact: object, libm: object) -> object:
        def f(x: float) -> float:
            e = exact(x)  # type: ignore[operator]
            if e != libm(x):  # type: ignore[operator]
                cls.misses += 1
            return e  # type: ignore[no-any-return]

        return f


SPY_MATH = MathKit(
    log1p=Spy.wrap(EXACT_MATH.log1p, math.log1p),  # type: ignore[arg-type]
    exp=Spy.wrap(EXACT_MATH.exp, math.exp),  # type: ignore[arg-type]
    log=Spy.wrap(EXACT_MATH.log, math.log),  # type: ignore[arg-type]
    log_const=Spy.wrap(EXACT_MATH.log_const, math.log),  # type: ignore[arg-type]
    exp_const=Spy.wrap(EXACT_MATH.exp_const, math.exp),  # type: ignore[arg-type]
    lgamma=Spy.wrap(EXACT_MATH.lgamma, numpy_loggam),  # type: ignore[arg-type]
)


class SpyGenerator(ExactGenerator):
    _kit: ClassVar[MathKit] = SPY_MATH
