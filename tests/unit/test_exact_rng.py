"""SC-0020 part A: `ExactGenerator`, `RngFactory(..., exact=...)`, `dmath.log1p`/`lgamma` and the
draw guard."""

from __future__ import annotations

import math
import pickle
import sys
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from simcore.kernel import _ziggurat, dmath
from simcore.kernel.exact import POISSON_LAM_MAX, ExactGenerator
from simcore.kernel.rng import RngFactory, derive, derive_bits
from simcore_testing.draw_guard import (
    BUILDERS,
    EXACT_METHODS,
    LIBM_METHODS,
    check_draws,
)

ROOT = Path(__file__).resolve().parents[2]

# --- the factory: opt-in, never a default -------------------------------------------------------


def test_the_default_factory_is_numpys_generator_with_0_5s_draws() -> None:
    rng = RngFactory(42)
    g = rng.stream(3, "people_gen", 1, 2)
    assert type(g) is np.random.Generator and not rng.exact
    assert rng.generator_type is np.random.Generator
    ref = np.random.Generator(np.random.PCG64(np.random.SeedSequence(42, spawn_key=(3, 1, 1, 2))))
    assert g.standard_normal(1000).tolist() == ref.standard_normal(1000).tolist()


def test_the_exact_factory_wraps_the_same_bit_generator() -> None:
    rng = RngFactory(42, exact=True)
    g = rng.stream(-5, "growth", 9)
    assert derive_bits(42, -5, 8, 9).state == g.bit_generator.state
    assert type(g) is ExactGenerator and rng.exact and rng.generator_type is ExactGenerator
    plain = derive(42, -5, 8, 9)
    assert g.bit_generator.state == plain.bit_generator.state  # SC-0002: same derivation
    assert g.integers(0, 2**63, size=8).tolist() == plain.integers(0, 2**63, size=8).tolist()
    assert g.random() == plain.random() and g.uniform(-3, 3) == plain.uniform(-3, 3)
    assert type(derive(42, -5, 8, 9, exact=True)) is ExactGenerator


def test_only_a_pcg64_is_replayed() -> None:
    with pytest.raises(TypeError):
        ExactGenerator(np.random.MT19937(1))  # type: ignore[arg-type]


def test_spawn_and_pickle_keep_the_exact_type() -> None:
    g = ExactGenerator(np.random.PCG64(7))
    assert all(type(c) is ExactGenerator for c in g.spawn(2))
    h = pickle.loads(pickle.dumps(g))
    assert type(h) is ExactGenerator and h.bit_generator.state == g.bit_generator.state


# --- numpy's interface ------------------------------------------------------------------------


def _pair(seed: int = 3) -> tuple[np.random.Generator, ExactGenerator]:
    return np.random.Generator(np.random.PCG64(seed)), ExactGenerator(np.random.PCG64(seed))


def test_shapes_types_and_out_match_numpy() -> None:
    a, b = _pair()
    assert type(b.standard_normal()) is float and type(b.normal(1.0, 2.0)) is float
    assert type(b.poisson(4.0)) is int and type(b.poisson(40.0)) is int
    for size in (0, 5, (2, 3), (0,), ()):
        x, y = a.standard_normal(size), b.standard_normal(size)
        assert isinstance(y, np.ndarray) and x.shape == y.shape and y.dtype == np.float64
        p, q = a.poisson(3.0, size), b.poisson(3.0, size)
        assert isinstance(q, np.ndarray) and p.shape == q.shape and q.dtype == np.int64
    out = np.empty((4, 2))
    assert b.standard_normal(out=out) is out and b.standard_normal(size=(4, 2), out=out) is out
    with pytest.raises(ValueError):
        b.standard_normal(size=3, out=out)
    with pytest.raises(TypeError):
        b.standard_normal(out=np.empty(3, dtype=np.float32))
    with pytest.raises(TypeError):
        b.standard_normal(3, dtype=np.float32)  # numpy's float32 ziggurat calls logf and expf
    assert b.normal([0.0, 10.0], 1.0).shape == (2,)
    assert b.normal(0.0, [[1.0], [2.0]], size=(2, 3)).shape == (2, 3)
    with pytest.raises(ValueError):
        b.normal([0.0, 1.0], 1.0, size=3)
    assert b.poisson([1.0, 20.0], size=(3, 2)).shape == (3, 2)


