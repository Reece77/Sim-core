"""Guard 1 (plan section 6): `simcore` is pure (TST ADR-0002), and the scanner catches each
kind of violation (ported from both games' test_sim_purity.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from simcore_testing.purity import find_violations, scan_package

ROOT = Path(__file__).resolve().parents[2]
SIMCORE = ROOT / "simcore"
# sim-core's own impure packages, and every game, are out of bounds for the pure core.
BANNED = (
    "simcore_db",
    "simcore_llm",
    "simcore_testing",
    "tests",
    "tst",
    "ptk",
    "plaza",
    "pydantic_settings",
)


def test_simcore_is_pure() -> None:
    assert sorted(SIMCORE.rglob("*.py")), "no modules found"
    assert scan_package(SIMCORE, BANNED) == []


@pytest.fixture
def fake(tmp_path: Path) -> Path:
    root = tmp_path / "simcore"
    root.mkdir()
    (root / "__init__.py").write_text("")
    return root


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import random\n", "imports random"),
        ("from time import monotonic\n", "imports time"),
        ("import os\n", "imports os"),
        ("from pathlib import Path\n", "imports pathlib"),
        ("import yaml\n", "imports yaml"),
        ("import sqlite3\n", "imports sqlite3"),
        ("from simcore_db import session\n", "imports simcore_db"),
        ("from simcore_llm.base import Usage\n", "imports simcore_llm"),
        ("import simcore_testing\n", "imports simcore_testing"),
        ("from ptk.sim import rng\n", "imports ptk"),
        ("from tst.sim.state import GameState\n", "imports tst"),
        ("import sqlalchemy\n", "imports sqlalchemy"),
        ("import anthropic\n", "imports anthropic"),
        ("data = open('x').read()\n", "calls open()"),
        ("import datetime\nx = datetime.datetime.now()\n", "reads the clock"),
        ("from datetime import date\nx = date.today()\n", "reads the clock"),
        ("import numpy as np\nx = np.random.default_rng(1)\n", "uses np.random.default_rng"),
        ("import numpy as np\nx = np.random.rand()\n", "uses np.random.rand"),
        ("from numpy.random import default_rng\n", "imports numpy.random.default_rng"),
        ("x = eval('1')\n", "calls eval()"),
    ],
)
def test_scanner_flags(fake: Path, source: str, expected: str) -> None:
    module = fake / "bad.py"
    module.write_text(source)
    problems = find_violations(module, fake, BANNED)
    assert any(expected in p for p in problems), problems


def test_scanner_allows_generator_annotation(fake: Path) -> None:
    module = fake / "ok.py"
    module.write_text(
        "import numpy as np\n"
        "from datetime import timedelta\n"
        "def draw(gen: np.random.Generator) -> float:\n"
        "    return float(gen.random())\n"
    )
    assert find_violations(module, fake, BANNED) == []


def test_only_the_rng_module_builds_generators(fake: Path) -> None:
    rng = fake / "rng.py"
    rng.write_text("import numpy as np\ng = np.random.Generator(np.random.PCG64(1))\n")
    assert find_violations(rng, fake, BANNED) == []
