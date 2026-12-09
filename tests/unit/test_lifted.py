"""SC-0018: the published list of lifted modules, which consumers' no-copy guards read."""

from __future__ import annotations

import importlib
import pkgutil
import re
from pathlib import Path

import simcore
from simcore import _lifted

ROOT = Path(__file__).resolve().parents[2]


def test_the_current_release_has_an_entry_and_versions_ascend() -> None:
    versions = [v for v, _ in _lifted.LIFTED]
    assert simcore.__version__ in versions
    assert versions == sorted(versions, key=_lifted._key) and len(set(versions)) == len(versions)
    for v in versions:  # each listed release has its CHANGELOG section
        assert re.search(rf"^## \[{re.escape(v)}\]", (ROOT / "CHANGELOG.md").read_text(), re.M)


def test_every_listed_module_imports_once() -> None:
    every = [m for _, mods in _lifted.LIFTED for m in mods]
    assert len(every) == len(set(every))
    for _, mods in _lifted.LIFTED:
        assert list(mods) == sorted(mods)
    for name in every:
        importlib.import_module(name)


def test_every_module_of_a_lifted_package_is_listed() -> None:
    """A new module of a lifted package must be listed in the release adding it."""
    listed = set(_lifted.lifted_through(simcore.__version__))
    for pkg in (
        "simcore.events",
        "simcore.hiring",
        "simcore.markets",
        "simcore.org",
        "simcore.people",
    ):
        base = importlib.import_module(pkg)
        for info in pkgutil.iter_modules(base.__path__):
            assert f"{pkg}.{info.name}" in listed, f"{pkg}.{info.name}"


def test_lifted_through_is_cumulative() -> None:
    assert _lifted.lifted_through("0.1.0") == ()
    assert set(_lifted.lifted_through("0.2.0")) == set(_lifted.lifted_in("0.2.0"))
    assert _lifted.lifted_through("0.3.0") == _lifted.lifted_through("0.2.0")
    assert set(_lifted.lifted_through("0.4.0")) == set(_lifted.lifted_in("0.2.0")) | set(
        _lifted.lifted_in("0.4.0")
    )
