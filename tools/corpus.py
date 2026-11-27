"""The determinism corpus (plan section 6, guard 3): fixed draws of the stream derivation,
`money` rounding and `dmath`, hashed. `tests/determinism/corpus.json` was recorded once with
`python tools/corpus.py --write` at 0.1.0 and is never re-recorded: a change here moves every
game's draws, so it can never ship as a patch (SC-0002, SC-0011).
"""

from __future__ import annotations

import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

from simcore.kernel import dmath, money
from simcore.kernel.rng import derive

SEEDS = (0, 1, 42, 2**63 + 12345, 2**64 - 1)
TURNS = (-24, -1, 0, 1, 12, 359, 719)
KEYS: tuple[tuple[int, ...], ...] = ((), (0,), (7,), (1, 2), (3, 0, 5), (-5,), (2, -12))
IDS = range(1, 300)
CORPUS = Path(__file__).resolve().parents[1] / "tests" / "determinism" / "corpus.json"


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


def build() -> dict[str, object]:
    return {"streams": stream_digests(), "money": money_digest(), "dmath": dmath_digest()}


if __name__ == "__main__":
    corpus = build()
    if "--write" in sys.argv:
        CORPUS.parent.mkdir(parents=True, exist_ok=True)
        CORPUS.write_text(json.dumps(corpus, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(corpus, indent=1, sort_keys=True))
