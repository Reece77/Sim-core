"""Guard 9 (plan section 6; SC-0008): views carry only revealed values, and the core's own
view types pass the check."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from simcore.cases import Case, CaseView
from simcore.kernel.errors import HiddenValueError
from simcore.kernel.hidden import check_public, hidden_field, hidden_names, registered_views, view


@dataclass(frozen=True, slots=True)
class Person:
    id: int
    skill: float
    potential: float = hidden_field()


def test_hidden_fields_are_marked() -> None:
    assert hidden_names(Person) == {"potential"}
    assert hidden_names(Case) == {"true_odds_bp"}


def test_the_core_views_are_registered_and_safe() -> None:
    assert registered_views()[CaseView] is Case


def test_a_view_cannot_expose_a_hidden_field() -> None:
    with pytest.raises(HiddenValueError, match="repeats a hidden field"):

        @view(source=Person)
        @dataclass(frozen=True)
        class Leaky:
            id: int
            potential: float

    with pytest.raises(HiddenValueError, match="marked hidden"):

        @view(source=Person)
        @dataclass(frozen=True)
        class Marked:
            id: int
            secret: float = hidden_field()

    with pytest.raises(HiddenValueError, match="carries Person"):

        @view(source=Person)
        @dataclass(frozen=True)
        class Nested:
            id: int
            whole: Person


def test_check_public_refuses_a_hidden_record_anywhere() -> None:
    check_public({"a": [1, "x", (2.0, None)]})
    with pytest.raises(HiddenValueError):
        check_public({"people": [Person(1, 10.0, potential=19.0)]})
