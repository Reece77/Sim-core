"""0.4 (SC-0016; PT-M19a's cut 3): a game's own root dataclass as its state root. Each fixture
consumer, played on a `RootState` root built from its sub-states, gives every turn the same
sub-states, ledger and KPIs as on a `CoreState`, and the root's digest is its own class's."""

from __future__ import annotations

import dataclasses
from typing import Any, ClassVar

import pytest

from simcore.interfaces import build_snapshot
from simcore.kernel.errors import SubStateError
from simcore.state import (
    CoreState,
    RootState,
    StateRoot,
    SubStateRegistry,
    check_root,
    root_digest,
    root_sub_digests,
    sub_digests,
)
from simcore.turn import advance_turn
from tests.consumers import harness, plaza_like, pt_like, tst_like

CONSUMERS = {m.GAME: m.consumer for m in (pt_like, tst_like, plaza_like)}


def root_class(consumer: harness.Consumer) -> type[RootState]:
    """The consumer's state as a game would declare it: a frozen root with `turn` and one
    field per sub-state, named by its key."""
    registry = SubStateRegistry(consumer.specs).freeze()
    fields: list[Any] = [("turn", int)]
    fields += [(s.key, s.type, dataclasses.field(default=s.empty)) for s in registry.specs]
    cls = dataclasses.make_dataclass(
        f"{consumer.game.title()}Root",
        fields,
        bases=(RootState,),
        frozen=True,
        slots=True,
        namespace={"__substates__": registry},
    )
    cls.__annotations__["turn"] = int
    for s in registry.specs:
        cls.__annotations__[s.key] = s.type
    return cls


def to_root(cls: type[RootState], state: CoreState) -> RootState:
    values = {key: state.subs[key] for key in state.subs}
    root: RootState = cls(turn=state.turn, **values)  # type: ignore[call-arg]
    return root


@pytest.mark.parametrize("game", sorted(CONSUMERS))
def test_a_consumer_on_its_own_root_plays_the_same_turns(game: str) -> None:
    consumer = CONSUMERS[game]()
    cls = root_class(consumer)
    check_root(cls)
    phases = harness.registry(consumer)
    core, balances, rng = harness.new_game(consumer, 6)
    root = to_root(cls, core)
    assert isinstance(root, StateRoot) and isinstance(core, StateRoot)
    root_balances = balances
    for _ in range(12):
        common: dict[str, Any] = {
            "balance": None,
            "data": consumer.effects,
            "chart": consumer.chart,
            "kpis": consumer.kpis,
            "entity_ids": consumer.entity_ids,
        }
        a = advance_turn(
            phases, core, consumer.decisions(core.turn), rng, balances=balances, **common
        )
        b = advance_turn(
            phases,
            root,  # type: ignore[arg-type]  # TurnContext stays typed on CoreState in 0.x
            consumer.decisions(root.turn),
            rng,
            balances=root_balances,
            **common,
        )
        core, balances = a.new_state, a.balances
        root, root_balances = b.new_state, b.balances  # type: ignore[assignment]
        assert type(root) is cls and root.turn == core.turn
        assert root_sub_digests(root) == sub_digests(core)
        assert dict(root_balances) == dict(balances)
        assert a.ledger_entries == b.ledger_entries and a.log_items == b.log_items
        assert a.snapshot == b.snapshot
        assert build_snapshot(root, consumer.kpis, consumer.entity_ids) == build_snapshot(
            core, consumer.kpis, consumer.entity_ids
        )
    assert root_digest(root) == root_digest(to_root(cls, core))


def test_check_root_refuses_a_root_that_does_not_hold_its_sub_states() -> None:
    consumer = pt_like.consumer()
    registry = SubStateRegistry(consumer.specs).freeze()

    @dataclasses.dataclass(frozen=True, slots=True)
    class Missing(RootState):
        __substates__: ClassVar[SubStateRegistry] = registry
        turn: int

    with pytest.raises(SubStateError, match="has no field"):
        check_root(Missing)

    @dataclasses.dataclass(slots=True)
    class Thawed(RootState):
        __substates__: ClassVar[SubStateRegistry] = registry
        turn: int

    with pytest.raises(SubStateError, match="frozen"):
        check_root(Thawed)


def test_a_root_replaces_sub_states_and_turn_without_touching_the_rest() -> None:
    consumer = pt_like.consumer()
    cls = root_class(consumer)
    root = to_root(cls, harness.new_game(consumer, 1)[0])
    body = root.sub(pt_like.PartnershipState)
    moved = root.with_turn(7).with_sub(dataclasses.replace(body))
    assert moved.turn == 7 and moved.sub(pt_like.PartnershipState) == body
    assert moved.sub(pt_like.Practice) is root.sub(pt_like.Practice)
    with pytest.raises(SubStateError, match="not registered"):
        root.with_sub(object())
