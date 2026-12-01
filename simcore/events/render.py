"""Template rendering (TST formulas.md 16.4): `{placeholders}` filled from the names the game
resolves for an event's subject. Only what the player can see goes into names.

Lifted from PT `ptk/sim/events/render.py` (ported from TST's); changed: the names are the
game's (`NameResolver`: PT names the entity, its founder, people, the unit, the party and its
contact, the project, the area, a venue, a sum and a count of months).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from simcore.events.templates import PLACEHOLDER_RE
from simcore.people.models import Person


class NameResolver[T](Protocol):
    """The placeholder names for a subject (a `Subject` in the director, a `GameEvent` when a
    written event is drafted)."""

    def __call__(self, subject: T, /) -> dict[str, str]: ...


def full_name(person: Person) -> str:
    return f"{person.first_name} {person.last_name}"


def render(text: str, names: Mapping[str, str]) -> str:
    """Fill {placeholders}; an unknown one is left as written (templates are checked at load)."""
    return PLACEHOLDER_RE.sub(lambda m: names.get(m.group(1), m.group(0)), text)
