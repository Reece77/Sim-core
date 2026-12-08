"""The draw guard (SC-0020 decision 6): what a game that opts in to platform-exact draws may call.

`RngFactory(..., exact=True)` makes `standard_normal`, `normal` and `poisson` platform-exact.
numpy's other distributions still call the platform's C maths library (`log`, `exp`, `pow`,
`log1p`, its own log-gamma, or linear algebra), so a game that opts in must not call them in its
sim package, and must not build a generator except through its `RngFactory`:

- a call of a method named in `LIBM_METHODS`, on any receiver (the scan is by name, as the money
  guard's is; a game passes `allowed` for a non-generator method that shares a name);
- a call that builds a generator or bit generator directly (`Generator(...)`, `default_rng(...)`,
  `RandomState(...)`, `PCG64(...)` and the rest of `BUILDERS`) outside a class that subclasses
  `RngFactory`. Inside one, a bit generator may be built (a game's own `stream` derives its
  `PCG64`), but a generator must be wrapped with `self.generator_type(...)`: a `Generator(...)`
  there would silently drop the exact draws, so it is still flagged.

`EXACT_METHODS` are the generator methods that are exact on every platform: integer
arithmetic, IEEE `+ - * /` and `sqrt`, or `ExactGenerator`'s overrides. Audited against TST,
Partner Track and Plaza (SC-0020): TST calls `normal`, `standard_normal`, `poisson`, `random`,
`uniform`, `integers`, `choice`, `permutation`; Partner Track also `beta` (banned until an exact
one is added, when PT opts in); Plaza `normal`, `random`, `integers`.

A game turns the guard on when it opts in: `check_draws(files, root)` returns one line per
problem, empty when clean.
"""

from __future__ import annotations

import ast
from collections.abc import Container, Iterable
from pathlib import Path
from typing import Final

# Generator methods whose numpy implementation calls the C maths library or BLAS/LAPACK.
LIBM_METHODS: Final = frozenset(
    {
        "beta",  # Johnk's (pow, log) or a gamma ratio
        "binomial",  # BTPE and inversion: log, exp
        "chisquare",  # gamma
        "dirichlet",  # gamma, beta
        "exponential",  # ziggurat tail and wedges: log1p, exp
        "f",  # chisquare
        "gamma",  # Marsaglia-Tsang: log, exp, pow
        "geometric",  # log1p, ceil(log)
        "gumbel",  # log
        "hypergeometric",  # log-gamma, log
        "laplace",  # log
        "logistic",  # log
        "lognormal",  # exp
        "logseries",  # log, exp
        "multinomial",  # binomial
        "multivariate_hypergeometric",  # hypergeometric (its "marginals" method)
        "multivariate_normal",  # svd, cholesky or eigh: BLAS/LAPACK
        "negative_binomial",  # gamma, then poisson on a gamma variate
        "noncentral_chisquare",  # chisquare, poisson, normal
        "noncentral_f",  # noncentral_chisquare
        "pareto",  # exp, log
        "power",  # pow, exp
        "rayleigh",  # log
        "standard_cauchy",  # numpy's C standard_normal, not ExactGenerator's
        "standard_exponential",  # ziggurat tail and wedges: log1p, exp
        "standard_gamma",  # log, exp, pow
        "standard_t",  # gamma, sqrt of a C normal
        "vonmises",  # exp, log, cos, acos
        "wald",  # numpy's C normal
        "weibull",  # pow, log
        "zipf",  # pow, log
    }
)
# Generator methods exact on every platform (integer arithmetic, IEEE + - * / sqrt, or
# ExactGenerator's own replay). Listed for the record; the guard flags only LIBM_METHODS.
EXACT_METHODS: Final = frozenset(
    {
        "bytes",
        "choice",
        "integers",
        "normal",
        "permutation",
        "permuted",
        "poisson",
        "random",
        "shuffle",
        "spawn",
        "standard_normal",
        "triangular",
        "uniform",
    }
)
# Calls that build a generator or bit generator outside RngFactory.
BUILDERS: Final = frozenset(
    {
        "Generator",
        "default_rng",
        "RandomState",
        "PCG64",
        "PCG64DXSM",
        "MT19937",
        "Philox",
        "SFC64",
        "Random",  # random.Random
        "SystemRandom",
    }
)


GENERATORS: Final = frozenset({"Generator", "default_rng", "RandomState", "Random"})


def _is_factory(node: ast.ClassDef) -> bool:
    for base in node.bases:
        name = base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", "")
        if name.endswith("RngFactory"):
            return True
    return False


def _called_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    if isinstance(node.func, ast.Name):
        return node.func.id
    return None


def draw_problems(path: Path, root: Path, *, allowed: Container[str] = ()) -> list[str]:
    """One line per libm-backed draw or directly built generator in `path`. `allowed` holds
    "file:line" entries (relative to `root`) a game has reviewed and accepts."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    rel = path.relative_to(root).as_posix()
    problems: list[str] = []

    def visit(node: ast.AST, in_factory: bool) -> None:
        if isinstance(node, ast.ClassDef):
            in_factory = in_factory or _is_factory(node)
        if isinstance(node, ast.Call):
            name = _called_name(node)
            where = f"{rel}:{node.lineno}"
            if name is not None and where not in allowed:
                if isinstance(node.func, ast.Attribute) and name in LIBM_METHODS:
                    problems.append(f"{where}: .{name}() calls the platform's maths library")
                elif name in BUILDERS and not in_factory:
                    problems.append(f"{where}: {name}() builds a generator outside RngFactory")
                elif name in GENERATORS and in_factory:
                    problems.append(f"{where}: {name}() in RngFactory: use self.generator_type()")
        for child in ast.iter_child_nodes(node):
            visit(child, in_factory)

    visit(tree, False)
    return sorted(problems, key=lambda p: int(p.split(":")[1]))


def check_draws(files: Iterable[Path], root: Path, *, allowed: Container[str] = ()) -> list[str]:
    """The draw guard over a game's sim package (sorted by file, then line)."""
    out: list[str] = []
    for path in sorted(files):
        out += draw_problems(path, root, allowed=allowed)
    return out
