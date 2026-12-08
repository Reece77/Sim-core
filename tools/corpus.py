"""The determinism corpus (plan section 6, guard 3): fixed draws of the stream derivation,
`money` rounding and `dmath`, hashed. `tests/determinism/corpus.json` was recorded once with
`python tools/corpus.py --write` at 0.1.0 and is never re-recorded: a change here moves every
game's draws, so it can never ship as a patch (SC-0002, SC-0011).

0.6.0 (SC-0020) adds two records, each written once and never re-recorded: the `dmath_exact`
key of `corpus.json` (`dmath.log1p` and `dmath.lgamma`), written with `--write-dmath-exact`,
which adds that key and changes no other; and `exact_corpus.json`, `ExactGenerator`'s draws on
tail-heavy streams, written with `--write-exact`.
"""

from __future__ import annotations

import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

from simcore.kernel import _ziggurat, dmath, money
from simcore.kernel.rng import derive, derive_bits

SEEDS = (0, 1, 42, 2**63 + 12345, 2**64 - 1)
TURNS = (-24, -1, 0, 1, 12, 359, 719)
KEYS: tuple[tuple[int, ...], ...] = ((), (0,), (7,), (1, 2), (3, 0, 5), (-5,), (2, -12))
IDS = range(1, 300)
CORPUS = Path(__file__).resolve().parents[1] / "tests" / "determinism" / "corpus.json"
EXACT_CORPUS = CORPUS.with_name("exact_corpus.json")


def draws(seed: int, turn: int, sid: int, key: tuple[int, ...]) -> bytes:
    gen = derive(seed, turn, sid, *key)
    ints = gen.integers(0, 2**63, size=4, dtype="int64")
    floats = (gen.random(), gen.normal(0.0, 1.0), gen.uniform(-3.0, 3.0))
    return ints.tobytes() + b"".join(float.hex(float(f)).encode() for f in floats)


def stream_digests() -> dict[str, str]:
    out: dict[str, str] = {}
    for seed in SEEDS:
        for turn in TURNS:
            h = hashlib.sha256()
            for sid in IDS:
                for key in KEYS:
                    h.update(draws(seed, turn, sid, key))
            out[f"{seed}:{turn}"] = h.hexdigest()
    return out


def money_digest() -> str:
    rows: list[str] = []
    for amount in (-1_000_001, -999, -1, 0, 1, 5, 50, 999, 12_345, 10**12 + 7):
        for bp in (-10_000, -1, 0, 1, 5, 2_500, 5_000, 9_999, 10_000, 33_333):
            rows.append(str(money.pct_of(amount, bp)))
        for rate in (0.1, 0.15, 0.5, 1.07, 2.5, 1e-7, 123.456):
            rows.append(str(money.times(amount, rate)))
            rows.append(str(money.times(amount, rate, 0.3)))
        rows.append(str(money.sum_times([(amount, 0.1), (amount, 0.2), (3, 0.5)])))
        rows.append(str(money.to_millicents(Fraction(amount, 7))))
    for text in ("1,234.56", "-$50", "0.5", "12"):
        rows.append(str(money.cents(text)))
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


def dmath_digest() -> str:
    xs = (1e-9, 1e-5, 0.001, 0.1, 0.5, 1.0, 1.5, 2.0, 3.14159, 10.0, 100.0, 700.0)
    rows: list[str] = []
    for x in xs:
        rows += [float.hex(dmath.exp(x)), float.hex(dmath.exp(-x)), float.hex(dmath.log(x))]
        rows += [float.hex(dmath.log10(x)), float.hex(dmath.log2(x)), float.hex(dmath.asinh(x))]
        rows += [float.hex(dmath.sin(x)), float.hex(dmath.pow(x, 0.37)), float.hex(dmath.pow(x, 3))]
    for p in (1e-10, 0.001, 0.025, 0.3, 0.5, 0.7, 0.975, 0.999):
        rows.append(float.hex(dmath.normal_inv_cdf(p)))
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


def dmath_exact_digest() -> str:
    """0.6.0's dmath functions (SC-0020): log1p on dyadic uniforms as the normal's tail asks for
    them and on wider inputs; lgamma on the integers PTRS asks for and on reals."""
    rows: list[str] = []
    for i in range(1, 2001):
        u = ((i * 0x9E3779B97F4A7C15) % 2**64 >> 11) * 2.0**-53  # spread over [0, 1)
        rows.append(float.hex(dmath.log1p(-u)))
    for x in (1e-300, 2.0**-60, 1e-9, 1e-5, 0.001, 0.1, 0.5, 1.0, 3.0, 1e10, 1e300, -0.5):
        rows.append(float.hex(dmath.log1p(x)))
    for k in (*range(1, 401), 1000, 12_345, 10**6, 10**7 + 3, 2**53):
        rows.append(float.hex(dmath.lgamma(float(k))))
    for x in (1e-300, 1e-5, 0.25, 0.5, 1.0 + 2.0**-52, 1.5, 2.0 - 2.0**-52, 2.5, 7.25, 59.5, 1e15):
        rows.append(float.hex(dmath.lgamma(x)))
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


def build() -> dict[str, object]:
    return {
        "streams": stream_digests(),
        "money": money_digest(),
        "dmath": dmath_digest(),
        "dmath_exact": dmath_exact_digest(),
    }


