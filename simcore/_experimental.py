"""What stays outside the 1.0 freeze (SC-0022), as data.

An experimental module (and every module under it) or name may change in any 1.x minor
release, with a CHANGELOG note; a game that uses one accepts that. Everything else public in
`simcore`, `simcore_db`, `simcore_llm` and `simcore_testing` is frozen, as recorded in
`tests/surface/`. Promoting an entry into the freeze removes it here in a minor release and
records it in that release's surface file; nothing frozen ever becomes experimental before 2.0.
"""

from __future__ import annotations

from typing import Final

EXPERIMENTAL: Final[tuple[tuple[str, str], ...]] = (
    # (module or name, why it is outside the freeze)
    (
        "simcore.interfaces.Hooks",
        "no game calls it (PT's delegate hook goes through simcore.hiring.hook)",
    ),
    (
        "simcore.markets",
        "one release old with one caller (PT); the clamp-before-climate order is unsettled "
        "(PT-M24 decision 10); frozen when TST adopts it or a second game builds on it",
    ),
    (
        "simcore.talks",
        "new in 1.1 with one caller (PT's conversations, PT-M28); frozen when TST adopts it in "
        "place of its own talks and meetings (SC-0023)",
    ),
)


def is_experimental(qualified: str) -> bool:
    """True for an experimental module, a module under one, or a name in one."""
    return any(qualified == e or qualified.startswith(e + ".") for e, _ in EXPERIMENTAL)
