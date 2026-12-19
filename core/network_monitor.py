"""Bandwidth measurement from OS network counters."""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, Iterable, List, Optional, Set, Tuple

import psutil
from PySide6.QtCore import Signal, Slot

from core.worker import PollingWorker
from utils.network_utils import classify_interface

AGGREGATE = "ALL"


@dataclass
class IfaceRate:
    down: float          # bytes/s received
    up: float            # bytes/s sent
    rx_delta: int
    tx_delta: int
    rx_total: int
    tx_total: int


@dataclass
class NetSample:
    ts: float
    dt: float
    rates: Dict[str, IfaceRate] = field(default_factory=dict)   # includes AGGREGATE

    def get(self, scope: str) -> Optional[IfaceRate]:
        return self.rates.get(scope)


def choose_aggregate(names: Iterable[str]) -> Set[str]:
    """Interfaces summed into the "ALL" figure.

    Loopback is never counted. Virtual adapters (Hyper-V, VPN, VM) are excluded
    when physical adapters exist, because their traffic is usually the same
    bytes counted a second time on the physical NIC.
    """
    names = list(names)
    kinds = {n: classify_interface(n) for n in names}
    physical = {n for n, k in kinds.items() if k not in ("Loopback", "Virtual")}
    return physical or {n for n, k in kinds.items() if k != "Loopback"}


class BandwidthCalculator:
    """Turns successive counter snapshots into rates. Pure logic, easy to test."""

    def __init__(self, max_gap: float = 10.0):
        self.max_gap = max_gap
        self._prev: Dict[str, Tuple[int, int]] = {}
        self._prev_ts: Optional[float] = None

    def reset(self) -> None:
        self._prev, self._prev_ts = {}, None

    def update(self, ts: float, counters: Dict[str, Tuple[int, int]],
               aggregate: Optional[Set[str]] = None) -> Optional[NetSample]:
        """``counters``: name -> (bytes_recv, bytes_sent)."""
        prev, prev_ts = self._prev, self._prev_ts
        self._prev, self._prev_ts = dict(counters), ts
        if prev_ts is None:
            return None
        dt = ts - prev_ts
        if dt <= 0 or dt > self.max_gap:         # clock jump or sleep/resume: skip the gap
            return None
        if aggregate is None:
            aggregate = choose_aggregate(counters)
        sample = NetSample(ts=ts, dt=dt)
        agg = [0, 0, 0, 0]
        for name, (rx, tx) in counters.items():
            if name not in prev:
                continue
            # A counter going backwards means a reset (adapter re-enabled): ignore that tick.
            drx = rx - prev[name][0] if rx >= prev[name][0] else 0
            dtx = tx - prev[name][1] if tx >= prev[name][1] else 0
            sample.rates[name] = IfaceRate(drx / dt, dtx / dt, drx, dtx, rx, tx)
            if name in aggregate:
                agg[0] += drx
                agg[1] += dtx
                agg[2] += rx
                agg[3] += tx
        sample.rates[AGGREGATE] = IfaceRate(agg[0] / dt, agg[1] / dt, agg[0], agg[1], agg[2], agg[3])
        return sample


class RateHistory:
    """Rolling per-second history shared by every graph, plus session statistics."""

    def __init__(self, max_seconds: int = 3600, interval: float = 1.0):
        self.configure(max_seconds, interval)
        self.clear()

    def configure(self, max_seconds: int, interval: float) -> None:
        size = int(max_seconds / max(interval, 0.2)) + 20
        old_d = list(getattr(self, "down_pts", []))
        old_u = list(getattr(self, "up_pts", []))
        self.down_pts: Deque[Tuple[float, float]] = deque(old_d, maxlen=size)
        self.up_pts: Deque[Tuple[float, float]] = deque(old_u, maxlen=size)

    def clear(self) -> None:
        self.down_pts.clear()
        self.up_pts.clear()
        self.start_ts: Optional[float] = None
        self.total_rx = 0
        self.total_tx = 0
        self.peak_down = 0.0
        self.peak_up = 0.0
        self.current_down: Optional[float] = None
        self.current_up: Optional[float] = None
        self.last_ts: Optional[float] = None

    def add(self, ts: float, dt: float, rate: IfaceRate) -> None:
        if self.start_ts is None:
            self.start_ts = ts - dt
        self.down_pts.append((ts, rate.down))
        self.up_pts.append((ts, rate.up))
        self.total_rx += rate.rx_delta
        self.total_tx += rate.tx_delta
        self.peak_down = max(self.peak_down, rate.down)
        self.peak_up = max(self.peak_up, rate.up)
        self.current_down, self.current_up = rate.down, rate.up
        self.last_ts = ts

    def session_seconds(self) -> float:
        return (self.last_ts - self.start_ts) if self.start_ts and self.last_ts else 0.0

    def window_stats(self, seconds: float) -> dict:
        """Peak / average for the last ``seconds`` of data."""
        if not self.last_ts:
            return dict(avg_down=None, avg_up=None, peak_down=None, peak_up=None)
        cutoff = self.last_ts - seconds
        d = [v for t, v in reversed(self.down_pts) if t >= cutoff]
        u = [v for t, v in reversed(self.up_pts) if t >= cutoff]
        if not d:
            return dict(avg_down=None, avg_up=None, peak_down=None, peak_up=None)
        return dict(avg_down=sum(d) / len(d), avg_up=sum(u) / len(u),
                    peak_down=max(d), peak_up=max(u))


class NetworkMonitor(PollingWorker):
    sample = Signal(object)                  # NetSample
    interface_status = Signal(str, bool)     # name, is_up

    def __init__(self, interval: float = 1.0):
        super().__init__(interval, "network")
        self.calc = BandwidthCalculator()
        self._status: Dict[str, bool] = {}

    def on_start(self) -> None:
        self.calc.reset()

    def set_paused(self, paused: bool) -> None:
        super().set_paused(paused)
        if paused:
            self.calc.reset()

    def tick(self) -> None:
        now = time.time()
        io = psutil.net_io_counters(pernic=True)
        counters = {n: (c.bytes_recv, c.bytes_sent) for n, c in io.items()}
        try:
            stats = psutil.net_if_stats()
        except OSError:
            stats = {}
        for name, st in stats.items():
            prev = self._status.get(name)
            if prev is not None and prev != st.isup:
                self.interface_status.emit(name, st.isup)
            self._status[name] = st.isup
        for gone in set(self._status) - set(stats):            # adapter removed (unplugged USB NIC)
            if self._status.pop(gone):
                self.interface_status.emit(gone, False)
        sample = self.calc.update(now, counters, choose_aggregate(counters))
        if sample:
            self.sample.emit(sample)
