"""A pytest plugin: `--update-golden` and a `golden` fixture. A consumer enables it with
`pytest_plugins = ["simcore_testing.plugin"]` in its conftest and sets `GOLDEN_DIR`."""

from __future__ import annotations

from pathlib import Path

import pytest

from simcore_testing.golden import Golden


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="Regenerate golden snapshot files (record the reason in CHANGELOG.md)",
    )


@pytest.fixture
def golden(request: pytest.FixtureRequest) -> Golden:
    folder = getattr(request.module, "GOLDEN_DIR", None)
    if folder is None:
        folder = Path(str(request.path)).parent / "snapshots"
    return Golden(Path(folder), bool(request.config.getoption("--update-golden")))
