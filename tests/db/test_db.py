"""simcore_db (SC-0009): one transaction per turn, migrations per game, backups, the save's
write lock, inbox rendering."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import BaseModel
from sqlalchemy import text

from simcore.kernel.log import LogItem, inbox_item
from simcore_db import backup
from simcore_db.inbox import InboxTemplate, indefinite_article, render, render_items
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


def test_render_items_takes_a_games_own_templates_and_keeps_the_players_items() -> None:
    """0.4 (PT-M19a's cut 5): any template with a title and body; others' items and untemplated
    items stay in the turn log only; emission order is kept."""

    class GameTemplate(BaseModel):  # a game's own data model, as PT's InboxTemplate
        title: str
        body: str
        category: str = "people"

    templates = {"hired": GameTemplate(title="{name} joins", body="Pay {salary_cents}.")}
    items = [
        inbox_item(3, 1, "hired", name="Ada", salary_cents=100),
        inbox_item(3, 2, "hired", name="Bo", salary_cents=200),
        LogItem(3, 1, "note", "turn log only"),
        inbox_item(3, 1, "hired", name="Cy", salary_cents=300, link_kind="person", link_id=9),
    ]
    out = render_items(items, 1, templates)
    assert [(r.title, r.body) for r in out] == [
        ("Ada joins", "Pay $1.00."),
        ("Cy joins", "Pay $3.00."),
    ]
    assert out[1].item.link_kind == "person" and out[1].item.link_id == 9
    assert all(r.template == "hired" for r in out)


def test_a_save_from_a_newer_build_is_refused_and_left_untouched(save: Path) -> None:
    """0.5 (TST M57r-B): an unknown revision raises SaveTooNewError before any backup."""
    from simcore.kernel.errors import SaveTooNewError

    with make_engine(save).connect() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = 'ffff_from_the_future'"))
        conn.commit()
    before = save.read_bytes()
    m = Migrator(MIGRATIONS, suffix=SUFFIX)
    with pytest.raises(SaveTooNewError, match="newer version") as err:
        m.ensure_current(save)
    assert err.value.code == "save_too_new"
    assert save.read_bytes() == before
    assert sorted(p.name for p in save.parent.iterdir()) == [save.name]
