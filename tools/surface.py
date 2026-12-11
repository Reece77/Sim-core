"""sim-core's frozen public surface, recorded and compared (SC-0022).

`record()` builds the surface of every public module of `simcore`, `simcore_db`,
`simcore_llm` and `simcore_testing` from the live code: each public name's kind and shape (a
function's parameters and return, a class's bases, protocol members, dataclass and Pydantic
fields, methods and properties, an error's `code`, a constant's value, a re-export's target).
Private modules are left out, except `simcore._lifted` (a data contract), and so is everything
`simcore._experimental` lists.

`compare(old, new)` lists every change from a released surface to the live one that SC-0022
says needs 2.0. A change a minor may make passes: a new name, a new parameter with a default, a
new method on a concrete class, a defaulted field appended to an appendable record (a Pydantic
model, or a dataclass listed in `APPENDABLE`). Anything else needs an allowance: an entry in a
later surface file's `allowed` list, `{"name": ..., "change": ..., "reason": ...}`, which SC-0022
admits only for a widening (a parameter's annotation, a class made generic with a default).

    uv run python tools/surface.py           # check the live code against tests/surface/
    uv run python tools/surface.py --write   # (re)record the current minor's file

`--write` records `tests/surface/v<major>.<minor>.0.json` for the version in
`simcore.__version__`, keeping its `allowed` list. A file for an earlier minor is released and is
never rewritten (the tool refuses).
"""

from __future__ import annotations

import ast
import dataclasses
import enum
import importlib
import inspect
import json
import pkgutil
import re
import sys
import typing
from collections.abc import Callable, Iterator
from pathlib import Path, PurePath
from types import ModuleType
from typing import Any

import pydantic

ROOT = Path(__file__).resolve().parents[1]
SURFACE_DIR = ROOT / "tests" / "surface"
PACKAGES = ("simcore", "simcore_db", "simcore_llm", "simcore_testing")
PUBLIC_PRIVATE_MODULES = frozenset({"simcore._lifted"})  # private by name, public as data
OWN_PREFIXES = tuple(p + "." for p in PACKAGES) + PACKAGES

# Dataclasses a game builds to call the core and never holds in state: a 1.x minor may append
# a field with a default to these (SC-0022). Every other dataclass's fields are frozen exactly,
# because PT's and Plaza's digests hash a held record's class and fields in order.
APPENDABLE: frozenset[str] = frozenset(
    {
        "simcore.hiring.context.HiringAccounts",
        "simcore.hiring.context.HiringKeys",
        "simcore.hiring.context.HiringText",
        "simcore.hiring.actions.SearchRequest",
        "simcore.interfaces.AreaContext",
    }
)

Surface = dict[str, Any]


# --- recording ------------------------------------------------------------------------------


def _modules() -> Iterator[ModuleType]:
    sys.path.insert(0, str(ROOT))
    from simcore._experimental import is_experimental

    for pkg_name in PACKAGES:
        pkg = importlib.import_module(pkg_name)
        names = [pkg_name] + [m.name for m in pkgutil.walk_packages(pkg.__path__, pkg_name + ".")]
        for name in sorted(names):
            private = any(part.startswith("_") for part in name.split("."))
            if private and name not in PUBLIC_PRIVATE_MODULES:
                continue
            if is_experimental(name):
                continue
            yield importlib.import_module(name)


def _clean(text: str) -> str:
    """A repr with object addresses removed and the checkout's own path written as `<repo>`,
    so it is the same from run to run and from machine to machine (a module's path constant)."""
    text = text.replace(str(ROOT), "<repo>")
    return re.sub(r" at 0x[0-9a-fA-F]+", "", text)


def _annotation(value: object) -> str | None:
    if value is inspect.Parameter.empty or value is inspect.Signature.empty:
        return None
    if isinstance(value, str):
        return value
    return _clean(inspect.formatannotation(value))


