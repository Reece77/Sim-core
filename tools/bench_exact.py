"""Timings of `ExactGenerator` against numpy's `Generator` (SC-0020 decision 5), for the CHANGELOG.

    uv run python tools/bench_exact.py

Each line is the best of five repeats, per draw for scalar calls and per call for arrays.
"""

from __future__ import annotations

import timeit
from collections.abc import Callable

import numpy as np

from simcore.kernel.exact import ExactGenerator


def best(fn: Callable[[], object], number: int) -> float:
    return min(timeit.repeat(fn, number=number, repeat=5)) / number


def main() -> None:
    gens = {
        "numpy": np.random.Generator(np.random.PCG64(1)),
        "exact": ExactGenerator(np.random.PCG64(1)),
    }
    cases: list[tuple[str, Callable[[np.random.Generator], object], int, str]] = [
        ("standard_normal()", lambda g: g.standard_normal(), 200_000, "us"),
        ("normal(10, 2.5)", lambda g: g.normal(10.0, 2.5), 200_000, "us"),
        ("standard_normal(size=10)", lambda g: g.standard_normal(10), 50_000, "us"),
        ("standard_normal(size=1_000)", lambda g: g.standard_normal(1000), 2_000, "us"),
        ("standard_normal(size=1_000_000)", lambda g: g.standard_normal(1_000_000), 5, "ms"),
        ("poisson(3)", lambda g: g.poisson(3.0), 100_000, "us"),
        ("poisson(25)", lambda g: g.poisson(25.0), 100_000, "us"),
        ("poisson(1e4)", lambda g: g.poisson(1e4), 100_000, "us"),
        ("poisson(25, size=1_000)", lambda g: g.poisson(25.0, 1000), 200, "us"),
    ]
    print("| Call | numpy | ExactGenerator | ratio |")
    print("| --- | ---: | ---: | ---: |")
    for label, fn, number, unit in cases:
        scale = 1e6 if unit == "us" else 1e3
        t = {k: best(lambda g=g, fn=fn: fn(g), number) * scale for k, g in gens.items()}
        print(
            f"| `{label}` | {t['numpy']:.2f} {unit} | {t['exact']:.2f} {unit} | "
            f"{t['exact'] / t['numpy']:.1f}x |"
        )


if __name__ == "__main__":
    main()
