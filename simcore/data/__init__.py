"""The data registry: each game registers its validated data sections (plan 2.1; SC-0006).

Loading YAML stays outside the pure core (the game's loader reads files); the core takes the
parsed mappings, validates each registered section with its Pydantic model and hands back a
frozen, typed `DataSet`. An unknown section, a missing one, or invalid data fails at start-up
(TST ADR-0008).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from simcore.kernel.errors import InvalidDataError, RegistryError

M = TypeVar("M", bound=BaseModel)


class DataSet:
    __slots__ = ("_sections",)

    def __init__(self, sections: Mapping[str, BaseModel]) -> None:
        self._sections = MappingProxyType(dict(sorted(sections.items())))

    def section(self, name: str, model: type[M]) -> M:
        value = self._sections.get(name)
        if not isinstance(value, model):
            raise RegistryError(f"data section {name!r} is not a {model.__name__}")
        return value

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._sections)


class DataRegistry:
    def __init__(self) -> None:
        self._models: dict[str, type[BaseModel]] = {}

    def register(self, name: str, model: type[BaseModel]) -> None:
        if name in self._models:
            raise RegistryError(f"data section {name!r} is already registered")
        self._models[name] = model

    def load(self, raw: Mapping[str, Any]) -> DataSet:
        missing = sorted(set(self._models) - set(raw))
        extra = sorted(set(raw) - set(self._models))
        if missing or extra:
            raise InvalidDataError(f"data sections missing {missing}, unknown {extra}")
        sections: dict[str, BaseModel] = {}
        for name, model in sorted(self._models.items()):
            try:
                sections[name] = model.model_validate(raw[name])
            except ValidationError as exc:
                raise InvalidDataError(f"data section {name!r}: {exc}") from exc
        return DataSet(sections)