def _default(value: object) -> str:
    """A canonical rendering of a value: sets sorted, mappings by sorted key, recursively, and
    no object addresses, so a recording is the same in every process (any hash seed)."""
    if isinstance(value, frozenset | set):
        inner = ", ".join(sorted(_default(v) for v in value))
        return ("frozenset" if isinstance(value, frozenset) else "set") + "({" + inner + "})"
    if isinstance(value, typing.Mapping):
        items = sorted((_default(k), _default(v)) for k, v in value.items())
        return "{" + ", ".join(f"{k}: {v}" for k, v in items) + "}"
    if isinstance(value, tuple) and not hasattr(value, "_fields"):
        inner = ", ".join(_default(v) for v in value)
        return "(" + inner + ("," if len(value) == 1 else "") + ")"
    if isinstance(value, list):
        return "[" + ", ".join(_default(v) for v in value) + "]"
    if isinstance(value, PurePath):  # the same on every platform
        return "Path(" + repr(value.as_posix().replace(ROOT.as_posix(), "<repo>")) + ")"
    return _clean(repr(value))


def _signature(fn: Callable[..., Any]) -> dict[str, Any]:
    try:
        sig = inspect.signature(fn, eval_str=False)
    except (TypeError, ValueError):
        return {"params": None, "returns": None}
    params = [
        {
            "name": p.name,
            "kind": p.kind.name,
            "annotation": _annotation(p.annotation),
            "default": None if p.default is inspect.Parameter.empty else _default(p.default),
            "has_default": p.default is not inspect.Parameter.empty,
        }
        for p in sig.parameters.values()
    ]
    out: dict[str, Any] = {"params": params, "returns": _annotation(sig.return_annotation)}
    type_params = getattr(fn, "__type_params__", ())
    if type_params:
        out["type_params"] = [_type_param(t) for t in type_params]
    return out


def _type_param(t: object) -> str:
    try:
        bound = getattr(t, "__bound__", None)
        constraints = getattr(t, "__constraints__", ())
    except NameError as exc:  # a bound naming a type imported for type checking only
        return f"{getattr(t, '__name__', t)}: <unevaluable: {exc}>"
    name = getattr(t, "__name__", repr(t))
    if constraints:
        return f"{name}: ({', '.join(_annotation(c) or '' for c in constraints)})"
    if bound is not None:
        return f"{name}: {_annotation(bound)}"
    return str(name)


def _function(fn: Callable[..., Any]) -> dict[str, Any]:
    return {"kind": "function", **_signature(fn)}


def _member(raw: object) -> dict[str, Any] | None:
    if isinstance(raw, property):
        ret = _signature(raw.fget)["returns"] if raw.fget else None
        return {"kind": "property", "returns": ret, "settable": raw.fset is not None}
    if isinstance(raw, staticmethod):
        return {"kind": "staticmethod", **_signature(raw.__func__)}
    if isinstance(raw, classmethod):
        return {"kind": "classmethod", **_signature(raw.__func__)}
    if inspect.isfunction(raw):
        return {"kind": "method", **_signature(raw)}
    return None


