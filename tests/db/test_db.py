"""simcore_db (SC-0009): one transaction per turn, migrations per game, backups, the save's
write lock, inbox rendering."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text

from simcore.kernel.log import inbox_item
from simcore_db import backup
from simcore_db.inbox import InboxTemplate, indefinite_article, render
from simcore_db.migrate import Migrator
from simcore_db.session import make_engine, make_sessionmaker, shared_engine
from simcore_db.turns import SaveBusyError, SaveLocks, run_in_transaction

MIGRATIONS = Path(__file__).resolve().parent / "migrations"
SUFFIX = ".game.sqlite"


@pytest.fixture
def save(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("SIMCORE_SQLITE_SYNC", "OFF")
    path = tmp_path / f"dev{SUFFIX}"
    Migrator(MIGRATIONS, suffix=SUFFIX).upgrade_new(path)
    return path


def lines(path: Path) -> list[tuple[str, int]]:
    with make_engine(path).connect() as conn:
        return [
            tuple(r)
            for r in conn.execute(text("SELECT account, amount FROM ledger_line ORDER BY id"))
        ]  # type: ignore[misc]


def test_a_new_save_is_at_head(save: Path) -> None:
    m = Migrator(MIGRATIONS, suffix=SUFFIX)
    assert m.head_revision() == "0002" and m.is_current(save)


def test_a_turn_is_one_transaction(save: Path) -> None:
    maker = make_sessionmaker(shared_engine(save))

    def good(session):  # type: ignore[no-untyped-def]
        session.execute(
            text("INSERT INTO ledger_line (account, amount) VALUES ('1000', 5), ('4000', -5)")
        )
        session.execute(text("UPDATE save_meta SET current_turn = 1"))
        return "ok"

    def crash(session):  # type: ignore[no-untyped-def]
        session.execute(text("INSERT INTO ledger_line (account, amount) VALUES ('1000', 9)"))
        session.execute(text("UPDATE save_meta SET current_turn = 2"))
        raise RuntimeError("crash mid-turn")

    assert run_in_transaction(maker, good) == "ok"
    with pytest.raises(RuntimeError):
        run_in_transaction(maker, crash)
    assert lines(save) == [("1000", 5), ("4000", -5)]
    with make_engine(save).connect() as conn:
        assert conn.execute(text("SELECT current_turn FROM save_meta")).scalar() == 1


def test_an_old_save_is_backed_up_then_upgraded(save: Path) -> None:
    m = Migrator(MIGRATIONS, suffix=SUFFIX)
    m.downgrade(save, "0001")
    assert m.current_revision(save) == "0001"
    copy = m.ensure_current(save)
    assert copy is not None and copy.name == "dev.turn-000.pre-migration-0001.sqlite"
    assert m.is_current(save) and m.ensure_current(save) is None


def test_periodic_backups_prune_and_keep_negative_turns(save: Path) -> None:
    for turn in (-24, -1, 0, 1, 2):
        backup.periodic_backup(save, turn, keep=3, suffix=SUFFIX)
    names = [p.name for p in backup.periodic_backups(save, suffix=SUFFIX)]
    assert names == ["dev.turn-000.sqlite", "dev.turn-001.sqlite", "dev.turn-002.sqlite"]
    t = backup.periodic_backup_in_background(save, 3, keep=3, suffix=SUFFIX)
    t.join()
    manual = backup.manual_backup(save, 3, "20261127T120000", suffix=SUFFIX)
    assert manual.is_file() and backup.backup_dir(save, SUFFIX).name == "dev"


def test_the_write_lock_refuses_a_second_writer(save: Path) -> None:
    locks = SaveLocks()
    with locks.exclusive(save):
        assert locks.is_busy(save)
        with pytest.raises(SaveBusyError), locks.exclusive(save):
            pass
    assert not locks.is_busy(save)


def test_inbox_rendering() -> None:
    templates = {
        "hired": InboxTemplate("{name} joins", "{name} joins as {role:a} at {salary_cents}.")
    }
    title, body = render(
        inbox_item(3, 1, "hired", name="Ada", role="engineer", salary_cents=12_345_678), templates
    )
    assert title == "Ada joins" and body == "Ada joins as an engineer at $123,456.78."
    assert indefinite_article("hour") == "an" and indefinite_article("user") == "a"
