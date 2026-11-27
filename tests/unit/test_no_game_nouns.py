"""Guard 2 (plan section 6): `simcore/` names no game concept, in code, strings or comments.

A word here is a whole word, case-insensitive; provenance notes say "TST" and "PT", never a
game's nouns. To extend sim-core with something a game calls by its own noun, find the
general name (an entity, a unit, a body, a case) first. ("product" is left out: the kernel's
money module, taken verbatim, uses it for multiplication.)
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "simcore"
NOUNS = (
    "matter",
    "matters",
    "practice",
    "practices",
    "partner",
    "partners",
    "partnership",
    "lawyer",
    "attorney",
    "judge",
    "court",
    "client",
    "clients",
    "firm",
    "firms",
    "startup",
    "chip",
    "fab",
    "plaza",
    "plazas",
    "cartel",
    "cell",
    "narco",
    "laundering",
    "launder",
    "heat",
    "territory",
)
PATTERN = re.compile(r"(?<![a-z])(" + "|".join(NOUNS) + r")(?![a-z])", re.IGNORECASE)


def offenders(root: Path) -> list[str]:
    found = []
    for path in sorted(root.rglob("*.py")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in PATTERN.finditer(line):
                found.append(f"{path.relative_to(root.parent)}:{n}: {m.group(0)!r}")
    return found


def test_simcore_names_no_game_noun() -> None:
    assert offenders(ROOT) == []


def test_the_lint_catches_a_noun(tmp_path: Path) -> None:
    pkg = tmp_path / "simcore"
    pkg.mkdir()
    (pkg / "x.py").write_text("def bill_client(matter_id: int) -> None: ...\n# a Partner's vote\n")
    assert len(offenders(pkg)) == 3
