"""Platform-exact normal and Poisson draws (SC-0020, part A).

numpy's `Generator.standard_normal` is a ziggurat whose common path is exact everywhere, but
whose two rare paths call the platform's C library: the tail computes `log1p`, the wedges
compare against `exp`. Its Poisson calls `exp` below a mean of 10, and `log` and numpy's own
log-gamma from 10 (PTRS). MSVC and glibc round those functions differently on some inputs, so
the same seed gave Windows and Linux different draws (TST M67r-A, decision 19).

`ExactGenerator` is a `numpy.random.Generator` on the same `PCG64` and the same derivation
(SC-0002 never changes). It overrides `standard_normal`, `normal` and `poisson` only: each
replays numpy 2.x's algorithm (`random_standard_normal`, `random_poisson` in
`numpy/random/src/distributions/distributions.c`) on the same raw 64-bit words
(`bit_generator.random_raw()`; numpy's `next_double` is `(raw >> 11) * 2**-53`), consuming
exactly the words numpy would, with the C library replaced by `dmath`'s correctly rounded
`log1p`, `exp`, `log` and `lgamma`. Its result therefore equals numpy's to the bit wherever the
platform's functions are correctly rounded on that draw's inputs, and is the same on every
platform everywhere. Every other method (`random`, `integers`, `uniform`, `choice`, ...) is
numpy's, which is exact on every platform; the libm-backed ones are banned in an opted-in game
by `simcore_testing.draw_guard`.

A game opts in with `RngFactory(seed, table, exact=True)`; the default is numpy's own
`Generator`, so a game that does not opt in gets 0.5's draws to the bit.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, ClassVar, Final

import numpy as np
import numpy.typing as npt

from simcore.kernel import dmath
from simcore.kernel._ziggurat import FI, KI, WI, ZIGGURAT_NOR_INV_R, ZIGGURAT_NOR_R

_DOUBLE: Final = 1.0 / 9007199254740992.0  # numpy's next_double: (raw >> 11) * 2**-53
_MANTISSA: Final = 0x000FFFFFFFFFFFFF
_INT64_MAX: Final = float(np.iinfo(np.int64).max)
# numpy's POISSON_LAM_MAX: <double>int64 max - sqrt(int64 max) * 10, in doubles.
POISSON_LAM_MAX: Final = _INT64_MAX - math.sqrt(_INT64_MAX) * 10
_KI_ARR: Final = np.array(KI, dtype=np.uint64)
_WI_ARR: Final = np.array(WI, dtype=np.float64)
_SCALAR_UP_TO: Final = 32  # arrays this small are drawn one by one (the same draws, faster)
_CHUNK_SLACK: Final = 16  # spare words per array chunk, for the slow paths at its end


@dataclass(frozen=True, slots=True, eq=False)
class MathKit:
    """The four functions the replay takes from a maths library. `EXACT_MATH` is `dmath`'s;
    a test builds one on the platform's C library to prove the replay is numpy's."""

    log1p: Callable[[float], float]  # the normal's tail, on inputs that never repeat
    exp: Callable[[float], float]  # the normal's wedges, on inputs that never repeat
    log: Callable[[float], float]  # the Poisson's acceptance test, on inputs that never repeat
    log_const: Callable[[float], float]  # log of a Poisson mean (repeats: memoised)
    exp_const: Callable[[float], float]  # exp(-mean) below 10 (repeats: memoised)
    lgamma: Callable[[float], float]  # ln Gamma(k + 1) in the acceptance test (memoised)


EXACT_MATH: Final = MathKit(
    log1p=dmath.log1p_uncached,
    exp=dmath.exp_uncached,
    log=dmath.log_uncached,
    log_const=dmath.log,
    exp_const=dmath.exp,
    lgamma=dmath.lgamma,
)


@dataclass(frozen=True, slots=True)
class _Ptrs:
    """PTRS's constants for one mean (numpy's `random_poisson_ptrs` preamble)."""

    lam: float
    loglam: float
    a: float
    b: float
    vr: float
    log_invalpha: float


@lru_cache(maxsize=4096)
def _ptrs(kit: MathKit, lam: float) -> _Ptrs:
    slam = math.sqrt(lam)  # IEEE sqrt: correctly rounded on every platform
    loglam = kit.log_const(lam)
    b = 0.931 + 2.53 * slam
    a = -0.059 + 0.02483 * b
    invalpha = 1.1239 + 1.1328 / (b - 3.4)
    vr = 0.9277 - 3.6224 / (b - 2)
    return _Ptrs(lam, loglam, a, b, vr, kit.log_const(invalpha))


class _NeedWords(Exception):
    """A slow path ran past the end of an array chunk's words."""