# --- the exact corpus (SC-0020) -------------------------------------------------------------------
# Tail-heavy: each stream draws an array of EXACT_ARRAY normals besides its scalar draws, so the
# corpus holds over 1,000 tail draws and over 1,000 wedge rejections (counted at recording by an
# independent replay, `count_slow_paths`, and stored beside the digests).
EXACT_SEEDS = SEEDS
EXACT_TURNS = (-24, 0, 12)
EXACT_IDS = (1, 2, 3, 8, 17, 99, 250)
EXACT_KEYS: tuple[tuple[int, ...], ...] = ((), (7,), (1, 2))
EXACT_ARRAY = 15_000
POISSON_MEANS = (0.5, 3.0, 9.99, 10.0, 12.5, 100.0, 1e4, 1e7)


def exact_draws(seed: int, turn: int, sid: int, key: tuple[int, ...]) -> bytes:
    gen = derive(seed, turn, sid, *key, exact=True)
    floats = [gen.standard_normal() for _ in range(8)]
    floats += [gen.normal(10.0, 2.5), gen.normal(-3.0, 0.1), gen.normal(0.0, 1e6)]
    head = b"".join(float.hex(float(f)).encode() for f in floats)
    body = gen.standard_normal(EXACT_ARRAY).tobytes()
    body += gen.normal([1.0, -1.0], [[0.5], [2.0]], size=(2, 2)).tobytes()
    ints = [gen.poisson(lam) for lam in POISSON_MEANS]
    tail = ",".join(str(k) for k in ints).encode()
    tail += gen.poisson(25.0, size=20).tobytes() + gen.poisson([2.0, 40.0], size=(3, 2)).tobytes()
    tail += gen.integers(0, 2**63, size=2, dtype="int64").tobytes()  # the words consumed
    return head + body + tail


def exact_digests() -> dict[str, str]:
    out: dict[str, str] = {}
    for seed in EXACT_SEEDS:
        for turn in EXACT_TURNS:
            h = hashlib.sha256()
            for sid in EXACT_IDS:
                for key in EXACT_KEYS:
                    h.update(exact_draws(seed, turn, sid, key))
            out[f"{seed}:{turn}"] = h.hexdigest()
    return out


def count_slow_paths(seed: int, turn: int, sid: int, key: tuple[int, ...]) -> tuple[int, int]:
    """(tail draws, wedge rejections) among a stream's EXACT_ARRAY array normals, by a plain
    replay of numpy's ziggurat written apart from ExactGenerator (dmath for the C library)."""
    bits = derive_bits(seed, turn, sid, *key)
    raw = bits.random_raw
    gen = derive(seed, turn, sid, *key, exact=True)
    gen.standard_normal(8)  # the scalar draws before the array, so the words line up
    for loc, scale in ((10.0, 2.5), (-3.0, 0.1), (0.0, 1e6)):
        gen.normal(loc, scale)
    bits.state = gen.bit_generator.state
    tails = rejections = 0
    produced = 0
    while produced < EXACT_ARRAY:
        r = raw()
        idx, sign, rabs = r & 0xFF, (r >> 8) & 1, (r >> 9) & 0x000FFFFFFFFFFFFF
        x = rabs * _ziggurat.WI[idx] * (-1.0 if sign else 1.0)
        if rabs < _ziggurat.KI[idx]:
            produced += 1
        elif idx == 0:
            tails += 1
            produced += 1
            while True:
                xx = -_ziggurat.ZIGGURAT_NOR_INV_R * dmath.log1p_uncached(-(raw() >> 11) / 2.0**53)
                yy = -dmath.log1p_uncached(-(raw() >> 11) / 2.0**53)
                if yy + yy > xx * xx:
                    break
        else:
            u = (raw() >> 11) / 2.0**53
            lo, hi = _ziggurat.FI[idx], _ziggurat.FI[idx - 1]
            if (hi - lo) * u + lo < dmath.exp_uncached(-0.5 * x * x):
                produced += 1
            else:
                rejections += 1
    return tails, rejections


def exact_counts() -> dict[str, int]:
    tails = rejections = 0
    for seed in EXACT_SEEDS:
        for turn in EXACT_TURNS:
            for sid in EXACT_IDS:
                for key in EXACT_KEYS:
                    t, r = count_slow_paths(seed, turn, sid, key)
                    tails, rejections = tails + t, rejections + r
    streams = len(EXACT_SEEDS) * len(EXACT_TURNS) * len(EXACT_IDS) * len(EXACT_KEYS)
    return {
        "streams": streams,
        "array_normals": streams * EXACT_ARRAY,
        "tail_draws": tails,
        "wedge_rejections": rejections,
    }


def build_exact() -> dict[str, object]:
    return {"draws": exact_digests(), "counts": exact_counts()}


def _dump(data: dict[str, object]) -> str:
    return json.dumps(data, indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    if "--write-dmath-exact" in sys.argv:  # adds one key; every other key is left as recorded
        recorded = json.loads(CORPUS.read_text(encoding="utf-8"))
        if "dmath_exact" in recorded:
            sys.exit("dmath_exact is recorded already; it is never re-recorded")
        recorded["dmath_exact"] = dmath_exact_digest()
        CORPUS.write_text(_dump(recorded), encoding="utf-8")
    elif "--write-exact" in sys.argv:
        if EXACT_CORPUS.exists():
            sys.exit("exact_corpus.json is recorded already; it is never re-recorded")
        EXACT_CORPUS.write_text(_dump(build_exact()), encoding="utf-8")
    elif "--write" in sys.argv:
        corpus = build()
        CORPUS.parent.mkdir(parents=True, exist_ok=True)
        CORPUS.write_text(_dump(corpus), encoding="utf-8")
    else:
        print(_dump(build()))