def _class(cls: type, qualified: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "kind": "class",
        "bases": [_qualname(b) for b in cls.__bases__],
        "protocol": bool(getattr(cls, "_is_protocol", False)),
    }
    type_params = getattr(cls, "__type_params__", ())
    if type_params:
        out["type_params"] = [_type_param(t) for t in type_params]
    members: dict[str, Any] = {}
    for name, raw in vars(cls).items():
        if name.startswith("_") and name not in ("__init__", "__call__"):
            continue
        if name == "__init__" and out["protocol"]:
            continue  # typing's placeholder, not part of the protocol
        if name == "__init__" and dataclasses.is_dataclass(cls):
            continue  # a dataclass's __init__ is its fields
        info = _member(raw)
        if info is not None:
            members[name] = info
    if out["protocol"]:
        for name, ann in inspect.get_annotations(cls).items():
            if not name.startswith("_"):
                members[name] = {"kind": "attribute", "annotation": _annotation(ann)}
    out["members"] = dict(sorted(members.items()))
    if dataclasses.is_dataclass(cls):
        params = cls.__dataclass_params__  # type: ignore[attr-defined]
        out["dataclass"] = {
            "frozen": params.frozen,
            "slots": "__slots__" in cls.__dict__,
            "appendable": qualified in APPENDABLE,
            "fields": [
                {
                    "name": f.name,
                    "annotation": _annotation(f.type),
                    "has_default": f.default is not dataclasses.MISSING
                    or f.default_factory is not dataclasses.MISSING,
                    "init": f.init,
                }
                for f in dataclasses.fields(cls)
            ],
        }
    if issubclass(cls, pydantic.BaseModel) and cls is not pydantic.BaseModel:
        own = cls.model_fields
        out["model"] = {
            "appendable": True,
            "fields": [
                {
                    "name": name,
                    "annotation": _annotation(info.annotation),
                    "has_default": not info.is_required(),
                }
                for name, info in own.items()
            ],
        }
    if issubclass(cls, enum.Enum):
        out["enum"] = {m.name: _default(m.value) for m in cls}
    code = cls.__dict__.get("code")
    if isinstance(code, str) and issubclass(cls, Exception):
        out["code"] = code
    return out


def _qualname(obj: object) -> str:
    module = getattr(obj, "__module__", None)
    name = getattr(obj, "__qualname__", None) or getattr(obj, "__name__", repr(obj))
    return f"{module}.{name}" if module and module != "builtins" else str(name)


def _top_level_assignments(module: ModuleType) -> dict[str, str | None]:
    """The module's own top-level names: each alias's source text, None for other names."""
    try:
        source = inspect.getsource(module)
    except (OSError, TypeError):
        return {}
    names: dict[str, str | None] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.TypeAlias) and isinstance(node.name, ast.Name):
            params = ", ".join(ast.unparse(t) for t in node.type_params)
            head = f"[{params}]" if params else ""
            names[node.name.id] = head + " = " + ast.unparse(node.value)
            continue
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        for t in targets:
            if isinstance(t, ast.Name):
                names[t.id] = None
    return names


def _constant(value: object, alias_source: str | None = None) -> dict[str, Any]:
    if alias_source is not None:
        return {"kind": "alias", "value": alias_source}
    if isinstance(value, typing.TypeVar):
        return {"kind": "typevar", "value": _type_param(value)}
    return {"kind": "constant", "value": _default(value)}


def module_surface(module: ModuleType) -> dict[str, Any]:
    from simcore._experimental import is_experimental

    name = module.__name__
    own_assigned = _top_level_assignments(module)
    out: dict[str, Any] = {}
    for attr, value in sorted(vars(module).items()):
        if attr.startswith("_"):
            continue
        qualified = f"{name}.{attr}"
        if is_experimental(qualified):
            continue
        if inspect.ismodule(value):
            continue
        defined_in = getattr(value, "__module__", None)
        if inspect.isclass(value) or inspect.isfunction(value):
            if defined_in == name:
                out[attr] = _class(value, qualified) if inspect.isclass(value) else _function(value)
            elif defined_in and defined_in.startswith(OWN_PREFIXES):
                out[attr] = {"kind": "reexport", "target": _qualname(value)}
            continue
        if attr in own_assigned:
            out[attr] = _constant(value, own_assigned[attr])
    return out


def record() -> Surface:
    return {m.__name__: module_surface(m) for m in _modules()}


# --- comparing ------------------------------------------------------------------------------


def compare(old: Surface, new: Surface) -> list[str]:
    """Every change from `old` (a released surface) to `new` that needs 2.0 (SC-0022)."""
    breaks: list[str] = []
    for module, names in sorted(old.items()):
        if module not in new:
            breaks.append(f"{module}: module removed")
            continue
        for attr, before in sorted(names.items()):
            where = f"{module}.{attr}"
            after = new[module].get(attr)
            if after is None:
                breaks.append(f"{where}: removed")
                continue
            breaks.extend(_compare_entry(where, before, after))
    return breaks


