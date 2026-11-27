"""Write or check ui/MANIFEST.json: the sha256 of every file under ui/ (SC-0010).

Games copy ui/ into frontend/src/core/ and check their copy against the MANIFEST.json of the
sim-core tag they pin (`python tools/ui_manifest.py --check <their copy>`), as their
check_vendored.py does for TST files today.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "ui"
MANIFEST = "MANIFEST.json"


def digests(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.name not in (MANIFEST, "README.md")
    }


def main(argv: list[str]) -> int:
    if argv[:1] == ["--write"]:
        (UI / MANIFEST).write_text(json.dumps(digests(UI), indent=1, sort_keys=True) + "\n")
        return 0
    root = Path(argv[1]) if argv[:1] == ["--check"] and len(argv) > 1 else UI
    recorded = json.loads((UI / MANIFEST).read_text())
    found = digests(root)
    drift = sorted(k for k in set(recorded) | set(found) if recorded.get(k) != found.get(k))
    for name in drift:
        print(f"ui drift: {name}")
    return 1 if drift else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
