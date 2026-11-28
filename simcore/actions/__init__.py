"""Immediate actions (TST ADR-0014; plan 2.2, FRAMEWORK, 0.2): the dispatcher as a registry.

Lifted from PT `ptk/sim/actions/__init__.py`, whose dispatcher imported one body from each of
its systems. Here a game registers each system's action kinds (the `kind` string an action
carries, and its class) with the handler that applies them; `handler` finds an action's
handler by its exact class, and `fallback` takes any class not registered (PT's hiring
actions, as before). Payloads for the decision log and replay are an action's fields with
tuples as lists (`action_payload`), rebuilt by `from_payload`.

The bodies, their context and what they return are the game's: the registry is typed by
the handler the game registers. Randomness inside an action uses the core stream `actions`
keyed by the action's `seq` within the turn (TST ADR-0013); the game builds that generator.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, is_dataclass
from types import MappingProxyType
from typing import Any

from simcore.kernel.errors import InvalidActionError, RegistryError


class ActionRegistry[H: Callable[..., Any]]:
    """Action kinds and their handlers. Registration fails on a kind or class registered
    twice; lookups are by exact class, so the order of registration is never significant."""

    def __init__(self) -> None:
        self._kinds: dict[str, type[Any]] = {}
        self._handlers: dict[type[Any], H] = {}
        self._fallback: H | None = None

    def register(
        self, kinds: Mapping[str, type[Any]], handler: H, *, also: tuple[type[Any], ...] = ()
    ) -> None:
        """Register `kinds` (payload kind -> class) and every class in `also` (classes the
        handler applies that have no payload kind) with `handler`."""
        for kind, cls in kinds.items():
            if kind in self._kinds:
                raise RegistryError(f"action kind {kind!r} is already registered")
            self._kinds[kind] = cls
        for cls in (*kinds.values(), *also):
            if cls in self._handlers:
                raise RegistryError(f"action class {cls.__qualname__} is already registered")
            self._handlers[cls] = handler

    def register_fallback(self, kinds: Mapping[str, type[Any]], handler: H) -> None:
        """The handler for every class not registered (its own kinds still get payloads)."""
        if self._fallback is not None:
            raise RegistryError("a fallback handler is already registered")
        for kind, cls in kinds.items():
            if kind in self._kinds:
                raise RegistryError(f"action kind {kind!r} is already registered")
            self._kinds[kind] = cls
        self._fallback = handler

    @property
    def kinds(self) -> Mapping[str, type[Any]]:
        return MappingProxyType(self._kinds)

    def handler(self, action: object) -> H:
        found = self._handlers.get(type(action), self._fallback)
        if found is None:
            raise InvalidActionError(f"no handler for action {type(action).__qualname__}")
        return found

    def from_payload(self, payload: Mapping[str, Any]) -> Any:
        """Rebuild an action from its decision-log payload (replay, TST ADR-0014 3)."""
        kind = payload.get("kind")
        cls = self._kinds.get(str(kind))
        if cls is None:
            raise InvalidActionError(f"unknown action kind {kind!r}")
        return cls(**{k: _tuples(v) for k, v in payload.items()})


def _lists(value: Any) -> Any:
    return [_lists(v) for v in value] if isinstance(value, tuple) else value


def _tuples(value: Any) -> Any:
    """JSON lists back to (nested) tuples, as the action's fields hold them."""
    return tuple(_tuples(v) for v in value) if isinstance(value, list) else value


def action_payload(action: object) -> dict[str, Any]:
    """The decision-log payload: the action's fields (tuples as lists)."""
    if not is_dataclass(action) or isinstance(action, type):
        raise InvalidActionError(f"an action is a dataclass instance, got {type(action)!r}")
    return {k: _lists(v) for k, v in asdict(action).items()}