def _compare_entry(where: str, before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    if before["kind"] != after["kind"]:
        return [f"{where}: kind {before['kind']} became {after['kind']}"]
    kind = before["kind"]
    if kind == "function":
        return _compare_signature(where, before, after)
    if kind == "class":
        return _compare_class(where, before, after)
    if kind == "reexport":
        return [] if before["target"] == after["target"] else [f"{where}: re-export moved"]
    if before.get("value") != after.get("value"):
        return [f"{where}: {kind} value changed"]
    return []


def _compare_signature(where: str, before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    out: list[str] = []
    if before.get("params") is None or after.get("params") is None:
        return out if before.get("params") == after.get("params") else [f"{where}: signature"]
    if before.get("returns") != after.get("returns"):
        out.append(f"{where}: return annotation changed")
    if before.get("type_params", []) != after.get("type_params", []):
        out.append(f"{where}: type parameters changed")
    old_params = {p["name"]: (i, p) for i, p in enumerate(before["params"])}
    new_params = {p["name"]: (i, p) for i, p in enumerate(after["params"])}
    positional = ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD")
    for name, (i, p) in old_params.items():
        if name not in new_params:
            out.append(f"{where}: parameter {name} removed")
            continue
        j, q = new_params[name]
        if p["kind"] != q["kind"]:
            out.append(f"{where}: parameter {name} kind {p['kind']} became {q['kind']}")
        if p["kind"] in positional and i != j:
            out.append(f"{where}: parameter {name} moved from position {i} to {j}")
        if p["annotation"] != q["annotation"]:
            out.append(f"{where}: parameter {name} annotation changed")
        if p["has_default"] and not q["has_default"]:
            out.append(f"{where}: parameter {name} lost its default")
        elif p["has_default"] and p["default"] != q["default"]:
            out.append(f"{where}: parameter {name} default changed")
    for name, (_, q) in new_params.items():
        if name in old_params or q["kind"] in ("VAR_POSITIONAL", "VAR_KEYWORD"):
            continue
        if not q["has_default"]:
            out.append(f"{where}: required parameter {name} added")
    return out


def _compare_class(where: str, before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    out: list[str] = []
    if before["bases"] != after["bases"]:
        out.append(f"{where}: bases changed")
    if before["protocol"] != after["protocol"]:
        out.append(f"{where}: protocol became a class or a class a protocol")
    if before.get("type_params", []) != after.get("type_params", []):
        out.append(f"{where}: type parameters changed")
    if before.get("code") != after.get("code"):
        out.append(f"{where}: error code changed")
    if before.get("enum") != after.get("enum"):
        out.append(f"{where}: enum members changed")
    old_members, new_members = before["members"], after["members"]
    for name, info in old_members.items():
        if name not in new_members:
            out.append(f"{where}.{name}: removed")
        else:
            out.extend(_compare_member(f"{where}.{name}", info, new_members[name]))
    if before["protocol"]:
        for name in sorted(set(new_members) - set(old_members)):
            out.append(f"{where}.{name}: member added to a protocol")
    for key in ("dataclass", "model"):
        if key in before or key in after:
            out.extend(_compare_fields(where, before.get(key), after.get(key)))
    return out


def _compare_member(where: str, before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    if before["kind"] != after["kind"]:
        return [f"{where}: kind {before['kind']} became {after['kind']}"]
    if before["kind"] == "property":
        out = []
        if before["returns"] != after["returns"]:
            out.append(f"{where}: return annotation changed")
        if before["settable"] and not after["settable"]:
            out.append(f"{where}: no longer settable")
        return out
    if before["kind"] == "attribute":
        return [] if before == after else [f"{where}: annotation changed"]
    return _compare_signature(where, before, after)


def _compare_fields(
    where: str, before: dict[str, Any] | None, after: dict[str, Any] | None
) -> list[str]:
    if before is None or after is None:
        return [f"{where}: no longer a record" if after is None else f"{where}: became a record"]
    out: list[str] = []
    for flag in ("frozen", "slots"):
        if before.get(flag) != after.get(flag):
            out.append(f"{where}: {flag} changed")
    old_fields, new_fields = before["fields"], after["fields"]
    if new_fields[: len(old_fields)] != old_fields:
        out.append(f"{where}: fields changed (a field removed, renamed, moved or retyped)")
        return out
    added = new_fields[len(old_fields) :]
    if added and not before["appendable"]:
        out.append(f"{where}: field appended to a frozen record ({added[0]['name']})")
    elif any(not f["has_default"] for f in added):
        out.append(f"{where}: required field appended")
    return out


# --- files ----------------------------------------------------------------------------------


def version() -> tuple[int, int, int]:
    sys.path.insert(0, str(ROOT))
    import simcore

    major, minor, patch = (int(x) for x in simcore.__version__.split("."))
    return major, minor, patch


def file_for(major: int, minor: int) -> Path:
    return SURFACE_DIR / f"v{major}.{minor}.0.json"


def recorded() -> list[tuple[tuple[int, int], dict[str, Any]]]:
    """Every recorded surface file, oldest first."""
    out = []
    for path in SURFACE_DIR.glob("v*.json"):
        m = re.fullmatch(r"v(\d+)\.(\d+)\.0\.json", path.name)
        if m:
            out.append(((int(m[1]), int(m[2])), json.loads(path.read_text(encoding="utf-8"))))
    return sorted(out, key=lambda item: item[0])


def allowed_breaks(files: list[tuple[tuple[int, int], dict[str, Any]]]) -> set[str]:
    return {f"{a['name']}: {a['change']}" for _, data in files for a in data.get("allowed", [])}


def check(live: Surface | None = None) -> list[str]:
    """Breaks from every recorded file to the live surface, less the allowances; and the
    current minor's file must exist and equal the live surface."""
    live = record() if live is None else live
    files = recorded()
    major, minor, _ = version()
    problems: list[str] = []
    current = [data for key, data in files if key == (major, minor)]
    if not current:
        problems.append(f"no surface file for {major}.{minor} (run tools/surface.py --write)")
    elif current[0]["surface"] != live:
        changed = sorted(
            m
            for m in live.keys() | current[0]["surface"].keys()
            if live.get(m) != current[0]["surface"].get(m)
        )
        problems.append(
            f"the live surface differs from v{major}.{minor}.0.json in {changed}; re-record it "
            "with tools/surface.py --write"
        )
    allowances = allowed_breaks(files)
    for (fmajor, fminor), data in files:
        if (fmajor, fminor) > (major, minor):
            problems.append(f"surface file v{fmajor}.{fminor}.0.json is newer than the version")
            continue
        if fmajor != major:
            continue  # a new major may break the old one's surface
        problems.extend(b for b in compare(data["surface"], live) if b not in allowances)
    return problems


def released(major: int, minor: int) -> bool:
    """True when the tag v<major>.<minor>.0 exists in this clone. CI's `check` job fetches the
    tags and fails if any tagged surface file differs from the tag's copy (SC-0022)."""
    import subprocess

    tag = f"refs/tags/v{major}.{minor}.0"
    result = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", tag], cwd=ROOT, capture_output=True, check=False
    )
    return result.returncode == 0


def write() -> Path:
    major, minor, _ = version()
    path = file_for(major, minor)
    newest = recorded()
    if newest and newest[-1][0] > (major, minor):
        raise SystemExit(f"refusing: a newer surface file exists than {major}.{minor}")
    if released(major, minor):
        raise SystemExit(f"refusing: v{major}.{minor}.0 is tagged, so its file is released")
    allowed = (
        json.loads(path.read_text(encoding="utf-8")).get("allowed", []) if path.exists() else []
    )
    data = {
        "version": f"{major}.{minor}.0",
        "note": "SC-0022: recorded by tools/surface.py; released files are never rewritten.",
        "allowed": allowed,
        "surface": record(),
    }
    SURFACE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return path


def main(argv: list[str]) -> int:
    if "--write" in argv:
        print(write())
        return 0
    problems = check()
    for p in problems:
        print(p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
