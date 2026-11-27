"""SC-0011: the package version, the module version and the CHANGELOG agree."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import simcore

ROOT = Path(__file__).resolve().parents[2]


def test_versions_agree_and_the_changelog_has_the_release() -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert simcore.__version__ == version
    assert re.search(rf"^## \[{re.escape(version)}\]", (ROOT / "CHANGELOG.md").read_text(), re.M)
