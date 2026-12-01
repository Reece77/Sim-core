"""Hidden values (TST ADR-0007, ADR-0023 section 3; SC-0008).

A field that holds a true value the player must not see (potential, a hidden trait, a case's
true odds, a deposit's true grade) is declared with `hidden_field()`. Anything that leaves the
engine (an API response, an LLM prompt) is built from a *view*: a frozen dataclass declared
with `@view(source=...)`, which is checked when it is declared:

- a view may not carry a field marked hidden, nor a field named like one of its source's
  hidden fields, nor a field whose type is a dataclass with hidden fields;
- `check_public(obj)` walks any value and raises if it meets an instance of a type with a
  hidden field (so a whole record cannot slip into a prompt or a response).

The marker is metadata only: it changes nothing about how the field stores or compares.
"""

from __future__ import annotations

import dataclasses
import typing
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, TypeVar

from simcore.kernel.errors import HiddenValueError

HIDDEN_KEY: Final = "simcore.hidden"
_VIEWS: dict[type, type] = {}  # view type -> source type
T = TypeVar("T")


if TYPE_CHECKING:
    # 0.4: type checkers see `hidden_field` as `dataclasses.field` itself, so mypy's dataclass
    # plugin treats it as a field specifier: `a: float = hidden_field()` is a field without a
    # default (a later required field is no error), and `hidden_field(default=x)` one with.
    # At run time it is the function below, which adds the marker (PT-0019's core issue 1).
    from dataclasses import field as hidden_field
else:

    def hidden_field(**kwargs: Any) -> Any:
        """A dataclass field holding a hidden true value (the `dataclasses.field` arguments,
        keyword only; `metadata` is merged with the hidden marker)."""
        metadata = dict(kwargs.pop("metadata", {}) or {})
        metadata[HIDDEN_KEY] = True
        return dataclasses.field(metadata=metadata, **kwargs)


HIDDEN_METADATA: Final[Mapping[str, object]] = MappingProxyType({HIDDEN_KEY: True})


def hidden_names(cls: type) -> frozenset[str]:
    """The names of a dataclass's fields marked hidden (empty for a non-dataclass)."""
    if not dataclasses.is_dataclass(cls):
        return frozenset()
    return frozenset(f.name for f in dataclasses.fields(cls) if f.metadata.get(HIDDEN_KEY))


def _dataclass_types(hint: object) -> set[type]:
    found: set[type] = set()
    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        found.add(hint)
    for arg in typing.get_args(hint):
        found |= _dataclass_types(arg)
    return found


def view(*, source: type) -> Callable[[type[T]], type[T]]:
    """Declare a frozen dataclass as the public view of `source`; checked at declaration."""

    def decorate(cls: type[T]) -> type[T]:
        if not dataclasses.is_dataclass(cls):
            raise HiddenValueError(f"view {cls.__name__} must be a dataclass")
        problems = view_problems(cls, source)
        if problems:
            raise HiddenValueError(f"view {cls.__name__}: " + "; ".join(problems))
        _VIEWS[cls] = source
        return cls

    return decorate


def view_problems(cls: type, source: type) -> list[str]:
    """Why `cls` is not a safe view of `source` (empty when it is)."""
    problems: list[str] = []
    secret = hidden_names(source)
    hints = typing.get_type_hints(cls)
    for f in dataclasses.fields(cls):
        if f.metadata.get(HIDDEN_KEY):
            problems.append(f"field {f.name} is marked hidden")
        if f.name in secret:
            problems.append(f"field {f.name} repeats a hidden field of {source.__name__}")
        for inner in _dataclass_types(hints.get(f.name)):
            if hidden_names(inner) and inner not in _VIEWS:
                problems.append(f"field {f.name} carries {inner.__name__}, which has hidden fields")
    return problems


def registered_views() -> Mapping[type, type]:
    return dict(_VIEWS)


def check_public(value: object, *, where: str = "value") -> None:
    """Raise HiddenValueError if `value` contains an instance of a type with hidden fields."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        if hidden_names(type(value)):
            raise HiddenValueError(f"{where} carries a {type(value).__name__}, which is hidden")
        for f in dataclasses.fields(value):
            check_public(getattr(value, f.name), where=f"{where}.{f.name}")
    elif isinstance(value, Mapping):
        for k, v in value.items():
            check_public(k, where=f"{where}[key]")
            check_public(v, where=f"{where}[{k!r}]")
    elif isinstance(value, list | tuple | set | frozenset):
        for i, item in enumerate(value):
            check_public(item, where=f"{where}[{i}]")


__all__ = [
    "HIDDEN_KEY",
    "HIDDEN_METADATA",
    "check_public",
    "hidden_field",
    "hidden_names",
    "registered_views",
    "view",
    "view_problems",
]