@pytest.mark.parametrize(
    ("call", "args"),
    [
        ("normal", (0.0, -1.0)),
        ("normal", (0.0, -0.0)),
        ("normal", (0.0, [1.0, -2.0])),
        ("poisson", (-1.0,)),
        ("poisson", (math.nan,)),
        ("poisson", (POISSON_LAM_MAX * 2,)),
        ("poisson", ([1.0, -1.0],)),
        ("poisson", ([1.0, math.nan],)),
        ("poisson", ([1.0, 1e30],)),
    ],
)
def test_invalid_parameters_raise_as_numpy_does(call: str, args: tuple[object, ...]) -> None:
    a, b = _pair()
    with pytest.raises(ValueError) as numpy_error:
        getattr(a, call)(*args)
    with pytest.raises(ValueError) as exact_error:
        getattr(b, call)(*args)
    assert str(exact_error.value) == str(numpy_error.value)
    assert a.bit_generator.state == b.bit_generator.state  # nothing drawn


def test_nan_scale_and_zero_mean_follow_numpy() -> None:
    a, b = _pair()
    assert math.isnan(b.normal(0.0, math.nan)) and math.isnan(a.normal(0.0, math.nan))
    assert a.poisson(0.0) == b.poisson(0.0) == 0
    assert a.bit_generator.state == b.bit_generator.state


def test_the_tables_are_numpys() -> None:
    assert len(_ziggurat.KI) == len(_ziggurat.WI) == len(_ziggurat.FI) == 256
    assert _ziggurat.ZIGGURAT_NOR_R == 3.6541528853610088
    assert _ziggurat.ZIGGURAT_NOR_INV_R == 0.27366123732975828
    assert _ziggurat.FI[0] == 1.0 and _ziggurat.KI[1] == 0


@pytest.mark.skipif(sys.platform != "linux", reason="glibc's misrounded log1p inputs")
def test_a_tail_draw_on_a_misrounded_input_is_dmaths() -> None:
    """TST's case: a tail draw whose log1p input glibc misrounds. The exact draw is computed
    from dmath; numpy's from the C library; they differ in the last bit only."""
    for seed in range(200):
        a, b = _pair(seed)
        x, y = a.standard_normal(20_000), b.standard_normal(20_000)
        if not np.array_equal(x, y):
            i = int(np.flatnonzero(x != y)[0])
            assert abs(y[i]) > _ziggurat.ZIGGURAT_NOR_R
            assert abs(x[i] - y[i]) <= 2 * math.ulp(y[i])
            return
    pytest.fail("no misrounded tail draw in 4,000,000 normals")


def test_the_array_path_survives_a_tail_at_the_end_of_a_chunk() -> None:
    """Every size from 1 to 300 on a seed rich in slow paths equals the scalar draws."""
    for n in range(1, 300):
        a = ExactGenerator(np.random.PCG64(11))
        b = ExactGenerator(np.random.PCG64(11))
        assert a.standard_normal(n).tolist() == [b.standard_normal() for _ in range(n)]
        assert a.bit_generator.state == b.bit_generator.state


# --- dmath.log1p and dmath.lgamma -------------------------------------------------------------


def _ref_log1p(x: float) -> float:
    with localcontext() as ctx:
        ctx.prec = 1200
        s = Decimal(1) + Decimal(x)
        ctx.prec = 80
        return float(s.ln())


@pytest.mark.parametrize(
    "x", [1e-300, -1e-300, 2**-60, -(2**-53), 1e-9, 0.5, -0.5, -0.999999, 3.0, 1e10, 1e300]
)
def test_log1p_is_correctly_rounded(x: float) -> None:
    assert dmath.log1p(x) == dmath.log1p_uncached(x) == _ref_log1p(x)


def test_log1p_on_tail_inputs_and_edges() -> None:
    gen = np.random.Generator(np.random.PCG64(5))
    for raw in gen.integers(0, 2**63, size=2000).tolist():
        u = (raw >> 10) * 2**-53
        got = dmath.log1p_uncached(-u)
        assert got == _ref_log1p(-u) and abs(got - math.log1p(-u)) <= math.ulp(got)
    assert math.copysign(1.0, dmath.log1p(-0.0)) < 0 and dmath.log1p(0.0) == 0.0
    assert dmath.log1p(math.inf) == math.inf and math.isnan(dmath.log1p(math.nan))
    for bad in (-1.0, -2.0):
        with pytest.raises(ValueError):
            dmath.log1p(bad)


def test_lgamma_of_integers_is_the_log_factorial() -> None:
    for k in [*range(0, 200), 1000, 12_345, 99_999]:
        with localcontext() as ctx:
            ctx.prec = 80
            want = float(Decimal(math.factorial(k)).ln())
        assert dmath.lgamma(float(k + 1)) == want, k


