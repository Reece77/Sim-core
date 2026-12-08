"""Derived, seeded random streams (TST ADR-0002, ADR-0013, ADR-0024; SC-0002).

Each save stores one 64-bit master seed. A generator for a given turn, stream and entity key
is derived from it on demand, so no generator state is ever persisted, and adding a stream
never changes the draws of an existing one.

The derivation is TST's `tst/sim/rng.py` at `3da2f5b`, unchanged to the bit:
`SeedSequence(entropy=master_seed, spawn_key=(turn_key(turn), stream_id, *key))`, with a
negative turn (or key part) entering as `NEGATIVE_TURN_BASE + |turn|` (ADR-0024). For every
turn and key from 0 the spawn key is `(turn, id, *key)`, which is also PT's derivation, so
both games' draws are reproduced exactly (tests/determinism). What changed is where the
name-to-id table comes from: a `StreamTable` (core rows plus the game's registered rows)
instead of a module constant.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

import numpy as np

from simcore.kernel.errors import (
    InvalidSeedError,
    StreamRegistrationError,
    UnknownStreamError,
)
from simcore.kernel.exact import ExactGenerator

MAX_SEED: Final = 2**64 - 1
# ADR-0024: a turn before a game's turn 0 enters the seed sequence as NEGATIVE_TURN_BASE +
# |turn|. Turns from 0 enter as themselves, so a game that never goes negative is unchanged.
NEGATIVE_TURN_BASE: Final = 2**32  # derivation constant, never change it

# --- The stream policy (plan section 4; ADR SC-0002) ---------------------------------------
# Ids 1-19 are sim-core's, with TST's names and meanings. Never renumber or reuse an id: it
# is part of every draw. 17 is `governance`; TST and PT register their own names for it as
# aliases (SC-0002). 99 `misc` is for tests in every game.
CORE_STREAMS: Final[Mapping[str, int]] = MappingProxyType(
    {
        "people_gen": 1,  # (search_id, n): generated people
        "hiring": 2,  # (offer_id,): an offer's acceptance draw
        "morale": 3,  # (person_id,): monthly morale noise
        "events": 6,  # (): the event director's month
        "founder": 7,  # (founder_index,): a founder's build
        "growth": 8,  # (person_id,): monthly growth noise
        "reveal": 9,  # (observer_id, person_id): reveal record offsets
        "tags": 10,  # (person_id,): monthly tag reveals
        "resign": 11,  # (person_id,): the monthly resignation roll
        "retire": 12,  # (person_id,): the monthly retirement roll
        "actions": 13,  # (seq,): randomness inside a player action (ADR-0014)
        "delegate": 14,  # (person_id, n): a delegate's nth request this turn
        "governance": 17,  # a governing body's draws (aliased by TST and PT)
        "poach": 19,  # (person_id,): a rival approach's answer
        "misc": 99,  # tests only, in every game
    }
)
# Ids sim-core never draws on and no game but the one that defined them registers (TST's
# 4, 5, 15, 16 and 18). A table opts in with `legacy_reserved=True`; SC-0002 records that
# only TST does.
GAME_DEFINED_IDS: Final = frozenset({4, 5, 15, 16, 18})
CORE_ID_RANGE: Final = range(1, 20)
CORE_RESERVED: Final = range(200, 300)  # streams sim-core adds later
TEST_ID: Final = 99


def turn_key(turn: int) -> int:
    """The spawn key's part for `turn` (ADR-0024): itself from 0, NEGATIVE_TURN_BASE + |turn|
    before."""
    return turn if turn >= 0 else NEGATIVE_TURN_BASE - turn


@dataclass(frozen=True, slots=True)
class StreamTable:
    """The name-to-id table one game's `RngFactory` uses: the core rows, the game's own rows
    and the game's aliases of core names. Built once at start-up and validated."""

    ids: Mapping[str, int]

    @classmethod
    def build(
        cls,
        game: Mapping[str, int] | None = None,
        *,
        aliases: Mapping[str, str] | None = None,
        legacy_reserved: bool = False,
    ) -> StreamTable:
        """Validate and merge a game's table (SC-0002 rule 6): its names may not repeat a core
        name or alias; its ids may not fall in 1-19, 99 or 200-299 (ids 4, 5, 15, 16 and 18
        only with `legacy_reserved`), and no two of its rows may share a name or id. An alias
        names a core stream and must not clash with any name."""
        merged: dict[str, int] = dict(CORE_STREAMS)
        seen_ids: dict[int, str] = {}
        for name, sid in sorted((game or {}).items(), key=lambda kv: (kv[1], kv[0])):
            if not isinstance(name, str) or not name:
                raise StreamRegistrationError(f"stream name must be a non-empty str: {name!r}")
            if isinstance(sid, bool) or not isinstance(sid, int) or sid < 1:
                raise StreamRegistrationError(f"stream {name!r}: id must be a positive int")
            if name in CORE_STREAMS:
                raise StreamRegistrationError(f"stream {name!r} is a core stream")
            if sid in CORE_ID_RANGE and not (legacy_reserved and sid in GAME_DEFINED_IDS):
                raise StreamRegistrationError(f"stream {name!r}: id {sid} is in the core range")
            if sid == TEST_ID or sid in CORE_RESERVED:
                raise StreamRegistrationError(f"stream {name!r}: id {sid} is reserved")
            if sid in seen_ids:
                raise StreamRegistrationError(
                    f"stream {name!r}: id {sid} already used by {seen_ids[sid]!r}"
                )
            seen_ids[sid] = name
            merged[name] = sid
        for alias, target in sorted((aliases or {}).items()):
            if target not in CORE_STREAMS:
                raise StreamRegistrationError(f"alias {alias!r} must name a core stream")
            if alias in merged:
                raise StreamRegistrationError(f"alias {alias!r} clashes with a stream name")
            merged[alias] = CORE_STREAMS[target]
        return cls(MappingProxyType(dict(sorted(merged.items()))))

    def id_of(self, name: str) -> int:
        try:
            return self.ids[name]
        except KeyError:
            raise UnknownStreamError(f"unknown RNG stream {name!r}; register it") from None

    def __contains__(self, name: object) -> bool:
        return name in self.ids


