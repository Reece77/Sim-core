"""0.7 (SC-0021): `simcore.markets` invariants. Splitting an amount by shares hands out every
unit and no holding gets more than one unit over its exact share; issuing, transferring and
cancelling keep the register sorted, non-negative and its total as each operation says; a
price is never below one unit."""

from __future__ import annotations

from fractions import Fraction

from hypothesis import given, settings
from hypothesis import strategies as st

from simcore.markets import formulas as f
from simcore.markets import register as reg

RANKS = ("owners", "person", "investor", "public")
holdings = st.lists(
    st.tuples(st.sampled_from(RANKS), st.integers(0, 20), st.integers(1, 10**9)), max_size=12
)


def _build(rows: list[tuple[str, int, int]]) -> reg.Register:
    r: reg.Register = ()
    for kind, hid, n in rows:
        r = reg.issue(r, kind, hid, n, RANKS)
    return r


@settings(max_examples=200)
@given(rows=holdings, amount=st.integers(0, 10**15))
def test_a_split_hands_out_every_unit_fairly(rows: list[tuple[str, int, int]], amount: int) -> None:
    r = _build(rows)
    parts = reg.split_by_shares(r, amount)
    t = reg.total(r)
    if t == 0:
        assert all(c == 0 for _, c in parts)
        return
    assert sum(c for _, c in parts) == amount
    for h, c in parts:
        exact = Fraction(amount * h.shares, t)
        assert exact - 1 < c < exact + 1


@settings(max_examples=200)
@given(rows=holdings, move=st.integers(0, 10**9), cut=st.integers(0, 10**9))
def test_register_operations_keep_it_whole(
    rows: list[tuple[str, int, int]], move: int, cut: int
) -> None:
    r = _build(rows)
    before = reg.total(r)
    assert list(r) == sorted(r, key=lambda h: (RANKS.index(h.kind), h.holder_id))
    if not r:
        return
    seller = (r[0].kind, r[0].holder_id)
    n = min(move, r[0].shares)
    r2 = reg.transfer(r, seller, ("public", 0), n, RANKS)
    assert reg.total(r2) == before and all(h.shares > 0 for h in r2)
    last = r2[-1]
    k = min(cut, last.shares)
    r3 = reg.cancel(r2, last.kind, last.holder_id, k, RANKS)
    assert reg.total(r3) == before - k


@given(value=st.integers(0, 10**16), shares=st.integers(1, 10**10), s=st.floats(0.5, 1.8))
def test_a_price_is_at_least_one_unit(value: int, shares: int, s: float) -> None:
    assert f.share_price_cents(value, shares, s) >= 1
    assert f.discount_price_cents(max(1, value % 10**9), 9_000) >= 1
