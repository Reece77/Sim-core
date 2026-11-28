"""The actions registry (0.2, lifted from PT's dispatcher): lookups by exact class, a fallback,
duplicate kinds and classes refused, and payloads that round-trip for replay."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import pytest

from simcore.actions import ActionRegistry, action_payload
from simcore.kernel.errors import InvalidActionError, RegistryError


@dataclass(frozen=True, slots=True)
class Hire:
    kind: Literal["hire"] = "hire"
    person_id: int = 0
    tags: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class Fire:
    kind: Literal["fire"] = "fire"
    person_id: int = 0


@dataclass(frozen=True, slots=True)
class Raid:
    kind: Literal["raid"] = "raid"
    site: str = ""


type Handler = Callable[[object], str]


def registry() -> ActionRegistry[Handler]:
    reg: ActionRegistry[Handler] = ActionRegistry()
    reg.register({"raid": Raid}, lambda a: "raid")
    reg.register_fallback({"hire": Hire, "fire": Fire}, lambda a: "people")
    return reg


def test_dispatch_by_class_with_a_fallback() -> None:
    reg = registry()
    assert reg.handler(Raid(site="x"))(Raid()) == "raid"
    assert reg.handler(Hire())(Hire()) == "people"
    assert reg.handler(Fire())(Fire()) == "people"
    assert sorted(reg.kinds) == ["fire", "hire", "raid"]


def test_a_kind_or_class_twice_is_refused() -> None:
    reg = registry()
    with pytest.raises(RegistryError):
        reg.register({"raid": Fire}, lambda a: "x")
    with pytest.raises(RegistryError):
        reg.register({}, lambda a: "x", also=(Raid,))
    with pytest.raises(RegistryError):
        reg.register_fallback({}, lambda a: "x")


def test_no_handler_without_a_fallback() -> None:
    reg: ActionRegistry[Handler] = ActionRegistry()
    with pytest.raises(InvalidActionError):
        reg.handler(Raid())


def test_payloads_round_trip() -> None:
    reg = registry()
    action = Hire(person_id=4, tags=(("a", 1), ("b", 2)))
    payload = action_payload(action)
    assert payload == {"kind": "hire", "person_id": 4, "tags": [["a", 1], ["b", 2]]}
    assert reg.from_payload(payload) == action
    with pytest.raises(InvalidActionError):
        reg.from_payload({"kind": "nope"})
    with pytest.raises(InvalidActionError):
        action_payload("not an action")
