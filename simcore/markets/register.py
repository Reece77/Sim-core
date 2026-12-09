"""A share register (new in 0.7, from TST's cap table, `tst/sim/finance/captable.py`, made
generic): holdings by holder kind and holder id, the shares in issue, issuing, transferring
and cancelling shares, and splitting an amount (a dividend, a sale's proceeds) by shares.

Holder kinds are the game's own words (the game's owners, people, investors, the public); a
holding of zero shares is dropped. Registers are tuples sorted by (kind rank, holder id), with
the rank the order the game gives its kinds.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from simcore.kernel.errors import SimError


class RegisterError(SimError):
    code = "share_register"


@dataclass(frozen=True, slots=True)
class Holding:
    kind: str
    holder_id: int  # 0 for a holder that is not a numbered record (the public)
    shares: int


type Register = tuple[Holding, ...]


def total(register: Register) -> int:
    return sum(h.shares for h in register)


def held(register: Register, kind: str, holder_id: int) -> int:
    return next((h.shares for h in register if (h.kind, h.holder_id) == (kind, holder_id)), 0)


def held_by(register: Register, kind: str) -> int:
    return sum(h.shares for h in register if h.kind == kind)


def share_bp(register: Register, kind: str) -> int:
    """A kind's holding in bp of the shares in issue, rounded down."""
    t = total(register)
    return held_by(register, kind) * 10_000 // t if t else 0


def with_shares(
    register: Register, kind: str, holder_id: int, shares: int, ranks: Sequence[str]
) -> Register:
    """The register with the holder holding exactly `shares` (dropped at zero)."""
    if shares < 0:
        raise RegisterError(f"{kind} {holder_id}: negative holding")
    rank = {k: i for i, k in enumerate(ranks)}
    if kind not in rank:
        raise RegisterError(f"unknown holder kind {kind!r}")
    rest = [h for h in register if (h.kind, h.holder_id) != (kind, holder_id)]
    if shares:
        rest.append(Holding(kind, holder_id, shares))
    return tuple(sorted(rest, key=lambda h: (rank[h.kind], h.holder_id)))


def issue(
    register: Register, kind: str, holder_id: int, shares: int, ranks: Sequence[str]
) -> Register:
    """New shares to a holder (the others are diluted)."""
    return with_shares(register, kind, holder_id, held(register, kind, holder_id) + shares, ranks)


def transfer(
    register: Register,
    seller: tuple[str, int],
    buyer: tuple[str, int],
    shares: int,
    ranks: Sequence[str],
) -> Register:
    """Shares from one holder to another; the shares in issue are unchanged."""
    have = held(register, *seller)
    if shares > have:
        raise RegisterError(f"{seller}: holds {have}, cannot sell {shares}")
    out = with_shares(register, *seller, have - shares, ranks)
    return issue(out, *buyer, shares, ranks)


def cancel(
    register: Register, kind: str, holder_id: int, shares: int, ranks: Sequence[str]
) -> Register:
    """Shares bought back from a holder and cancelled (the others' shares rise)."""
    have = held(register, kind, holder_id)
    if shares > have:
        raise RegisterError(f"{kind} {holder_id}: holds {have}, cannot cancel {shares}")
    return with_shares(register, kind, holder_id, have - shares, ranks)


def split_by_shares(register: Register, amount: int) -> tuple[tuple[Holding, int], ...]:
    """`amount` (integer minor units) split over the holdings by shares, rounded down, with
    the remainder going one unit at a time to the largest holdings (ties: register order), so
    the parts sum to `amount` exactly."""
    t = total(register)
    if t <= 0 or amount <= 0:
        return tuple((h, 0) for h in register)
    parts = [amount * h.shares // t for h in register]
    left = amount - sum(parts)
    order = sorted(range(len(register)), key=lambda i: (-register[i].shares, i))
    for i in order[:left]:
        parts[i] += 1
    return tuple(zip(register, parts, strict=True))
