"""Small framework for background polling services.

Each service is a ``PollingWorker`` living on its own ``QThread``. Results travel
to the GUI exclusively through Qt signals (queued connections), so no locks are
needed and the GUI thread never blocks on I/O.
"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QMetaObject, QObject, Qt, QThread, QTimer, Signal, Slot

log = logging.getLogger("pulse.worker")


class PollingWorker(QObject):
    error = Signal(str)
    _kick = Signal()          # emitted from any thread; handled in the worker thread

    def __init__(self, interval: float = 1.0, name: str = "worker"):
        super().__init__()
        self._interval = max(0.2, float(interval))
        self._paused = False
        self._running = False
        self._timer: QTimer | None = None
        self._name = name
        self._kick.connect(self._kick_now)

    # --- to override ---
    def tick(self) -> None:           # pragma: no cover - abstract
        raise NotImplementedError

    def on_start(self) -> None:
        pass

    def on_stop(self) -> None:
        pass

    # --- lifecycle (executed in the worker thread) ---
    @Slot()
    def start(self) -> None:
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._run_tick)
        self._running = True
        self.on_start()
        self._timer.start(0)

    @Slot()
    def stop(self) -> None:
        self._running = False
        if self._timer:
            self._timer.stop()
            self._timer.setParent(None)
            self._timer = None
        self.on_stop()

    @Slot()
    def _run_tick(self) -> None:
        began = time.monotonic()
        if not self._paused and self._running:
            try:
                self.tick()
            except Exception as exc:               # a monitor must never kill the app
                log.exception("%s tick failed", self._name)
                self.error.emit(f"{self._name}: {exc}")
        if self._running and self._timer:
            remaining = self._interval - (time.monotonic() - began)
            self._timer.start(max(50, int(remaining * 1000)))

    # --- control (safe to call from any thread: only flags + a queued signal) ---
    def set_interval(self, seconds: float) -> None:
        self._interval = max(0.2, float(seconds))

    def set_paused(self, paused: bool) -> None:
        was = self._paused
        self._paused = bool(paused)
        if was and not paused:
            self._kick.emit()

    def poll_now(self) -> None:
        if not self._paused:
            self._kick.emit()

    @Slot()
    def _kick_now(self) -> None:
        if self._running and self._timer and not self._paused:
            self._timer.start(0)


class ServiceThread:
    """Owns the QThread for one worker."""

    def __init__(self, worker: PollingWorker):
        self.worker = worker
        self.thread = QThread()
        self.thread.setObjectName(f"pulse-{worker._name}")
        worker.moveToThread(self.thread)
        self.thread.started.connect(worker.start)

    def start(self) -> None:
        self.thread.start()

    def stop(self, timeout_ms: int = 5000) -> None:
        if self.thread.isRunning():
            QMetaObject.invokeMethod(self.worker, "stop", Qt.ConnectionType.BlockingQueuedConnection)
            self.thread.quit()
            self.thread.wait(timeout_ms)
