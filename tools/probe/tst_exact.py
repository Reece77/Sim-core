"""SC-0020's adoption probe: opt TST's RngFactory in to exact draws in a CI checkout (never in
TST's repository). Exact string edits, read with universal newlines so a Windows checkout's CRLF
does not matter. Usage: python tools/probe/tst_exact.py PATH/TO/tst/backend/tst/sim/rng.py"""

import sys
from pathlib import Path

EDITS = (
    (
        "        super().__init__(master_seed, table)\n",
        "        super().__init__(master_seed, table, exact=True)\n",
    ),
    (
        "        return np.random.Generator(np.random.PCG64(seq))\n",
        "        return self.generator_type(np.random.PCG64(seq))\n",
    ),
)

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
for old, new in EDITS:
    if text.count(old) != 1:
        sys.exit(f"expected one {old.strip()!r} in {path}")
    text = text.replace(old, new)
path.write_text(text, encoding="utf-8")
print(f"{path}: exact=True")
