"""`simcore.kernel.fastcopy.replace` (lifted from PT, 0.2) equals `dataclasses.replace`, and
every sim-core dataclass has only init fields, which it relies on (PT's test, for sim-core's
own classes)."""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import pkgutil

import pytest
from hypothesis import given
from hypothesis import strategies as st

import simcore
from simcore.kernel.fastcopy import replace
from simcore.people.models import Employment


def _dataclasses() -> list[type]:
    out = []
    for info in pkgutil.walk_packages(simcore.__path__, "simcore."):
        module = importlib.import_module(info.name)
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if obj.__module__ == module.__name__ and dataclasses.is_dataclass(obj):
                out.append(obj)
    return out


def test_every_simcore_dataclass_has_only_init_fields() -> None:
    classes = _dataclasses()
    assert len(classes) > 30
    bad = [
        f"{c.__qualname__}.{f.name}" for c in classes for f in dataclasses.fields(c) if not f.init
    ]
    assert bad == []


@given(
    st.dictionaries(
        st.sampled_from(["entity_id", "start_turn", "salary_cents"]), st.integers(0, 99)
    )
)
def test_fastcopy_matches_dataclasses_replace(changes: dict[str, int]) -> None:
    e = Employment(id=1, person_id=2, entity_id=3, start_turn=4)
    assert replace(e, **changes) == dataclasses.replace(e, **changes)


def test_fastcopy_refuses_unknown_fields() -> None:
    with pytest.raises(TypeError):
        replace(Employment(id=1, person_id=2, entity_id=3, start_turn=4), nope=1)
