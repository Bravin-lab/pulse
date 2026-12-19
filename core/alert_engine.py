"""Threshold alerts. Pure Python (no Qt): feed it measurements, receive Alert objects.

Alerts only *notify*. PULSE never blocks traffic or touches firewall settings.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from utils.formatting import format_ms, format_percent, format_speed

MB = 1024 * 1024


@dataclass
class Alert:
    ts: float
    key: str
    severity: str        # info | ok | warning | critical
    title: str
    message: str


@dataclass(frozen=True)
class AlertRule:
    key: str
    label: str
    description: str
    toggle_key: str
    threshold_key: Optional[str] = None
    unit: str = ""
    minimum: float = 0
    maximum: float = 1e6
    step: float = 1
    decimals: int = 0


RULES = [
    AlertRule("connectivity_lost", "Internet connectivity lost",
              "Public endpoint unreachable for several consecutive checks.",
              "alerts.connectivity_lost.enabled"),
    AlertRule("connectivity_restored", "Internet connectivity restored",
              "Connectivity returns after an outage.", "alerts.connectivity_restored.enabled"),
    AlertRule("interface_down", "Network interface disconnected",
              "A physical adapter that was up goes down.", "alerts.interface_down.enabled"),
    AlertRule("download", "Download bandwidth exceeds threshold",
              "Sustained download rate above the limit.", "alerts.download.enabled",
              "alerts.download.threshold", "MB/s", 0.1, 10000, 1, 1),
    AlertRule("upload", "Upload bandwidth exceeds threshold",
              "Sustained upload rate above the limit.", "alerts.upload.enabled",
              "alerts.upload.threshold", "MB/s", 0.1, 10000, 1, 1),
    AlertRule("latency", "Latency exceeds threshold",
              "Average of the last 5 public-endpoint probes.", "alerts.latency.enabled",
              "alerts.latency.threshold", "ms", 5, 10000, 10, 0),
    AlertRule("packet_loss", "Packet loss exceeds threshold",
              "Loss over the last 100 probes (needs at least 10).", "alerts.packet_loss.enabled",
              "alerts.packet_loss.threshold", "%", 0.5, 100, 1, 1),
    AlertRule("connection_count", "Unusual connection count",
              "Number of open TCP/UDP endpoints above the limit.", "alerts.connection_count.enabled",
              "alerts.connection_count.threshold", "connections", 10, 1000000, 100, 0),
]
RULES_BY_KEY = {r.key: r for r in RULES}


class AlertEngine:
    """Edge-triggered alerts with sustain time, hysteresis and cooldown."""

    def __init__(self, get_setting: Callable[[str], Any], emit: Callable[[Alert], None]):
        self._get = get_setting
        self._emit = emit
        self._active: Dict[str, bool] = {}
        self._breach_since: Dict[str, Optional[float]] = {}
        self._last_fire: Dict[str, float] = {}

    # --- helpers
    def _enabled(self, key: str) -> bool:
        return bool(self._get(RULES_BY_KEY[key].toggle_key))

    def _fire(self, ts: float, key: str, severity: str, title: str, message: str) -> None:
        if self._enabled(key):
            self._emit(Alert(ts, key, severity, title, message))

    def _threshold_check(self, ts: float, key: str, value: Optional[float], threshold: float,
                         sustain: float, severity: str, title: str, message: str) -> None:
        """Fire once when value stays above threshold for ``sustain`` s; re-arm below 90 %."""
        cooldown = float(self._get("alerts.cooldown_seconds"))
        if value is None:
            return
        if value > threshold:
            since = self._breach_since.get(key)
            if since is None:
                self._breach_since[key] = since = ts
            if (not self._active.get(key) and ts - since >= sustain
                    and ts - self._last_fire.get(key, -1e12) >= cooldown):
                self._active[key] = True
                self._last_fire[key] = ts
                self._fire(ts, key, severity, title, message)
        else:
            self._breach_since[key] = None
            if value <= threshold * 0.9:
                self._active[key] = False

    # --- inputs
    def on_sample(self, ts: float, down_bps: float, up_bps: float) -> None:
        sustain = float(self._get("alerts.sustain_seconds"))
        for key, value in (("download", down_bps), ("upload", up_bps)):
            limit = float(self._get(RULES_BY_KEY[key].threshold_key)) * MB
            word = "Download" if key == "download" else "Upload"
            self._threshold_check(ts, key, value, limit, sustain, "warning",
                                  f"High {word.lower()} rate",
                                  f"{word} has stayed at {format_speed(value)} "
                                  f"(limit {format_speed(limit)}) for {sustain:.0f}s.")

    def on_latency(self, ts: float, avg_ms: Optional[float]) -> None:
        limit = float(self._get("alerts.latency.threshold"))
        self._threshold_check(ts, "latency", avg_ms, limit, 0, "warning", "High latency",
                              f"Average latency is {format_ms(avg_ms)} (limit {limit:.0f} ms).")

    def on_packet_loss(self, ts: float, loss_pct: Optional[float]) -> None:
        limit = float(self._get("alerts.packet_loss.threshold"))
        self._threshold_check(ts, "packet_loss", loss_pct, limit, 0, "warning", "Packet loss detected",
                              f"Packet loss is {format_percent(loss_pct)} (limit {limit:.1f}%).")

    def on_connection_count(self, ts: float, count: int) -> None:
        limit = float(self._get("alerts.connection_count.threshold"))
        self._threshold_check(ts, "connection_count", float(count), limit, 0, "warning",
                              "High connection count",
                              f"{count} open connections (limit {limit:.0f}). "
                              "This may be normal; review the Connections page if unexpected.")

    def on_connectivity(self, ts: float, online: bool) -> None:
        if online:
            self._fire(ts, "connectivity_restored", "ok", "Connectivity restored",
                       "Internet connectivity is back.")
        else:
            self._fire(ts, "connectivity_lost", "critical", "Connectivity lost",
                       "The public endpoint is no longer reachable.")

    def on_interface_status(self, ts: float, name: str, up: bool) -> None:
        if up:
            self._fire(ts, "interface_down", "info", "Interface reconnected", f"'{name}' is up again.")
        else:
            self._fire(ts, "interface_down", "critical", "Interface disconnected",
                       f"'{name}' is no longer connected.")
