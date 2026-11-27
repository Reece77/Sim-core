"""Save backups with SQLite's online backup API (TST ADR-0004 section 5). From TST
`tst/db/backup.py` at `3da2f5b`; changed: the save file's suffix is a keyword every function
takes (TST's `.tst.sqlite`, PT's own), defaulting to `.sqlite`.

Layout: <save_dir>/backups/<slug>/<slug>.turn-<NNN>.sqlite for periodic backups, and
<slug>.turn-<NNN>.pre-migration-<rev>.sqlite before a migration. Only periodic backups are
pruned; pre-migration and manual backups are kept.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
from pathlib import Path

log = logging.getLogger(__name__)

SAVE_SUFFIX = ".sqlite"


def slug_of(save_path: Path, suffix: str = SAVE_SUFFIX) -> str:
    return save_path.name.removesuffix(suffix)


def backup_dir(save_path: Path, suffix: str = SAVE_SUFFIX) -> Path:
    return save_path.parent / "backups" / slug_of(save_path, suffix)


def _periodic_re(slug: str) -> re.Pattern[str]:
    # TST M50: a turn before turn 0 is negative ("turn--12")
    return re.compile(rf"^{re.escape(slug)}\.turn-(-\d{{2,}}|\d{{3,}})\.sqlite$")


def _copy(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".partial")
    source = sqlite3.connect(src)
    try:
        target = sqlite3.connect(tmp)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()
    tmp.replace(dst)
    return dst


# TST M30: a periodic backup copies the whole save, so it runs on its own thread after the
# month's commit, reading the committed month through its own connection (WAL: a consistent
# snapshot while the next month writes). Every reader of the backups folder, and every file
# operation on the save, waits for it first; the thread is not a daemon.
_RUNNING: dict[Path, threading.Thread] = {}
_RUNNING_LOCK = threading.Lock()


def wait(save_path: Path) -> None:
    """Return once the save's periodic backup in progress, if any, is written."""
    with _RUNNING_LOCK:
        running = _RUNNING.get(save_path.resolve())
    if running is not None and running is not threading.current_thread():
        running.join()


def periodic_backup_in_background(
    save_path: Path, turn: int, keep: int, *, suffix: str = SAVE_SUFFIX
) -> threading.Thread:
    """`periodic_backup` on its own thread (after the previous one ends); a failure is logged:
    the month is committed either way."""
    wait(save_path)
    key = save_path.resolve()

    def run() -> None:
        try:
            periodic_backup(save_path, turn, keep, suffix=suffix)
        except Exception:
            log.exception("Turn %d committed; its backup failed", turn)
        finally:
            with _RUNNING_LOCK:
                if _RUNNING.get(key) is thread:
                    del _RUNNING[key]

    thread = threading.Thread(target=run, name=f"backup-{slug_of(save_path, suffix)}-{turn}")
    with _RUNNING_LOCK:
        _RUNNING[key] = thread
    thread.start()
    return thread


def periodic_backups(save_path: Path, *, suffix: str = SAVE_SUFFIX) -> list[Path]:
    """Periodic backups for a save, oldest first."""
    wait(save_path)
    folder = backup_dir(save_path, suffix)
    if not folder.is_dir():
        return []
    pattern = _periodic_re(slug_of(save_path, suffix))
    found = [(int(m.group(1)), p) for p in folder.iterdir() if (m := pattern.match(p.name))]
    return [p for _, p in sorted(found)]


def periodic_backup(save_path: Path, turn: int, keep: int, *, suffix: str = SAVE_SUFFIX) -> Path:
    """Back up after a committed turn, then prune to the newest `keep` periodic backups."""
    slug = slug_of(save_path, suffix)
    dst = _copy(save_path, backup_dir(save_path, suffix) / f"{slug}.turn-{turn:03d}.sqlite")
    existing = periodic_backups(save_path, suffix=suffix)
    for old in existing[: max(len(existing) - keep, 0)]:
        old.unlink()
    return dst


def manual_backup(save_path: Path, turn: int, stamp: str, *, suffix: str = SAVE_SUFFIX) -> Path:
    """The player's Back up (TST M29): never pruned."""
    wait(save_path)
    slug = slug_of(save_path, suffix)
    name = f"{slug}.turn-{turn:03d}.manual-{stamp}.sqlite"
    return _copy(save_path, backup_dir(save_path, suffix) / name)


def pre_migration_backup(
    save_path: Path, turn: int, revision: str | None, *, suffix: str = SAVE_SUFFIX
) -> Path:
    wait(save_path)
    slug = slug_of(save_path, suffix)
    name = f"{slug}.turn-{turn:03d}.pre-migration-{revision or 'base'}.sqlite"
    return _copy(save_path, backup_dir(save_path, suffix) / name)