CORE_TABLE: Final = StreamTable.build()


def _check_parts(turn: int, key: tuple[int, ...]) -> None:
    if isinstance(turn, bool) or not isinstance(turn, int):
        raise InvalidSeedError(f"turn must be an int, got {type(turn).__name__}")
    if not -NEGATIVE_TURN_BASE < turn < NEGATIVE_TURN_BASE:
        raise InvalidSeedError(f"turn out of range for an RNG stream: {turn}")
    for part in key:
        if isinstance(part, bool) or not isinstance(part, int):
            raise InvalidSeedError(f"stream keys must be ints, got {key!r}")
        if part <= -NEGATIVE_TURN_BASE:
            raise InvalidSeedError(f"stream key out of range: {key!r}")


def spawn_key(turn: int, stream_id: int, *key: int) -> tuple[int, ...]:
    """The seed sequence's spawn key (ADR-0024's mapping only when something is negative)."""
    _check_parts(turn, key)
    if turn >= 0 and (not key or min(key) >= 0):
        return (turn, stream_id, *key)
    return (turn_key(turn), stream_id, *(turn_key(p) for p in key))


def check_seed(master_seed: int) -> int:
    if isinstance(master_seed, bool) or not isinstance(master_seed, int):
        raise InvalidSeedError(f"master seed must be an int, got {type(master_seed).__name__}")
    if not 0 <= master_seed <= MAX_SEED:
        raise InvalidSeedError(f"master seed must be in 0..2**64-1, got {master_seed}")
    return master_seed


def derive_bits(master_seed: int, turn: int, stream_id: int, *key: int) -> np.random.PCG64:
    """The derivation's bit generator, by stream id: the one thing a draw depends on."""
    seq = np.random.SeedSequence(
        entropy=check_seed(master_seed), spawn_key=spawn_key(turn, stream_id, *key)
    )
    return np.random.PCG64(seq)


def derive(
    master_seed: int, turn: int, stream_id: int, *key: int, exact: bool = False
) -> np.random.Generator:
    """The derivation itself, by stream id (the determinism corpus reads every id 1-299).
    `exact=True` wraps the same bit generator in `ExactGenerator` (SC-0020)."""
    bits = derive_bits(master_seed, turn, stream_id, *key)
    return ExactGenerator(bits) if exact else np.random.Generator(bits)


class RngFactory:
    """Hands out independent generators keyed by (turn, stream name, *entity keys).

    ADR-0013: every call site uses its own stream name, and draws that belong to one entity
    pass that entity's id as a key, so they do not depend on iteration order.

    `exact=True` (SC-0020) makes every generator an `ExactGenerator`: the same bit generator and
    the same derivation, with platform-exact `standard_normal`, `normal` and `poisson`. The
    default is numpy's own `Generator`, so a game that does not opt in draws exactly as on 0.5.
    A game that overrides `stream` builds its generator with `generator_type`.
    """

    __slots__ = ("_exact", "_master_seed", "_table")

    def __init__(
        self, master_seed: int, table: StreamTable = CORE_TABLE, exact: bool = False
    ) -> None:
        self._master_seed = check_seed(master_seed)
        self._table = table
        self._exact = bool(exact)

    @property
    def exact(self) -> bool:
        """Whether this factory's generators are platform-exact (SC-0020)."""
        return self._exact

    @property
    def generator_type(self) -> type[np.random.Generator]:
        """The class `stream` wraps the derived bit generator in: `ExactGenerator` when exact,
        numpy's `Generator` otherwise."""
        return ExactGenerator if self._exact else np.random.Generator

    @property
    def master_seed(self) -> int:
        return self._master_seed

    @property
    def table(self) -> StreamTable:
        return self._table

    def stream(self, turn: int, name: str, *key: int) -> np.random.Generator:
        bits = derive_bits(self._master_seed, turn, self._table.id_of(name), *key)
        return self.generator_type(bits)