def test_lgamma_on_reals_against_a_wider_reference() -> None:
    """At 1.5, 0.5, 2.5 and 3.5 Gamma is a known multiple of sqrt(pi)."""
    sqrt_pi = Fraction(1)  # Gamma(1/2) = sqrt(pi): compare logs through dmath at 80 digits
    with localcontext() as ctx:
        ctx.prec = 80
        half_ln_pi = (
            Decimal("3.14159265358979323846264338327950288419716939937510582097494").ln() / 2
        )
        for x, factor in (
            (0.5, Fraction(1)),
            (1.5, Fraction(1, 2)),
            (2.5, Fraction(3, 4)),
            (3.5, Fraction(15, 8)),
        ):
            f = sqrt_pi * factor
            want = float(half_ln_pi + (Decimal(f.numerator) / Decimal(f.denominator)).ln())
            assert dmath.lgamma(x) == want, x
    assert dmath.lgamma(1.0) == dmath.lgamma(2.0) == 0.0
    assert dmath.lgamma(1.0 + 2**-52) < 0 and dmath.lgamma(math.inf) == math.inf
    for bad in (0.0, -1.5):
        with pytest.raises(ValueError):
            dmath.lgamma(bad)


# --- the draw guard ---------------------------------------------------------------------------


def test_the_guard_flags_libm_draws_and_raw_generators(tmp_path: Path) -> None:
    pkg = tmp_path / "game" / "sim"
    pkg.mkdir(parents=True)
    (pkg / "ok.py").write_text(
        "def f(rng, gen):\n"
        "    g = rng.stream(0, 'x')\n"
        "    return g.normal(0, 1) + g.poisson(3) + g.random() + g.integers(5)\n"
        "class F(core.RngFactory):\n"
        "    def stream(self, t, n):\n"
        "        return self.generator_type(np.random.PCG64(seq))\n",
        encoding="utf-8",
    )
    (pkg / "bad.py").write_text(
        "import numpy as np\n"
        "def f(gen):\n"
        "    a = gen.beta(2, 3)\n"
        "    b = gen.exponential()\n"
        "    c = np.random.default_rng(1)\n"
        "    d = np.random.Generator(np.random.PCG64(1))\n"
        "    return a + b\n"
        "class F(RngFactory):\n"
        "    def stream(self, t, n):\n"
        "        return np.random.Generator(np.random.PCG64(seq))\n",
        encoding="utf-8",
    )
    problems = check_draws(pkg.rglob("*.py"), tmp_path)
    assert [p.split(": ")[0] for p in problems] == [
        "game/sim/bad.py:3",
        "game/sim/bad.py:4",
        "game/sim/bad.py:5",
        "game/sim/bad.py:6",
        "game/sim/bad.py:6",
        "game/sim/bad.py:10",
    ]
    assert check_draws(pkg.rglob("*.py"), tmp_path, allowed={"game/sim/bad.py:3"})[0].startswith(
        "game/sim/bad.py:4"
    )


def test_the_guard_lists_are_disjoint_and_cover_numpys_generator() -> None:
    assert not LIBM_METHODS & EXACT_METHODS
    public = {m for m in dir(np.random.Generator) if not m.startswith("_")}
    distributions = public - {"bit_generator"}
    assert distributions <= LIBM_METHODS | EXACT_METHODS, (
        distributions - LIBM_METHODS - EXACT_METHODS
    )
    assert "Generator" in BUILDERS and "default_rng" in BUILDERS


def test_core_machinery_draws_only_exact_methods() -> None:
    """Decision 7: sim-core's own call sites draw normal, random, uniform, integers, choice on
    the generator the caller's factory made, so they are exact exactly when the game opted in.
    Only the factory builds generators, with one reviewed exception: familiarity's extra areas
    draw `uniform` (exact everywhere) on a plain generator over the jumped bit generator."""
    files = [p for p in (ROOT / "simcore").rglob("*.py") if p.name not in {"rng.py", "exact.py"}]
    reviewed = {
        "simcore/people/generator.py:169",  # np.random.Generator(jumped): uniform draws only
        "simcore/kernel/dmath.py:113",  # Decimal Context.power, not a generator
    }
    assert check_draws(files, ROOT, allowed=reviewed) == []
    assert "uniform(lo, hi)" in (ROOT / "simcore/people/generator.py").read_text().splitlines()[169]
