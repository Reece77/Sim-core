"""TST ADR-0013: one stream name per call site (both games' `test_rng_call_sites.py`), generic.

Two call sites drawing from the same (turn, name, key) would reuse identical numbers, so each
`.stream(turn, "<name>", ...)` call must use a literal name no other call site uses. Core
machinery that draws on a stream its caller names (SC-0002 rule 4) passes the name through a
function parameter: such a call is allowed, and recorded as `(param)`, when the second
argument is a parameter of the enclosing function.
"""

from __future__ import annotations

import ast
from collections.abc import Container, Iterable
from pathlib import Path

PASSED_IN = "(param)"


def stream_calls(path: Path, root: Path) -> list[tuple[str | None, str]]:
    """(name, "file:line") per .stream(...) call: the literal name, PASSED_IN for a parameter
    of the enclosing function, or None for anything else."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[tuple[str | None, str]] = []

    def visit(node: ast.AST, params: frozenset[str]) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            a = node.args
            names = {x.arg for x in (*a.posonlyargs, *a.args, *a.kwonlyargs)}
            params = params | names
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "stream"
        ):
            arg = node.args[1] if len(node.args) > 1 else None
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                name: str | None = arg.value
            elif isinstance(arg, ast.Name) and arg.id in params:
                name = PASSED_IN
            else:
                name = None
            found.append((name, f"{path.relative_to(root).as_posix()}:{node.lineno}"))
        for child in ast.iter_child_nodes(node):
            visit(child, params)

    visit(tree, frozenset())
    return found


def check_call_sites(
    files: Iterable[Path], root: Path, known: Container[str], *, allow_passed_in: bool = True
) -> list[str]:
    problems: list[str] = []
    seen: dict[str, str] = {}
    for path in files:
        for name, where in stream_calls(path, root):
            if name == PASSED_IN:
                if not allow_passed_in:
                    problems.append(f"{where}: stream name must be a string literal")
            elif name is None:
                problems.append(f"{where}: stream name must be a literal or a parameter")
            elif name not in known:
                problems.append(f"{where}: unknown stream {name!r}")
            elif name in seen:
                problems.append(f"{where}: stream {name!r} already used at {seen[name]}")
            else:
                seen[name] = where
    return problems
