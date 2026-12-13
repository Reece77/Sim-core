"""The modules each release lifted from a consumer game, as data (SC-0018).

A consumer's no-copy guard checks its own code against the modules lifted up to the version it
pins (`lifted_through`), so a release that lifts new code never breaks a consumer that has not
adopted it yet. Each entry is a module path; a package's `__init__` is listed by the package.
Append-only: a released entry never changes.
"""

from __future__ import annotations

from typing import Final

LIFTED: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    (
        "0.2.0",  # SC-0012
        (
            "simcore.actions",
            "simcore.hiring.formulas",
            "simcore.hiring.models",
            "simcore.kernel.fastcopy",
            "simcore.org.formulas",
            "simcore.org.models",
            "simcore.people.config",
            "simcore.people.formulas",
            "simcore.people.generator",
            "simcore.people.growth",
            "simcore.people.models",
            "simcore.people.phase",
            "simcore.people.reveal",
            "simcore.people.strain",
        ),
    ),
    ("0.3.0", ()),  # SC-0013 was built new, not lifted
    (
        "0.4.0",  # SC-0014, SC-0015, SC-0016, SC-0017
        (
            "simcore.events.catalog",
            "simcore.events.colleagues",
            "simcore.events.config",
            "simcore.events.content",
            "simcore.events.describe",
            "simcore.events.director",
            "simcore.events.effects",
            "simcore.events.formulas",
            "simcore.events.models",
            "simcore.events.modifiers",
            "simcore.events.render",
            "simcore.events.templates",
            "simcore.events.validate",
            "simcore.hiring.actions",
            "simcore.hiring.context",
            "simcore.hiring.hook",
            "simcore.hiring.phases",
            "simcore.hiring.records",
            "simcore.hiring.rules",
            "simcore.org.actions",
            "simcore.org.authority",
            "simcore.org.delegates",
            "simcore.org.phase",
            "simcore.org.pitches",
            "simcore.org.reports",
            "simcore.org.rules",
            "simcore.org.seat_models",
            "simcore.org.seats",
        ),
    ),
    ("0.4.1", ()),  # the three-consumer downstream job: no code lifted
    ("0.5.0", ()),  # the games' reports: interfaces widened, nothing lifted (SC-0019)
    ("0.6.0", ()),  # platform-exact draws; the automation lift moves to 0.7 (SC-0020)
    (
        "0.7.0",  # SC-0021: TST's share market, for PT's outside capital
        (
            "simcore.markets",
            "simcore.markets.config",
            "simcore.markets.formulas",
            "simcore.markets.offering",
            "simcore.markets.quote",
            "simcore.markets.register",
        ),
    ),
    ("1.0.0", ()),  # SC-0022: the interface freeze lifts nothing
    (
        "1.1.0",  # SC-0023: TST's talks and meetings, for PT's conversations
        (
            "simcore.talks",
            "simcore.talks.bounds",
            "simcore.talks.config",
            "simcore.talks.engine",
            "simcore.talks.meetings",
            "simcore.talks.models",
            "simcore.talks.opening",
        ),
    ),
)


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split("."))


def lifted_in(version: str) -> tuple[str, ...]:
    """The modules lifted in exactly this release (empty if it lifted none)."""
    for v, modules in LIFTED:
        if v == version:
            return modules
    return ()


def lifted_through(version: str) -> tuple[str, ...]:
    """Every module lifted in this release or an earlier one, sorted."""
    limit = _key(version)
    return tuple(sorted(m for v, mods in LIFTED if _key(v) <= limit for m in mods))


__all__ = ["LIFTED", "lifted_in", "lifted_through"]
