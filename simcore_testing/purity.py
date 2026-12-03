"""The purity scanner (TST ADR-0002; both games' `tests/unit/test_sim_purity.py`), generic.

From TST `tests/unit/test_sim_purity.py` at `3da2f5b` (PT's is the same with `ptk`); changed:
the banned packages are a parameter, so a game scans its sim package with its own db, api and
llm packages banned, and sim-core scans `simcore/` with `simcore_db`, `simcore_llm`,
`simcore_testing` and every known game banned.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable
from pathlib import Path

BANNED_STDLIB = (
    "random",
    "time",
    "os",
    "io",
    "pathlib",
    "yaml",
    "socket",
    "subprocess",
    "shutil",
    "urllib",
    "http",
    "importlib",
    "sqlite3",
    "threading",
    "tempfile",
    "sqlalchemy",
    "alembic",
    "fastapi",
    "anthropic",
)
BANNED_BUILTIN_CALLS = ("open", "__import__", "eval", "exec")
CLOCK_ATTRS = ("now", "utcnow", "today")
CLOCK_RECEIVERS = ("datetime", "date")
RNG_MODULE = "rng.py"  # only the RNG module constructs generators
NP_RANDOM_ALLOWED = ("Generator",)


def _is_banned(module: str, banned: Iterable[str]) -> bool:
    return any(module == b or module.startswith(b + ".") for b in banned)


def _module_parts(path: Path, root: Path) -> list[str]:
    rel = path.relative_to(root.parent).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return parts


def _resolve_from(node: ast.ImportFrom, package: list[str]) -> str:
    if node.level == 0:
        return node.module or ""
    base = package[: len(package) - node.level + 1]
    return ".".join([*base, *([node.module] if node.module else [])])


def _dotted(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner else None
    return None


def find_violations(
    path: Path,
    root: Path,
    banned_packages: Iterable[str] = (),
    *,
    allowed: Iterable[str] = (),
) -> list[str]:
    """Every purity problem in one module of the package rooted at `root`. `allowed` (0.5)
    names modules a game's engine may import although they are banned by default (TST's
    `threading`, whose lock guards its derived-value memo); an allowed module and its
    submodules are not reported. Banned builtins, the clock and `numpy.random` stay banned."""
    allow = tuple(allowed)
    banned = tuple(b for b in (*BANNED_STDLIB, *banned_packages) if not _is_banned(b, allow))
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    module = _module_parts(path, root)
    package = module if path.name == "__init__.py" else module[:-1]
    is_rng = path.name == RNG_MODULE
    problems: list[str] = []

    def report(node: ast.AST, msg: str) -> None:
        problems.append(f"{path.name}:{getattr(node, 'lineno', '?')}: {msg}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _is_banned(alias.name, banned):
                    report(node, f"imports {alias.name}")
                if alias.name.startswith("numpy.random") and not is_rng:
                    report(node, "imports numpy.random")
        elif isinstance(node, ast.ImportFrom):
            source = _resolve_from(node, package)
            for target in [source] + [f"{source}.{a.name}" for a in node.names]:
                if _is_banned(target, banned):
                    report(node, f"imports {target}")
                    break
            if source == "numpy.random" and not is_rng:
                for alias in node.names:
                    if alias.name not in NP_RANDOM_ALLOWED:
                        report(node, f"imports numpy.random.{alias.name}")
            if source == "numpy" and any(a.name == "random" for a in node.names) and not is_rng:
                report(node, "imports numpy.random")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in BANNED_BUILTIN_CALLS:
                report(node, f"calls {func.id}()")
            if isinstance(func, ast.Attribute) and func.attr in CLOCK_ATTRS:
                receiver = _dotted(func.value) or ""
                if receiver.split(".")[-1] in CLOCK_RECEIVERS:
                    report(node, f"reads the clock via {receiver}.{func.attr}()")
        elif isinstance(node, ast.Attribute) and not is_rng:
            parts = (_dotted(node) or "").split(".")
            if (
                len(parts) == 3
                and parts[0] in ("np", "numpy")
                and parts[1] == "random"
                and parts[2] not in NP_RANDOM_ALLOWED
            ):
                report(node, f"uses {'.'.join(parts)}")
    return problems


def scan_package(
    root: Path, banned_packages: Iterable[str] = (), *, allowed: Iterable[str] = ()
) -> list[str]:
    banned, allow = tuple(banned_packages), tuple(allowed)
    return [
        p
        for f in sorted(root.rglob("*.py"))
        for p in find_violations(f, root, banned, allowed=allow)
    ]
