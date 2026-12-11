"""SC-0022: the 1.x compatibility promise, enforced.

`tests/surface/v<major>.<minor>.0.json` records the frozen public surface at each minor release
(`tools/surface.py`). The live code must be compatible with every recorded file of its major, and
equal to its own minor's file. Each rule of SC-0022 is shown to bite by a seeded break: a change
applied to a copy of the recorded surface, standing for the release before it."""

from __future__ import annotations

import copy
import json
import sys
from functools import cache
from pathlib import Path
from typing import Any

import pytest

import simcore
from simcore._experimental import EXPERIMENTAL, is_experimental

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import surface  # noqa: E402


@cache
def live() -> dict[str, Any]:
    return surface.record()


def test_the_live_surface_keeps_every_recorded_promise() -> None:
    assert surface.check(live()) == []


def test_every_minor_of_this_major_has_a_file() -> None:
    major, minor, _ = surface.version()
    have = {key for key, _ in surface.recorded()}
    assert (major, minor) in have
    assert (1, 0) in have  # the freeze itself


def test_the_recording_is_the_same_in_every_run() -> None:
    assert surface.record() == live()


def test_experimental_entries_are_outside_the_surface() -> None:
    for module, names in live().items():
        assert not is_experimental(module)
        for name in names:
            assert not is_experimental(f"{module}.{name}")
    for entry, reason in EXPERIMENTAL:
        assert entry.startswith("simcore.") and reason
    assert "simcore.markets" not in live()
    assert "Hooks" not in live()["simcore.interfaces"]


def test_every_public_module_is_recorded() -> None:
    modules = set(live())
    for name in (
        "simcore.interfaces",
        "simcore.kernel.rng",
        "simcore.turn",
        "simcore.state",
        "simcore.governance",
        "simcore.cases",
        "simcore.kernel.ledger",
        "simcore.events.director",
        "simcore.hiring.context",
        "simcore._lifted",
        "simcore_db.turns",
        "simcore_llm.base",
        "simcore_testing.money_guard",
    ):
        assert name in modules, name
    assert not any(m.endswith("._ziggurat") or m == "simcore._experimental" for m in modules)


def test_the_files_name_their_versions() -> None:
    for (major, minor), data in surface.recorded():
        assert data["version"] == f"{major}.{minor}.0"
        for allowance in data["allowed"]:
            assert set(allowance) == {"name", "change", "reason"} and allowance["reason"]


def test_versions_follow_the_package() -> None:
    assert surface.version() == tuple(int(x) for x in simcore.__version__.split("."))


# --- the test of the test: one seeded break per rule ------------------------------------------


def _older(edit: Any) -> dict[str, Any]:
    """A copy of the live surface edited to stand for an earlier release."""
    old = copy.deepcopy(live())
    edit(old)
    return old


def _fn(old: dict[str, Any], module: str, name: str) -> dict[str, Any]:
    entry: dict[str, Any] = old[module][name]
    return entry


def _breaks(edit: Any) -> list[str]:
    return surface.compare(_older(edit), live())


INTERFACES = "simcore.interfaces"


def _remove_name(old: dict[str, Any]) -> None:
    old[INTERFACES]["gone_since"] = {"kind": "function", "params": [], "returns": "int"}


def _required_param_added(old: dict[str, Any]) -> None:
    # run_areas(state, rules, owners, rng, stream, *, spread, data=None): drop `spread`,
    # which has no default, so the live code reads as having added a required parameter.
    params = _fn(old, INTERFACES, "run_areas")["params"]
    params[:] = [p for p in params if p["name"] != "spread"]


def _reordered(old: dict[str, Any]) -> None:
    params = _fn(old, INTERFACES, "clamp_param")["params"]
    params[2], params[3] = params[3], params[2]


def _default_changed(old: dict[str, Any]) -> None:
    for p in _fn(old, INTERFACES, "run_areas")["params"]:
        if p["name"] == "data":
            p["default"] = "0"


def _protocol_member_added(old: dict[str, Any]) -> None:
    del old[INTERFACES]["EffectType"]["members"]["validate"]


def _state_field_appended(old: dict[str, Any]) -> None:
    old["simcore.cases"]["Case"]["dataclass"]["fields"].pop()


def _code_changed(old: dict[str, Any]) -> None:
    old["simcore.kernel.errors"]["SaveTooNewError"]["code"] = "too_new"


def _return_changed(old: dict[str, Any]) -> None:
    _fn(old, INTERFACES, "gather_work")["returns"] = "list[WorkItem]"


def _field_retyped(old: dict[str, Any]) -> None:
    old[INTERFACES]["WorkItem"]["dataclass"]["fields"][2]["annotation"] = "float"


