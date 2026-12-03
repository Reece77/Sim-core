"""Run a game's Alembic migrations against one save file (TST ADR-0004 section 3).

From TST `tst/db/migrate.py` at `3da2f5b`; changed: a `Migrator` holds the game's
migrations folder, save suffix and the SQL that reads a save's current turn, instead of
module constants, so each game keeps its own chain and sim-core owns no table.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.script.revision import ResolutionError
from alembic.util import CommandError
from sqlalchemy import text

from simcore.kernel.errors import SaveTooNewError
from simcore_db.backup import SAVE_SUFFIX, pre_migration_backup
from simcore_db.session import DEFAULT_SYNC_ENV, make_engine

log = logging.getLogger(__name__)


class Migrator:
    def __init__(
        self,
        migrations_dir: Path,
        *,
        suffix: str = SAVE_SUFFIX,
        turn_sql: str = "SELECT current_turn FROM save_meta",
        sync_env: str = DEFAULT_SYNC_ENV,
    ) -> None:
        self.migrations_dir = migrations_dir
        self.suffix = suffix
        self.turn_sql = turn_sql
        self.sync_env = sync_env
        self._head: str | None = None
        # Saves seen at head, keyed by path, creation time and head (TST M6 sub-task 0).
        self._at_head: set[tuple[str, int, str]] = set()
        self._schema: dict[str, Path] = {}  # one migrated empty schema per head

    def _config(self) -> Config:
        cfg = Config()
        cfg.set_main_option("script_location", str(self.migrations_dir))
        return cfg

    def _known(self, revision: str) -> bool:
        """Whether this build's migrations folder has `revision`."""
        try:
            return ScriptDirectory.from_config(self._config()).get_revision(revision) is not None
        except (CommandError, ResolutionError):
            return False

    def head_revision(self) -> str:
        if self._head is None:
            head = ScriptDirectory.from_config(self._config()).get_current_head()
            if head is None:
                raise RuntimeError("no migrations found")
            self._head = head
        return self._head

    def _key(self, save_path: Path) -> tuple[str, int, str]:
        return (str(save_path.resolve()), save_path.stat().st_ctime_ns, self.head_revision())

    def current_revision(self, save_path: Path) -> str | None:
        engine = make_engine(save_path, self.sync_env)
        try:
            with engine.connect() as conn:
                return MigrationContext.configure(conn).get_current_revision()
        finally:
            engine.dispose()

    def is_current(self, save_path: Path) -> bool:
        if self._key(save_path) in self._at_head:
            return True
        if self.current_revision(save_path) == self.head_revision():
            self._at_head.add(self._key(save_path))
            return True
        return False

    def forget(self, save_path: Path) -> None:
        resolved = str(save_path.resolve())
        self._at_head = {k for k in self._at_head if k[0] != resolved}

    def _run(self, save_path: Path, revision: str, *, down: bool = False) -> None:
        if save_path.exists():
            self.forget(save_path)
        cfg = self._config()
        engine = make_engine(save_path, self.sync_env)
        try:
            with engine.begin() as conn:
                cfg.attributes["connection"] = conn
                if down:
                    command.downgrade(cfg, revision)
                else:
                    command.upgrade(cfg, revision)
        finally:
            engine.dispose()

    def upgrade_new(self, save_path: Path) -> None:
        """Create the schema in a brand-new save: migrate one empty schema per process and
        copy it (the same file as running them again, without the time)."""
        head = self.head_revision()
        schema = self._schema.get(head)
        if schema is None or not schema.is_file():
            schema = Path(tempfile.mkdtemp(prefix="simcore-schema-")) / "schema.sqlite"
            self._run(schema, "head")
            engine = make_engine(schema, self.sync_env)
            try:
                with engine.connect() as conn:
                    conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                engine.dispose()
            self._schema[head] = schema
        shutil.copyfile(schema, save_path)
        self._at_head.add(self._key(save_path))

    def downgrade(self, save_path: Path, revision: str) -> None:
        self._run(save_path, revision, down=True)

    def _current_turn(self, save_path: Path) -> int:
        engine = make_engine(save_path, self.sync_env)
        try:
            with engine.connect() as conn:
                try:
                    value = conn.execute(text(self.turn_sql)).scalar()
                except Exception:
                    return 0
                return int(value or 0)
        finally:
            engine.dispose()

    def ensure_current(self, save_path: Path) -> Path | None:
        """Upgrade an existing save to head, backing it up first. Returns the backup.

        0.5: a save at a revision this build's migrations do not know was made by a newer
        build; `SaveTooNewError` is raised before any backup or upgrade, so the save is left
        untouched (TST M57r-B)."""
        if self._key(save_path) in self._at_head:
            return None
        current = self.current_revision(save_path)
        if current == self.head_revision():
            self._at_head.add(self._key(save_path))
            return None
        if current is not None and not self._known(current):
            raise SaveTooNewError(
                f"{save_path.name.split('.')[0]} was made by a newer version of the game: "
                "update the game to open it"
            )
        backup = pre_migration_backup(
            save_path, self._current_turn(save_path), current, suffix=self.suffix
        )
        log.info("Upgrading %s from %s to head (backup %s)", save_path.name, current, backup.name)
        self._run(save_path, "head")
        self._at_head.add(self._key(save_path))
        return backup
