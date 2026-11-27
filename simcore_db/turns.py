"""One turn = one database transaction (TST ADR-0004; CLAUDE.md rule 4), and the save's write
lock (TST `tst/db/repository.py` and `saves.py` at `3da2f5b`, made generic).

`run_in_transaction` runs a game's whole persist step for a turn inside one SQLite
transaction: if anything raises, nothing of the turn is written and the save is exactly as it
was. `SaveLocks` hands out one write lock per save; a second writer gets `SaveBusyError`.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from simcore.kernel.errors import SimError
from simcore_db import backup

BUSY_MESSAGE = "this save is busy (a turn or an action is running); try again in a moment"


class SaveBusyError(SimError):
    code = "save_busy"


def run_in_transaction[T](maker: sessionmaker[Session], persist: Callable[[Session], T]) -> T:
    """Call `persist(session)` inside one transaction: committed if it returns, rolled back
    in full if it raises."""
    with maker() as session, session.begin():
        return persist(session)


class SaveLocks:
    """One non-reentrant write lock per save path, process-wide."""

    def __init__(self) -> None:
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def lock(self, path: Path) -> threading.Lock:
        key = str(path.resolve())
        with self._guard:
            found = self._locks.get(key)
            if found is None:
                found = self._locks[key] = threading.Lock()
            return found

    def is_busy(self, path: Path) -> bool:
        return self.lock(path).locked()

    @contextmanager
    def exclusive(self, path: Path) -> Iterator[None]:
        """Hold the save's write lock; SaveBusyError if anything else holds it. Waits for a
        periodic backup in progress first (TST M30)."""
        lock = self.lock(path)
        if not lock.acquire(blocking=False):
            raise SaveBusyError(BUSY_MESSAGE)
        try:
            backup.wait(path)
            yield
        finally:
            lock.release()
