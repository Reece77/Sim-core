"""0.4 (PT-0019 core issue 1): mypy's dataclass plugin reads `hidden_field()` as a field
specifier, so a hidden field without a default may be followed by required fields, and one with
a default is typed by its default. Checked by running mypy on a small module."""

from __future__ import annotations

import textwrap
from pathlib import Path

from mypy import api

SOURCE = textwrap.dedent(
    """
    from dataclasses import dataclass

    from simcore.kernel.hidden import hidden_field


    @dataclass(frozen=True, slots=True)
    class P:
        a: float = hidden_field()
        b: int
        c: int | None = hidden_field(default=None)
        d: tuple[str, ...] = hidden_field(default_factory=tuple)


    p = P(1.0, 2)
    q = P(a=1.0, b=2, c=3, d=("x",))
    r: int = P(1.0, 2).c  # error: c is int | None
    """
)


def test_mypy_reads_hidden_field_as_a_field_specifier(tmp_path: Path) -> None:
    module = tmp_path / "hidden_probe.py"
    module.write_text(SOURCE)
    out, err, status = api.run(
        [str(module), "--strict", "--no-incremental", "--cache-dir", str(tmp_path / "cache")]
    )
    errors = [line for line in out.splitlines() if ": error:" in line]
    # Only the deliberate error: `hidden_field()` is not read as a default, and a defaulted
    # one keeps its declared type.
    assert len(errors) == 1, out + err
    assert "hidden_probe.py:17:" in errors[0], out
    assert "int | None" in errors[0], out
    assert status == 1
