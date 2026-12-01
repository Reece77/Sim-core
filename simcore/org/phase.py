"""The org's part of the turn (TST formulas.md 13.7, 13.8; 0.4): this turn's one-off morale
nudges added to each person's morale after the monthly morale step, then cleared.

Lifted from PT `ptk/sim/firmorg/phase.py`. The game says whose morale is tracked (`morale`
None: not tracked, e.g. its founders) and who is still on some entity's books; nudges to
anyone else are dropped with the rest.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from simcore.kernel.scale import clamp_morale
from simcore.org.models import OrgState


def nudge_totals(org: OrgState) -> dict[int, float]:
    """Each person's nudges added up, in the order recorded."""
    totals: dict[int, float] = {}
    for n in org.nudges:
        totals[n.person_id] = totals.get(n.person_id, 0.0) + n.points
    return totals


def nudged_morale(
    org: OrgState,
    morale: Callable[[int], float | None],
    on_books: Callable[[int], bool],
) -> list[tuple[int, float]]:
    """(person id, new morale) for each nudged person whose morale is tracked and who is on
    the books, by id; morale clamped to its scale."""
    totals = nudge_totals(org)
    out = []
    for pid in sorted(totals):
        current = morale(pid)
        if current is not None and on_books(pid):
            out.append((pid, clamp_morale(current + totals[pid])))
    return out


def cleared(org: OrgState) -> OrgState:
    return replace(org, nudges=())
