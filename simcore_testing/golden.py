"""The golden snapshot framework (both games' `tests/golden/test_golden.py`, generic).

A golden test plays a fixed script and compares each turn's record (a JSON-safe dict: the
state digest, the KPIs, the ledger totals) with a file in a snapshots folder. Files are never
edited by hand: run pytest with `--update-golden` (registered by `simcore_testing.plugin`)
to regenerate them, and record why in CHANGELOG.md. A missing file fails unless updating.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class GoldenMismatch(AssertionError):
    pass


@dataclass(frozen=True, slots=True)
class Golden:
    folder: Path
    update: bool = False

    def path(self, name: str) -> Path:
        return self.folder / f"{name}.json"

    def check(self, name: str, records: list[dict[str, Any]]) -> None:
        """Compare (or, when updating, write) one golden file; on a mismatch, name the first
        record that differs."""
        path = self.path(name)
        text = json.dumps(records, indent=1, sort_keys=True) + "\n"
        if self.update:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            return
        if not path.is_file():
            raise GoldenMismatch(f"{path} is missing: run pytest --update-golden")
        expected = json.loads(path.read_text(encoding="utf-8"))
        if expected == records:
            return
        for i, (want, got) in enumerate(zip(expected, records, strict=False)):
            if want != got:
                keys = sorted(k for k in set(want) | set(got) if want.get(k) != got.get(k))
                raise GoldenMismatch(f"{name}: record {i} differs in {keys}")
        raise GoldenMismatch(f"{name}: {len(records)} records, expected {len(expected)}")