class ExactGenerator(np.random.Generator):
    """numpy's `Generator` with `standard_normal`, `normal` and `poisson` made platform-exact.

    Draw-compatible with numpy 2.x: the same words, the same algorithms, the same results
    except where the platform's `log1p`, `exp`, `log` or numpy's log-gamma is not correctly
    rounded on a draw's inputs. float64 only (numpy's float32 ziggurat calls `logf`/`expf`).
    """

    _kit: ClassVar[MathKit] = EXACT_MATH

    def __init__(self, bit_generator: Any) -> None:
        # By name: only rng.py may name numpy.random's bit generators (the purity guard). Other
        # bit generators' raw words are not numpy's next_uint64 (MT19937's are 32-bit).
        if type(bit_generator).__name__ != "PCG64":
            raise TypeError("ExactGenerator replays numpy's draws on a PCG64 only")
        super().__init__(bit_generator)

    def __reduce__(self) -> tuple[Any, ...]:
        return (type(self), (self.bit_generator,))

    # --- the standard normal: numpy's random_standard_normal ----------------------------------

    def _z(self) -> float:
        """One standard normal, on the bit generator's next words."""
        raw = self.bit_generator.random_raw
        kit = self._kit
        while True:
            r = raw()
            idx = r & 0xFF
            r >>= 8
            rabs = (r >> 1) & _MANTISSA
            x = rabs * WI[idx]
            if r & 0x1:
                x = -x
            if rabs < KI[idx]:
                return x  # 99.3% of draws
            if idx == 0:
                while True:  # the tail, beyond r
                    xx = -ZIGGURAT_NOR_INV_R * kit.log1p(-((raw() >> 11) * _DOUBLE))
                    yy = -kit.log1p(-((raw() >> 11) * _DOUBLE))
                    if yy + yy > xx * xx:
                        return -(ZIGGURAT_NOR_R + xx) if (rabs >> 8) & 0x1 else ZIGGURAT_NOR_R + xx
            elif (FI[idx - 1] - FI[idx]) * ((raw() >> 11) * _DOUBLE) + FI[idx] < kit.exp(
                -0.5 * x * x
            ):
                return x

    def _slow(self, words: npt.NDArray[np.uint64], q: int) -> tuple[float | None, int]:
        """The slow path of the attempt whose first word is `words[q]`: (value, next word), or
        (None, next word) when a wedge rejects and a new attempt starts there."""
        kit = self._kit
        m = len(words)
        r = int(words[q])
        idx = r & 0xFF
        r >>= 8
        rabs = (r >> 1) & _MANTISSA
        x = rabs * WI[idx]
        if r & 0x1:
            x = -x
        p = q + 1
        if idx == 0:
            while True:
                if p + 2 > m:
                    raise _NeedWords
                xx = -ZIGGURAT_NOR_INV_R * kit.log1p(-((int(words[p]) >> 11) * _DOUBLE))
                yy = -kit.log1p(-((int(words[p + 1]) >> 11) * _DOUBLE))
                p += 2
                if yy + yy > xx * xx:
                    z = -(ZIGGURAT_NOR_R + xx) if (rabs >> 8) & 0x1 else ZIGGURAT_NOR_R + xx
                    return z, p
        if p + 1 > m:
            raise _NeedWords
        u = (int(words[p]) >> 11) * _DOUBLE
        if (FI[idx - 1] - FI[idx]) * u + FI[idx] < kit.exp(-0.5 * x * x):
            return x, p + 1
        return None, p + 1

    def _fill(self, n: int) -> npt.NDArray[np.float64]:
        """n standard normals in order: the fast path vectorised, the slow paths replayed in
        order on the same words, and exactly the consumed words taken from the bit generator."""
        if n <= _SCALAR_UP_TO:  # below this the vectorised path costs more than it saves
            return np.array([self._z() for _ in range(n)], dtype=np.float64)
        out = np.empty(n, dtype=np.float64)
        bg = self.bit_generator
        filled = 0
        while filled < n:
            need = n - filled
            m = need + (need >> 6) + _CHUNK_SLACK
            saved = bg.state
            words = bg.random_raw(m)
            idx = (words & np.uint64(0xFF)).astype(np.intp)
            r = words >> np.uint64(8)
            rabs = (r >> np.uint64(1)) & np.uint64(_MANTISSA)
            x = rabs.astype(np.float64) * _WI_ARR[idx]
            neg = (r & np.uint64(1)).astype(bool)
            x[neg] = -x[neg]
            slow = np.flatnonzero(rabs >= _KI_ARR[idx])
            j = 0
            p = 0
            stalled = False
            while filled < n:
                while j < len(slow) and slow[j] < p:
                    j += 1
                q = int(slow[j]) if j < len(slow) else m
                take = min(q - p, n - filled)
                out[filled : filled + take] = x[p : p + take]
                filled += take
                p += take
                if filled == n or p == m:
                    break
                try:
                    z, nxt = self._slow(words, p)
                except _NeedWords:
                    stalled = True
                    break
                if z is not None:
                    out[filled] = z
                    filled += 1
                p = nxt
            if p < m:  # give back the words not consumed: the state numpy would leave
                bg.state = saved
                bg.random_raw(p)
            if stalled and p == 0:  # a tail longer than a whole chunk: draw it word by word
                out[filled] = self._z()
                filled += 1
        return out

    def standard_normal(  # type: ignore[override]
        self,
        size: int | tuple[int, ...] | None = None,
        dtype: npt.DTypeLike = np.float64,
        out: npt.NDArray[np.float64] | None = None,
    ) -> float | npt.NDArray[np.float64]:
        """numpy's `standard_normal`, float64 only, platform-exact."""
        if np.dtype(dtype) != np.float64:
            raise TypeError(f"Unsupported dtype {np.dtype(dtype)!r} for an exact standard_normal")
        if size is None and out is None:
            return self._z()
        if out is not None:
            if not isinstance(out, np.ndarray) or out.dtype != np.float64:
                raise TypeError("Supplied output array has the wrong type. Expected float64")
            if not out.flags.c_contiguous:
                raise ValueError("Supplied output array must be contiguous")
            if size is not None and out.shape != np.empty(size, dtype=bool).shape:
                raise ValueError("size must match out.shape when used together")
            out.reshape(-1)[:] = self._fill(out.size)
            return out
        assert size is not None  # the scalar case returned above
        target = np.empty(size, dtype=np.float64)
        target.reshape(-1)[:] = self._fill(target.size)
        return target

    def normal(  # type: ignore[override]
        self,
        loc: npt.ArrayLike = 0.0,
        scale: npt.ArrayLike = 1.0,
        size: int | tuple[int, ...] | None = None,
    ) -> float | npt.NDArray[np.float64]:
        """numpy's `normal`: `loc + scale * z` on each draw, as `random_normal` computes it."""
        loc_a = np.asarray(loc, dtype=np.float64)
        scale_a = np.asarray(scale, dtype=np.float64)
        if loc_a.ndim == 0 and scale_a.ndim == 0:
            lo, sc = float(loc_a), float(scale_a)
            if not math.isnan(sc) and math.copysign(1.0, sc) < 0:
                raise ValueError("scale < 0")
            if size is None:
                return lo + sc * self._z()
            target = np.empty(size, dtype=np.float64)
            target.reshape(-1)[:] = lo + sc * self._fill(target.size)
            return target
        if np.any(np.logical_and(np.logical_not(np.isnan(scale_a)), np.signbit(scale_a))):
            raise ValueError("scale < 0")
        shape = _broadcast_shape(size, loc_a, scale_a)
        n = math.prod(shape)
        z = self._fill(n).reshape(shape)
        return np.asarray(loc_a + scale_a * z, dtype=np.float64)

    # --- Poisson: numpy's random_poisson ------------------------------------------------------

    def _poisson_one(self, lam: float) -> int:
        if lam >= 10:
            return self._ptrs(lam)
        if lam == 0:
            return 0
        raw = self.bit_generator.random_raw
        enlam = self._kit.exp_const(-lam)
        x = 0
        prod = 1.0
        while True:
            prod *= (raw() >> 11) * _DOUBLE
            if prod > enlam:
                x += 1
            else:
                return x

    def _ptrs(self, lam: float) -> int:
        """W. Hoermann's transformed rejection (numpy's `random_poisson_ptrs`)."""
        raw = self.bit_generator.random_raw
        kit = self._kit
        c = _ptrs(kit, lam)
        a, b, vr = c.a, c.b, c.vr
        while True:
            u = (raw() >> 11) * _DOUBLE - 0.5
            v = (raw() >> 11) * _DOUBLE
            us = 0.5 - abs(u)
            if us == 0.0:
                continue  # C: 2a/0 is inf, k is out of range and negative; numpy rejects
            k = math.floor((2 * a / us + b) * u + lam + 0.43)
            if us >= 0.07 and v <= vr:
                return k
            if k < 0 or (us < 0.013 and v > us):
                continue
            lhs = -math.inf if v == 0.0 else kit.log(v) + c.log_invalpha
            lhs -= kit.log(a / (us * us) + b)
            if lhs <= -lam + float(k) * c.loglam - kit.lgamma(float(k) + 1):
                return k

    def poisson(  # type: ignore[override]
        self,
        lam: npt.ArrayLike = 1.0,
        size: int | tuple[int, ...] | None = None,
    ) -> int | npt.NDArray[np.int64]:
        """numpy's `poisson`, platform-exact."""
        lam_a = np.asarray(lam, dtype=np.float64)
        if lam_a.ndim == 0:
            mean = float(lam_a)
            if not mean >= 0:
                raise ValueError("lam < 0 or lam is NaN")
            if not mean <= POISSON_LAM_MAX:
                raise ValueError("lam value too large")
            if size is None:
                return self._poisson_one(mean)
            target = np.empty(size, dtype=np.int64)
            flat = target.reshape(-1)
            for i in range(flat.size):
                flat[i] = self._poisson_one(mean)
            return target
        if not np.all(np.less_equal(lam_a, POISSON_LAM_MAX)):
            raise ValueError("lam value too large")
        if not np.all(np.greater_equal(lam_a, 0.0)):
            raise ValueError("lam < 0 or lam contains NaNs")
        shape = _broadcast_shape(size, lam_a)
        means = np.broadcast_to(lam_a, shape).reshape(-1)
        result = np.empty(shape, dtype=np.int64)
        flat = result.reshape(-1)
        for i in range(flat.size):
            flat[i] = self._poisson_one(float(means[i]))
        return result


def _broadcast_shape(
    size: int | tuple[int, ...] | None, *params: npt.NDArray[np.float64]
) -> tuple[int, ...]:
    """The output shape numpy's broadcast paths give: the parameters' broadcast shape, or
    `size`, which the parameters must broadcast to."""
    shapes = [p.shape for p in params]
    if size is None:
        return tuple(np.broadcast_shapes(*shapes))
    shape = np.empty(size, dtype=bool).shape
    if np.broadcast_shapes(shape, *shapes) != shape:
        raise ValueError(
            f"Output size {shape} is not compatible with broadcast dimensions of inputs"
        )
    return tuple(shape)