def _constant_changed(old: dict[str, Any]) -> None:
    old["simcore.turn"]["SLOTS"]["value"] = "('decisions',)"


def _method_removed(old: dict[str, Any]) -> None:
    old[INTERFACES]["EffectRegistry"]["members"]["retired"] = {
        "kind": "method",
        "params": [],
        "returns": None,
    }


def _alias_changed(old: dict[str, Any]) -> None:
    old[INTERFACES]["KpiValue"]["value"] = " = int | None"


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        (_remove_name, "simcore.interfaces.gone_since: removed"),
        (_required_param_added, "simcore.interfaces.run_areas: required parameter spread added"),
        (_reordered, "simcore.interfaces.clamp_param: parameter low moved from position 3 to 2"),
        (_default_changed, "simcore.interfaces.run_areas: parameter data default changed"),
        (
            _protocol_member_added,
            "simcore.interfaces.EffectType.validate: member added to a protocol",
        ),
        (
            _state_field_appended,
            "simcore.cases.Case: field appended to a frozen record (closed_turn)",
        ),
        (_code_changed, "simcore.kernel.errors.SaveTooNewError: error code changed"),
        (_return_changed, "simcore.interfaces.gather_work: return annotation changed"),
        (
            _field_retyped,
            "simcore.interfaces.WorkItem: fields changed"
            " (a field removed, renamed, moved or retyped)",
        ),
        (_constant_changed, "simcore.turn.SLOTS: constant value changed"),
        (_method_removed, "simcore.interfaces.EffectRegistry.retired: removed"),
        (_alias_changed, "simcore.interfaces.KpiValue: alias value changed"),
    ],
)
def test_each_incompatible_change_fails(edit: Any, expected: str) -> None:
    assert expected in _breaks(edit)


# --- and the changes a minor may make pass ---------------------------------------------------


def _name_added(old: dict[str, Any]) -> None:
    del old[INTERFACES]["require_param"]


def _defaulted_param_added(old: dict[str, Any]) -> None:
    params = _fn(old, INTERFACES, "run_areas")["params"]
    params[:] = [p for p in params if p["name"] != "data"]


def _method_added(old: dict[str, Any]) -> None:
    del old[INTERFACES]["EffectRegistry"]["members"]["check"]


def _appendable_field_appended(old: dict[str, Any]) -> None:
    old[INTERFACES]["AreaContext"]["dataclass"]["fields"].pop()  # `data`, with its default


def _model_field_appended(old: dict[str, Any]) -> None:
    """Drop the last field of the first Pydantic model whose last field has a default."""
    for names in old.values():
        for entry in names.values():
            fields = entry.get("model", {}).get("fields", [])
            if fields and fields[-1]["has_default"]:
                fields.pop()
                return
    raise AssertionError("no model with a defaulted last field")


def _default_given(old: dict[str, Any]) -> None:
    for p in _fn(old, INTERFACES, "run_areas")["params"]:
        if p["name"] == "data":
            p.update(has_default=False, default=None)


@pytest.mark.parametrize(
    "edit",
    [
        _name_added,
        _defaulted_param_added,
        _method_added,
        _appendable_field_appended,
        _model_field_appended,
        _default_given,
    ],
)
def test_each_permitted_change_passes(edit: Any) -> None:
    assert _breaks(edit) == []


def test_a_required_field_appended_to_an_appendable_record_fails() -> None:
    new = copy.deepcopy(live())
    fields = new[INTERFACES]["AreaContext"]["dataclass"]["fields"]
    fields.append({"name": "x", "annotation": "int", "has_default": False, "init": True})
    assert "simcore.interfaces.AreaContext: required field appended" in surface.compare(live(), new)


def test_an_allowance_in_a_later_file_admits_a_widening(tmp_path: Path, monkeypatch: Any) -> None:
    """A widening a minor may make is admitted only when a later file lists it, with a reason."""
    old = _older(lambda o: _fn(o, INTERFACES, "gather_work").update(returns="list[WorkItem]"))
    widened = "simcore.interfaces.gather_work: return annotation changed"
    files = [((1, 0), {"version": "1.0.0", "allowed": [], "surface": old})]
    assert widened in surface.compare(old, live())
    allowance = {
        "name": "simcore.interfaces.gather_work",
        "change": "return annotation changed",
        "reason": "test",
    }
    files.append(((1, 1), {"version": "1.1.0", "allowed": [allowance], "surface": live()}))
    assert widened in surface.allowed_breaks(files)


def test_the_recorded_file_is_canonical_json() -> None:
    major, minor, _ = surface.version()
    path = surface.file_for(major, minor)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert path.read_text(encoding="utf-8") == json.dumps(data, indent=1, sort_keys=True) + "\n"
