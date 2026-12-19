"""AppContext: wires the background services, engines, storage and the UI together.

Workers emit signals from their own threads; this object receives them on the GUI
thread (queued connections), updates shared state, feeds the alert / intelligence
engines and the database buffers, and re-emits simplified signals for the pages.
"""
from __future__ import annotations

import logging
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from core.alert_engine import Alert, AlertEngine
from core.connection_monitor import ConnectionMonitor, ConnectionSnapshot
from core.interface_monitor import InterfaceInfo, InterfaceMonitor
from core.intelligence_engine import IntelligenceEngine, Observation
from core.latency_monitor import LatencyMonitor, LatencyStats, ProbeEvent, TARGETS
from core.network_monitor import AGGREGATE, NetSample, NetworkMonitor, RateHistory
from core.worker import ServiceThread
from storage.database import Database, DatabaseWriter
from storage.repository import LatencyBuffer, Repository, SampleBuffer
from storage.settings_store import SettingsStore
from utils.network_utils import classify_interface
from utils.windows_utils import app_data_dir

log = logging.getLogger("pulse.context")


class AppContext(QObject):
    sample = Signal(object)            # NetSample (all interfaces)
    history_reset = Signal()
    net_info = Signal(object)
    interfaces = Signal(object)
    connections = Signal(object)
    probe = Signal(object)
    connectivity = Signal(object)      # True / False / None
    interface_status = Signal(str, bool)
    alert = Signal(object)
    observation = Signal(object)
    settings_changed = Signal(str)
    paused_changed = Signal(bool)
    status_message = Signal(str)

    def __init__(self, settings: SettingsStore, db_path: Optional[str] = None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.paused = False
        self.window_visible = True
        self.storage_warning: Optional[str] = None

        # ---- storage
        self.db: Optional[Database] = None
        self.repo: Optional[Repository] = None
        self.writer: Optional[DatabaseWriter] = None
        self._open_database(db_path)

        # ---- shared live state
        self.history = RateHistory(3600, self.get("monitoring.interval"))
        self.latency_stats: Dict[str, LatencyStats] = {t: LatencyStats() for t in TARGETS}
        self.online: Optional[bool] = None
        self.net_info_data: Dict[str, Any] = {}
        self.interface_list: List[InterfaceInfo] = []
        self.interface_up: Dict[str, bool] = {}
        self.last_connections: Optional[ConnectionSnapshot] = None
        self.last_sample: Optional[NetSample] = None
        self.alert_history: Deque[Alert] = deque(maxlen=500)
        self.observations: Deque[Observation] = deque(maxlen=200)
        self.scope_missing = False
        self._sample_buf = SampleBuffer(10.0)
        self._lat_buf = LatencyBuffer(30.0)

        # ---- engines
        self.alerts = AlertEngine(self.get, self._on_alert)
        self.intel = IntelligenceEngine(self.get, self._on_observation, self.get("monitoring.interval"))
        self._load_recent_history()

        # ---- services
        self.net = NetworkMonitor(self.get("monitoring.interval"))
        self.conn = ConnectionMonitor()
        self.lat = LatencyMonitor(self.get("latency.interval"))
        self.ifaces = InterfaceMonitor()
        self.services = [ServiceThread(w) for w in (self.net, self.conn, self.lat, self.ifaces)]

        self.net.sample.connect(self._on_sample)
        self.net.interface_status.connect(self._on_interface_status)
        self.conn.snapshot.connect(self._on_connections)
        self.lat.probe.connect(self._on_probe)
        self.lat.connectivity.connect(self._on_connectivity)
        self.ifaces.interfaces.connect(self._on_interfaces)
        self.ifaces.net_info.connect(self._on_net_info)
        for w in (self.net, self.conn, self.lat, self.ifaces):
            w.error.connect(lambda msg: log.warning(msg))

        self._maintenance = QTimer(self)
        self._maintenance.setInterval(6 * 3600 * 1000)
        self._maintenance.timeout.connect(self._purge_old)
        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(60_000)
        self._flush_timer.timeout.connect(self._flush_buffers)

    # ------------------------------------------------------------------ settings
    def get(self, key: str) -> Any:
        return self.settings.get(key)

    def set(self, key: str, value: Any) -> None:
        if self.settings.get(key) == value:
            return
        self.settings.set(key, value)
        self._apply_setting(key)
        self.settings_changed.emit(key)

    def reset_settings(self) -> None:
        self.settings.reset()
        for key in ("monitoring.interval", "monitoring.interface", "latency.interval",
                    "latency.public_host", "intelligence.baseline_minutes"):
            self._apply_setting(key)
        self.settings_changed.emit("*")

    def _apply_setting(self, key: str) -> None:
        if key in ("monitoring.interval", "monitoring.background_mode"):
            self._apply_runtime()
            self.history.configure(3600, float(self.get("monitoring.interval")))
            self.intel.reconfigure(float(self.get("monitoring.interval")))
        elif key == "monitoring.interface":
            self.history.clear()
            self.scope_missing = False
            self.history_reset.emit()
        elif key.startswith("latency."):
            self.apply_latency_config()
        elif key == "intelligence.baseline_minutes":
            self.intel.reconfigure()

    def scope(self) -> str:
        return self.get("monitoring.interface") or AGGREGATE

    # ------------------------------------------------------------------ lifecycle
    def _open_database(self, override: Optional[str]) -> None:
        wanted = override or self.get("data.db_path") or str(app_data_dir() / "pulse.db")
        for candidate in (wanted, str(app_data_dir() / "pulse.db"), ":memory:"):
            try:
                self.db = Database(candidate)
                break
            except Exception as exc:
                log.warning("cannot open database %s: %s", candidate, exc)
                self.storage_warning = (f"Could not open the database at '{candidate}' ({exc}). "
                                        "History is "
                                        + ("kept in memory only." if candidate == ":memory:" else "using the default location."))
        self.repo = Repository(self.db)
        self.writer = DatabaseWriter()

    def _write(self, fn, *args) -> None:
        if self.writer and self.repo:
            self.writer.submit(lambda: fn(*args))

    def start(self) -> None:
        self.apply_latency_config()
        self.log_event("monitor_started", "info", "PULSE started monitoring")
        for s in self.services:
            s.start()
        self._maintenance.start()
        self._write(self.repo.purge, int(self.get("monitoring.retention_days")))

    def shutdown(self) -> None:
        """Stop every thread and flush all pending data. Safe to call twice."""
        if getattr(self, "_down", False):
            return
        self._down = True
        self._maintenance.stop()
        self._flush_timer.stop()
        for s in self.services:
            s.stop()
        self._flush_buffers()
        self.log_event("monitor_stopped", "info", "PULSE stopped monitoring")
        if self.writer:
            self.writer.stop()
        if self.db:
            self.db.close_all()

    # ------------------------------------------------------------------ control
    def set_paused(self, paused: bool) -> None:
        if paused == self.paused:
            return
        self.paused = paused
        self._apply_runtime()
        self.log_event("monitoring_paused" if paused else "monitoring_resumed", "info",
                       "Monitoring paused" if paused else "Monitoring resumed")
        self.paused_changed.emit(paused)

    def set_window_visible(self, visible: bool) -> None:
        self.window_visible = visible
        self.conn_fast(visible)
        self.iface_fast(visible)
        self._apply_runtime()

    def _apply_runtime(self) -> None:
        interval = float(self.get("monitoring.interval"))
        mode = self.get("monitoring.background_mode")
        paused = self.paused
        if not self.window_visible:
            if mode == "pause":
                paused = True
            elif mode == "reduced":
                interval = max(interval, 5.0)
        self.net.set_interval(interval)
        for w in (self.net, self.conn, self.lat, self.ifaces):
            w.set_paused(paused)

    def conn_fast(self, fast: bool) -> None:
        self.conn.set_fast(fast and self.window_visible)

    def iface_fast(self, fast: bool) -> None:
        self.ifaces.set_fast(fast and self.window_visible)

    def refresh_connections(self) -> None:
        self.conn.poll_now()

    def refresh_net_info(self) -> None:
        self.ifaces.refresh_info()

    def probe_now(self) -> None:
        self.lat.poll_now()

    def apply_latency_config(self) -> None:
        gw = (self.net_info_data or {}).get("gateway") or ""
        self.lat.configure_target("public", self.get("latency.public_host"), True)
        self.lat.configure_target("gateway", gw, bool(self.get("latency.gateway_enabled")))
        self.lat.configure_target("custom", self.get("latency.custom_host"),
                                  bool(self.get("latency.custom_enabled")))
        self.lat.set_interval(float(self.get("latency.interval")))

    # ------------------------------------------------------------------ events
    def log_event(self, kind: str, severity: str, message: str, data: Optional[dict] = None,
                  ts: Optional[float] = None) -> None:
        if self.repo:
            self._write(self.repo.insert_event, ts or time.time(), kind, severity, message, data)

    def _load_recent_history(self) -> None:
        try:
            for e in reversed(self.repo.query_events(kinds=["alert"], limit=200)):
                self.alert_history.append(Alert(e["ts"], (e["data"] or {}).get("key", ""),
                                                e["severity"], (e["data"] or {}).get("title", e["message"]),
                                                e["message"]))
            for e in reversed(self.repo.query_events(kinds=["observation"], limit=100)):
                self.observations.append(Observation(e["ts"], (e["data"] or {}).get("key", ""),
                                                     (e["data"] or {}).get("title", "Observation"), e["message"]))
        except Exception:
            log.exception("could not load recent alerts")

    def _on_alert(self, alert: Alert) -> None:
        self.alert_history.append(alert)
        self.log_event("alert", alert.severity, alert.message,
                       {"key": alert.key, "title": alert.title}, alert.ts)
        self.alert.emit(alert)

    def _on_observation(self, obs: Observation) -> None:
        self.observations.append(obs)
        self.log_event("observation", "info", obs.message, {"key": obs.kind, "title": obs.title}, obs.ts)
        self.observation.emit(obs)

    def clear_alert_history(self) -> None:
        self.alert_history.clear()
        self.observations.clear()

    # ------------------------------------------------------------------ slots
    def _on_sample(self, sample: NetSample) -> None:
        self.last_sample = sample
        scope = self.scope()
        rate = sample.get(scope)
        self.scope_missing = rate is None
        if rate is None:                                 # chosen adapter vanished
            rate = sample.get(AGGREGATE)
        self.history.add(sample.ts, sample.dt, rate)
        self.alerts.on_sample(sample.ts, rate.down, rate.up)
        self.intel.observe_bandwidth(sample.ts, rate.down, rate.up)
        rows = self._sample_buf.add(sample.ts, sample.dt, {
            n: (r.down, r.up, r.rx_delta, r.tx_delta, r.rx_total, r.tx_total)
            for n, r in sample.rates.items()})
        if rows:
            self._write(self.repo.insert_samples, rows)
        self.sample.emit(sample)

    def _on_interface_status(self, name: str, up: bool) -> None:
        self.interface_up[name] = up
        kind = classify_interface(name)
        ts = time.time()
        self.log_event("interface_up" if up else "interface_down", "info" if up else "warning",
                       f"Interface '{name}' {'connected' if up else 'disconnected'}", ts=ts)
        if kind not in ("Loopback", "Virtual"):
            self.alerts.on_interface_status(ts, name, up)
            self.intel.observe_interface(ts, name, up)
        self.interface_status.emit(name, up)
        self.refresh_net_info()

    def _on_probe(self, ev: ProbeEvent) -> None:
        stats = self.latency_stats[ev.target]
        stats.record(ev)
        rows = self._lat_buf.add(ev.ts, ev.target, ev.host, ev.ms if ev.ok else None)
        if rows:
            self._write(self.repo.insert_latency, rows)
        if ev.target == "public":
            self.alerts.on_latency(ev.ts, stats.recent_avg_ms(5))
            loss = stats.recent_loss_pct(10)
            self.alerts.on_packet_loss(ev.ts, loss)
            self.intel.observe_latency(ev.ts, ev.ms if ev.ok else None)
        self.probe.emit(ev)

    def _on_connectivity(self, online: bool, ts: float) -> None:
        previous = self.online
        self.online = online
        if previous is None and online:                  # first successful check at start-up
            self.connectivity.emit(online)
            return
        self.log_event("connectivity_restored" if online else "connectivity_lost",
                       "ok" if online else "critical",
                       "Internet connectivity restored" if online else "Internet connectivity lost", ts=ts)
        self.alerts.on_connectivity(ts, online)
        self.intel.observe_connectivity(ts, online)
        self.connectivity.emit(online)

    def _on_connections(self, snap: ConnectionSnapshot) -> None:
        self.last_connections = snap
        if not snap.error:
            count = len(snap.connections)
            self.alerts.on_connection_count(snap.ts, count)
            self.intel.observe_connections(snap.ts, count)
        self.connections.emit(snap)

    def _on_interfaces(self, items: List[InterfaceInfo]) -> None:
        self.interface_list = items
        for i in items:
            self.interface_up.setdefault(i.name, i.is_up)
        self.interfaces.emit(items)

    def _on_net_info(self, info: dict) -> None:
        gateway_changed = info.get("gateway") != self.net_info_data.get("gateway")
        self.net_info_data = info
        if gateway_changed:
            self.apply_latency_config()
        self.net_info.emit(info)

    # ------------------------------------------------------------------ housekeeping
    def _flush_buffers(self) -> None:
        if not self.repo:
            return
        rows = self._sample_buf.flush(time.time())
        if rows:
            self._write(self.repo.insert_samples, rows)
        lrows = self._lat_buf.flush(time.time())
        if lrows:
            self._write(self.repo.insert_latency, lrows)

    def _purge_old(self) -> None:
        self._write(self.repo.purge, int(self.get("monitoring.retention_days")))

    def clear_history(self) -> None:
        self._flush_buffers()
        self._write(self.repo.clear_all)

    # convenience for the pages
    def export_dir(self) -> Path:
        from utils.windows_utils import default_export_dir
        chosen = self.get("data.export_dir")
        path = Path(chosen) if chosen else default_export_dir()
        return path
