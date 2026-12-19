"""SQLite access: per-thread connections plus a background writer queue.

The GUI never blocks on disk writes: producers call ``DatabaseWriter.submit``
and a single worker thread performs the inserts in batches.
"""
from __future__ import annotations

import logging
import queue
import sqlite3
import threading
from pathlib import Path
from typing import Callable, List, Optional

from storage.migrations import migrate

log = logging.getLogger("pulse.db")
MEMORY = ":memory:"


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._local = threading.local()
        self._lock = threading.Lock()
        self._conns: List[sqlite3.Connection] = []
        self._migrated = False
        self._uri = False
        if self.path == MEMORY:
            self.path = f"file:pulse_mem_{id(self)}?mode=memory&cache=shared"
            self._uri = True
            self._keepalive = self._open()          # keeps the shared in-memory DB alive
        else:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn  # open + migrate immediately so errors surface at start-up

    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15, check_same_thread=False, uri=self._uri)
        conn.row_factory = sqlite3.Row
        if not self._uri:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        with self._lock:
            self._conns.append(conn)
            if not self._migrated:
                migrate(conn)
                self._migrated = True
        return conn

    @property
    def conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._local.conn = self._open()
        return conn

    def file_size(self) -> int:
        try:
            return Path(self.path).stat().st_size if not self._uri else 0
        except OSError:
            return 0

    def close_all(self) -> None:
        with self._lock:
            for conn in self._conns:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            self._conns.clear()
        self._local = threading.local()


class DatabaseWriter:
    """Runs write jobs on one background thread (SQLite allows a single writer)."""

    def __init__(self) -> None:
        self._q: "queue.Queue[Optional[Callable[[], None]]]" = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="pulse-db-writer", daemon=True)
        self._thread.start()

    def submit(self, job: Callable[[], None]) -> None:
        self._q.put(job)

    def _run(self) -> None:
        while True:
            job = self._q.get()
            if job is None:
                self._q.task_done()
                return
            try:
                job()
            except Exception:
                log.exception("database write failed")
            finally:
                self._q.task_done()

    def stop(self, timeout: float = 5.0) -> None:
        self._q.put(None)
        self._thread.join(timeout)
