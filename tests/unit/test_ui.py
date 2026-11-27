"""The vendored UI shell (plan section 3): its manifest is current, and no file reaches into a
game's generated API client."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import ui_manifest  # noqa: E402


def test_the_manifest_matches_the_files() -> None:
    assert ui_manifest.main([]) == 0


def test_no_ui_file_imports_a_game_api() -> None:
    for path in sorted((ROOT / "ui").rglob("*.ts*")):
        text = path.read_text(encoding="utf-8")
        assert "/api" not in text and "@/api" not in text, path
