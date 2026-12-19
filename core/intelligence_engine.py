"""Lightweight statistical observations.

Findings are *observations that may deserve a look* - never verdicts. A spike or a
jump in connections is frequently legitimate (updates, backups, video calls), so the
wording deliberately avoids calling anything an attack.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Deque, Dict, Optional

from utils.formatting import format_ms, format_speed

SENSITIVITY_SIGMA = {"low": 5.0, "medium": 4.0, "high": 3.0}
DISCLAIMER = "This is a statistical observation, not a confirmed problem - investigate if unexpected."


@dataclass
class Observation:
    ts: float
    kind: str
    title: str
    message: str
    severity: str = "observation"


class RollingBaseline:
    """Mean / standard deviation over the last N values (O(1) updates)."""

    def __init__(self, size: int):
        self.size = max(10, size)
        self.values: Deque[float] = deque()
        self._sum = 0.0
        self._sumsq = 0.0

    def resize(self, size: int) -> None:
        self.size = max(10, size)
        while len(self.values) > self.size:
            self._pop()

    def _pop(self) -> None:
        v = self.values.popleft()
        self._sum -= v
        self._sumsq -= v * v

    def add(self, v: float) -> None:
        self.values.append(v)
        self._sum += v
        self._sumsq += v * v
        if len(self.values) > self.size:
            self._pop()

    @property
    def n(self) -> int:
        return len(self.values)

    @property
    def mean(self) -> float:
        return self._sum / self.n if self.n else 0.0

    @property
    def std(self) -> float:
        if self.n < 2:
            return 0.0
        var = max(0.0, self._sumsq / self.n - self.mean ** 2)
        return math.sqrt(var)

    def zscore(self, v: float, min_std: float) -> float:
        return (v - self.mean) / max(self.std, min_std)


class IntelligenceEngine:
    def __init__(self, get_setting: Callable[[str], Any], emit: Callable[[Observation], None],
                 sample_interval: float = 1.0):
        self._get = get_setting
        self._emit = emit
        self._last: Dict[str, float] = {}
        self._loss_events: Deque[float] = deque()
        self._flaps: Dict[str, Deque[float]] = {}
        self._interval = sample_interval
        self.bw_down = RollingBaseline(300)
        self.bw_up = RollingBaseline(300)
        self.conn = RollingBaseline(60)
        self.lat = RollingBaseline(120)
        self.reconfigure(sample_interval)

    def reconfigure(self, sample_interval: Optional[float] = None) -> None:
        if sample_interval:
            self._interval = sample_interval
        seconds = float(self._get("intelligence.baseline_minutes")) * 60
        self.bw_down.resize(int(seconds / self._interval))
        self.bw_up.resize(int(seconds / self._interval))
        self.conn.resize(int(seconds / 10))          # connection count sampled ~every 10 s
        self.lat.resize(int(seconds / 3))            # latency probed ~every 3 s

    # --- plumbing
    def _sigma(self) -> float:
        return SENSITIVITY_SIGMA.get(self._get("intelligence.sensitivity"), 4.0)

    def _enabled(self) -> bool:
        return bool(self._get("intelligence.enabled"))

    def _fire(self, ts: float, kind: str, title: str, message: str, cooldown: float = 120.0) -> None:
        if ts - self._last.get(kind, -1e12) < cooldown:
            return
        self._last[kind] = ts
        self._emit(Observation(ts, kind, title, f"{message} {DISCLAIMER}"))

    # --- detectors
    def observe_bandwidth(self, ts: float, down: float, up: float) -> None:
        if not self._enabled():
            return
        k = self._sigma()
        for label, base, value in (("Download", self.bw_down, down), ("Upload", self.bw_up, up)):
            if base.n >= 60 and value > 1024 * 1024 and value > base.mean * 3:
                z = base.zscore(value, min_std=64 * 1024)
                if z >= k:
                    self._fire(ts, f"bw_{label.lower()}", f"{label} spike",
                               f"{label} rate reached {format_speed(value)}, {z:.1f} standard deviations "
                               f"above the recent average of {format_speed(base.mean)}.")
            base.add(value)

    def observe_connections(self, ts: float, count: int) -> None:
        if not self._enabled():
            return
        b = self.conn
        if b.n >= 12 and count - b.mean >= 50 and count > b.mean * 1.5:
            z = b.zscore(count, min_std=5.0)
            if z >= self._sigma():
                self._fire(ts, "conn_jump", "Unusual increase in connections",
                           f"{count} open connections versus a recent average of {b.mean:.0f} ({z:.1f}σ).")
        b.add(count)

    def observe_latency(self, ts: float, ms: Optional[float]) -> None:
        if not self._enabled() or ms is None:
            return
        b = self.lat
        if b.n >= 20 and ms > b.mean + 30:
            z = b.zscore(ms, min_std=3.0)
            if z >= self._sigma():
                self._fire(ts, "latency_jump", "Significant latency fluctuation",
                           f"Latency of {format_ms(ms)} is {z:.1f}σ above the recent average of "
                           f"{format_ms(b.mean)}.")
        b.add(ms)

    def observe_connectivity(self, ts: float, online: bool) -> None:
        if not self._enabled() or online:
            return
        self._loss_events.append(ts)
        while self._loss_events and ts - self._loss_events[0] > 1800:
            self._loss_events.popleft()
        if len(self._loss_events) >= 3:
            self._fire(ts, "repeat_outage", "Repeated connectivity failures",
                       f"Connectivity was lost {len(self._loss_events)} times in the last 30 minutes.",
                       cooldown=900)

    def observe_interface(self, ts: float, name: str, up: bool) -> None:
        if not self._enabled() or up:
            return
        q = self._flaps.setdefault(name, deque())
        q.append(ts)
        while q and ts - q[0] > 600:
            q.popleft()
        if len(q) >= 3:
            self._fire(ts, f"flap_{name}", "Interface instability",
                       f"'{name}' went down {len(q)} times in 10 minutes.", cooldown=600)
        else:
            self._fire(ts, f"iface_{name}", "Interface interruption",
                       f"'{name}' lost its link. If this was not expected (cable, Wi-Fi roaming, "
                       "driver reset), it may be worth checking.", cooldown=60)
