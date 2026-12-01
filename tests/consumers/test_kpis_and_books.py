"""0.4: every fixture consumer reads a closing balance through a `LedgerKpiProvider`, and
names its default book explicitly with `Chart.default_book` without moving any result."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

import pytest

from simcore.interfaces import KpiValue, LedgerKpiProvider
from simcore.kernel.ledger import Chart, LedgerBalances, account_balance
from simcore.state import CoreState
from tests.consumers import harness, plaza_like, pt_like, tst_like

CONSUMERS = {m.GAME: m.consumer for m in (pt_like, tst_like, plaza_like)}
CASH = {
    pt_like.GAME: (pt_like.FIRM, pt_like.CASH),
    tst_like.GAME: (tst_like.CO, tst_like.CASH),
    plaza_like.GAME: (plaza_like.ORG, plaza_like.DIRTY_CASH),
}


@dataclass(frozen=True)
class ClosingCash:
    account: str
    key: str = "closing_cash"

    def ledger_kpis(
        self, state: CoreState, entity_id: int, balances: LedgerBalances
    ) -> Mapping[str, KpiValue]:
        return {"closing_cash_cents": account_balance(balances, entity_id, self.account)}


@pytest.mark.parametrize("game", sorted(CONSUMERS))
def test_a_ledger_kpi_reads_the_closing_balance(game: str) -> None:
    base = CONSUMERS[game]()
    entity, account = CASH[game]
    provider = ClosingCash(account)
    assert isinstance(provider, LedgerKpiProvider)
    with_cash = replace(base, kpis=(*base.kpis, provider))
    plain, read = harness.play(base, 5, 12), harness.play(with_cash, 5, 12)
    for before, after in zip(plain, read, strict=True):
        kpis = dict(after["kpis"][str(entity)])
        cash = kpis.pop("closing_cash_cents")
        assert kpis == before["kpis"][str(entity)]  # the consumer's own KPIs are unchanged
        assert cash == after["balances"].get(f"{entity}:{account}:USD", 0)
        assert {k: v for k, v in after.items() if k != "kpis"} == {
            k: v for k, v in before.items() if k != "kpis"
        }


@pytest.mark.parametrize("game", sorted(CONSUMERS))
def test_naming_the_default_book_moves_nothing(game: str) -> None:
    base = CONSUMERS[game]()
    default = base.chart.default.code
    named = Chart(books=base.chart.books, bridges=base.chart.bridges, default_book=default)
    assert named.default is base.chart.default or named.default == base.chart.default
    assert harness.play(replace(base, chart=named), 3, 12) == harness.play(base, 3, 12)
