"""Latency, packet-loss and connectivity measurement (rate-limited)."""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Tuple

from PySide6.QtCore import Signal, Slot

from core.worker import PollingWorker
from utils.network_utils import ProbeResult, is_valid_host, probe_host

MIN_INTERVAL = 2.0                  # seconds between probe rounds (rate limit)
FALLBACK_PUBLIC_HOST = "8.8.8.8"
FAIL_THRESHOLD = 3                  # consecutive failed rounds => connectivity lost
TARGETS = ("public", "gateway", "custom")
TARGET_LABELS = {"public": "Public endpoint", "gateway": "Default gateway", "custom": "Custom host"}


@dataclass
class ProbeEvent:
    ts: float
    target: str
    host: str
    ok: bool
    ms: Optional[float]
    method: str
    message: str
    icmp_blocked: bool = False


class LatencyStats:
    """Rolling and session statistics for one target."""

    def __init__(self, window: int = 100):
        self.window: Deque[Optional[float]] = deque(maxlen=window)
        self.sent = self.received = 0
        self.min_ms: Optional[float] = None
        self.max_ms: Optional[float] = None
        self._sum = 0.0
        self.last_ms: Optional[float] = None
        self.last_message = ""
        self.icmp_blocked = False
        self.consecutive_failures = 0
        self._prev_ms: Optional[float] = None
        self._jitter_sum = 0.0
        self._jitter_n = 0

    def record(self, ev: ProbeEvent) -> None:
        self.sent += 1
        self.window.append(ev.ms if ev.ok else None)
        self.last_message = ev.message
        self.icmp_blocked = ev.icmp_blocked
        if ev.ok and ev.ms is not None:
            self.received += 1
            self.last_ms = ev.ms
            self._sum += ev.ms
            self.min_ms = ev.ms if self.min_ms is None else min(self.min_ms, ev.ms)
            self.max_ms = ev.ms if self.max_ms is None else max(self.max_ms, ev.ms)
            if self._prev_ms is not None:
                self._jitter_sum += abs(ev.ms - self._prev_ms)
                self._jitter_n += 1
            self._prev_ms = ev.ms
            self.consecutive_failures = 0
        else:
            self.last_ms = None
            self._prev_ms = None
            self.consecutive_failures += 1

    @property
    def avg_ms(self) -> Optional[float]:
        return self._sum / self.received if self.received else None

    @property
    def jitter_ms(self) -> Optional[float]:
        return self._jitter_sum / self._jitter_n if self._jitter_n else None

    @property
    def session_loss_pct(self) -> Optional[float]:
        return 100.0 * (self.sent - self.received) / self.sent if self.sent else None

    def recent_loss_pct(self, min_samples: int = 5) -> Optional[float]:
        if len(self.window) < min_samples:
            return None
        return 100.0 * sum(1 for v in self.window if v is None) / len(self.window)

    def recent_avg_ms(self, last: int = 5) -> Optional[float]:
        vals = [v for v in list(self.window)[-last:] if v is not None]
        return sum(vals) / len(vals) if vals else None


class ConnectivityTracker:
    """Declares the connection lost after N consecutive failed rounds."""

    def __init__(self, threshold: int = FAIL_THRESHOLD):
        self.threshold = threshold
        self.state: Optional[bool] = None
        self._fails = 0

    def update(self, ok: bool) -> Optional[bool]:
        """Returns the new state if it changed (the first success reports True once)."""
        if ok:
            self._fails = 0
            if self.state is not True:
                self.state = True
                return True
            return None
        self._fails += 1
        if self._fails >= self.threshold and self.state is not False:
            self.state = False
            return False
        return None


class LatencyMonitor(PollingWorker):
    probe = Signal(object)              # ProbeEvent
    connectivity = Signal(object, float)  # bool, timestamp

    def __init__(self, interval: float = 3.0):
        super().__init__(max(interval, MIN_INTERVAL), "latency")
        self.hosts: Dict[str, str] = {"public": "1.1.1.1", "gateway": "", "custom": ""}
        self.enabled: Dict[str, bool] = {"public": True, "gateway": True, "custom": False}
        self.tracker = ConnectivityTracker()
        self._icmp_blocked: Dict[str, int] = {}     # host -> probes since last ICMP retry

    def set_interval(self, seconds: float) -> None:
        self._interval = max(MIN_INTERVAL, float(seconds))

    def configure_target(self, target: str, host: str, enabled: bool) -> None:
        if target in self.hosts:
            self.hosts[target] = host.strip()
            self.enabled[target] = enabled if target != "public" else True
            self._icmp_blocked.pop(self.hosts[target], None)

    def _probe(self, host: str) -> ProbeResult:
        # Hosts known to drop ICMP are probed over TCP, retrying ICMP every 20th time.
        skip = self._icmp_blocked.get(host)
        use_icmp = skip is None or skip >= 20
        res = probe_host(host, timeout=1.5, use_icmp=use_icmp)
        if res.icmp_blocked:
            self._icmp_blocked[host] = 0 if use_icmp else skip + 1
        elif res.ok and res.method == "icmp":
            self._icmp_blocked.pop(host, None)
        elif skip is not None:
            self._icmp_blocked[host] = skip + 1
        return res

    def tick(self) -> None:
        now = time.time()
        public_ok = False
        for target in TARGETS:
            host = self.hosts.get(target, "")
            if not self.enabled.get(target) or not host:
                continue
            res = self._probe(host)
            if target == "public":
                if not res.ok and host != FALLBACK_PUBLIC_HOST:
                    second = self._probe(FALLBACK_PUBLIC_HOST)       # avoid false outages
                    if second.ok:
                        res, host = second, FALLBACK_PUBLIC_HOST
                public_ok = res.ok
            self.probe.emit(ProbeEvent(now, target, host, res.ok, res.ms, res.method,
                                       res.message, res.icmp_blocked))
        if self.enabled.get("public") and self.hosts.get("public"):
            changed = self.tracker.update(public_ok)
            if changed is not None:
                self.connectivity.emit(changed, now)
