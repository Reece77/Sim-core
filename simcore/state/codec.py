"""Canonical encoding of frozen dataclasses to JSON-safe values and back (SC-0003).

A sub-state's save mapper contract and its digest contribution both use this encoding, so a
value that round-trips also hashes the same after a reload. Supported field types: int, str,
bool, None, float (stored by `repr`, read back bit for bit), `Literal`, `type` aliases, `X | None`,
`tuple[X, ...]`, fixed tuples, `Mapping`/`dict` with str or int keys (encoded sorted), and
nested frozen dataclasses. Anything else is refused at encoding time, not silently stored.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import types
import typing
from collections.abc import Mapping
from typing import Any

from simcore.kernel.errors import SubStateError

type Json = bool | int | str | list[Json] | dict[str, Json] | None

_HINTS: dict[type, dict[str, Any]] = {}


def _hints(cls: type) -> dict[str, Any]:
    hints = _HINTS.get(cls)
    if hints is None:
        hints = _HINTS[cls] = typing.get_type_hints(cls)
    return hints


def encode(value: object) -> Json:
    """`value` as JSON-safe data (floats as their repr string, prefixed "f:")."""
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return "f:" + float.__repr__(value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: encode(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, tuple | list):
        return [encode(v) for v in value]
    if isinstance(value, Mapping):
        items = sorted(value.items(), key=lambda kv: (str(type(kv[0])), kv[0]))
        return {"__map__": [[encode(k), encode(v)] for k, v in items]}
    raise SubStateError(f"cannot encode a {type(value).__name__}")


def decode(hint: Any, data: Json) -> Any:
    """Rebuild a value of type `hint` from `encode`'s output."""
    if isinstance(hint, typing.TypeAliasType):  # a `type X = ...` alias: its value
        return decode(hint.__value__, data)
    origin = typing.get_origin(hint)
    args = typing.get_args(hint)
    if hint is type(None) or (data is None and _optional(hint)):
        return None
    if origin in (typing.Union, types.UnionType):
        inner = [a for a in args if a is not type(None)]
        if len(inner) == 1:
            return decode(inner[0], data)
        for a in inner:  # a union of plain types: the first that accepts the data
            try:
                return decode(a, data)
            except (SubStateError, TypeError, ValueError):
                continue
        raise SubStateError(f"no member of {hint} decodes {data!r}")
    if origin is typing.Literal:
        if data not in args:
            raise SubStateError(f"{data!r} is not one of {args}")
        return data
    if hint is float:
        if not isinstance(data, str) or not data.startswith("f:"):
            raise SubStateError(f"expected an encoded float, got {data!r}")
        return float(data[2:])
    if hint in (int, str, bool):
        if type(data) is not hint:
            raise SubStateError(f"expected {hint.__name__}, got {data!r}")
        return data
    if origin is tuple:
        if not isinstance(data, list):
            raise SubStateError(f"expected a list for {hint}, got {data!r}")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(decode(args[0], d) for d in data)
        if len(args) != len(data):
            raise SubStateError(f"expected {len(args)} items for {hint}")
        return tuple(decode(a, d) for a, d in zip(args, data, strict=True))
    if origin in (dict, Mapping, typing.Mapping) or (
        origin is not None and isinstance(origin, type) and issubclass(origin, Mapping)
    ):
        if not isinstance(data, dict) or "__map__" not in data:
            raise SubStateError(f"expected an encoded mapping, got {data!r}")
        pairs = data["__map__"]
        assert isinstance(pairs, list)
        out = {}
        for pair in pairs:
            assert isinstance(pair, list)
            out[decode(args[0], pair[0])] = decode(args[1], pair[1])
        return types.MappingProxyType(out) if origin is not dict else out
    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        if not isinstance(data, dict):
            raise SubStateError(f"expected an object for {hint.__name__}, got {data!r}")
        hints = _hints(hint)
        names = {f.name for f in dataclasses.fields(hint) if f.init}
        if set(data) != names:
            raise SubStateError(f"{hint.__name__}: fields {sorted(data)} != {sorted(names)}")
        return hint(**{n: decode(hints[n], data[n]) for n in sorted(names)})
    raise SubStateError(f"cannot decode type {hint!r}")


def _optional(hint: Any) -> bool:
    return type(None) in typing.get_args(hint)


def canonical(data: Json) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def digest_of(data: Json) -> str:
    return hashlib.sha256(canonical(data)).hexdigest()
