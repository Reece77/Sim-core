"""Log items produced by turns and actions; a game's persistence turns templated ones into
inbox items (TST `tst/sim/log.py`, PT `ptk/sim/log.py`).

Changed from both: `entity_id` for each game's own player entity, and `link_kind` is a plain string
each game validates against its own screens (the games' `LinkKind` literals stay theirs).
"""

from __future__ import annotations

from dataclasses import dataclass

type ParamValue = str | int


@dataclass(frozen=True, slots=True)
class LogItem:
    turn: int
    entity_id: int | None
    kind: str
    message: str
    template: str | None = None  # the game's inbox template key; None = turn log only
    params: tuple[tuple[str, ParamValue], ...] = ()  # names ending _cents render as money
    link_kind: str | None = None
    link_id: int | None = None
    in_digest: bool = False  # from an automated area; the digest links to it (TST 40.4)


def inbox_item(
    turn: int,
    entity_id: int,
    template: str,
    *,
    link_kind: str | None = None,
    link_id: int | None = None,
    **params: ParamValue,
) -> LogItem:
    """A log item that becomes an inbox entry for the player's entity."""
    return LogItem(
        turn=turn,
        entity_id=entity_id,
        kind=template,
        message=", ".join(f"{k}={v}" for k, v in sorted(params.items())),
        template=template,
        params=tuple(sorted(params.items())),
        link_kind=link_kind,
        link_id=link_id,
    )
