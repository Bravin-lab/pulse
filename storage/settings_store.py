"""Local JSON settings with defaults (no Qt dependency)."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict

DEFAULTS: Dict[str, Any] = {
    # general
    "general.theme": "dark",
    "general.start_with_windows": False,
    "general.start_minimized": False,
    "general.minimize_to_tray": True,
    "general.close_to_tray": False,
    "general.notify_in_app": True,
    "general.notify_system": True,
    "general.default_page": "Overview",
    # monitoring
    "monitoring.interval": 1.0,
    "monitoring.interface": "ALL",
    "monitoring.graph_seconds": 60,
    "monitoring.retention_days": 30,
    "monitoring.background_mode": "full",      # full | reduced | pause
    # latency
    "latency.interval": 3.0,
    "latency.public_host": "1.1.1.1",
    "latency.gateway_enabled": True,
    "latency.custom_enabled": False,
    "latency.custom_host": "",
    # alerts
    "alerts.sustain_seconds": 5,
    "alerts.cooldown_seconds": 60,
    "alerts.connectivity_lost.enabled": True,
    "alerts.connectivity_restored.enabled": True,
    "alerts.interface_down.enabled": True,
    "alerts.download.enabled": True,
    "alerts.download.threshold": 50.0,         # MB/s
    "alerts.upload.enabled": True,
    "alerts.upload.threshold": 20.0,           # MB/s
    "alerts.latency.enabled": True,
    "alerts.latency.threshold": 150.0,         # ms
    "alerts.packet_loss.enabled": True,
    "alerts.packet_loss.threshold": 5.0,       # %
    "alerts.connection_count.enabled": True,
    "alerts.connection_count.threshold": 2000,
    # intelligence
    "intelligence.enabled": True,
    "intelligence.sensitivity": "medium",      # low | medium | high
    "intelligence.baseline_minutes": 5,
    # data
    "data.db_path": "",
    "data.export_dir": "",
}


class SettingsStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.values: Dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, value in raw.items():
                    default = DEFAULTS.get(key)
                    if key not in DEFAULTS:
                        continue
                    if isinstance(default, bool):
                        valid = isinstance(value, bool)
                    elif isinstance(default, (int, float)):
                        valid = isinstance(value, (int, float)) and not isinstance(value, bool)
                    else:
                        valid = isinstance(value, type(default))
                    if valid:
                        self.values[key] = value
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.values, fh, indent=2, sort_keys=True)
            os.replace(tmp, self.path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def get(self, key: str) -> Any:
        return self.values.get(key, DEFAULTS.get(key))

    def set(self, key: str, value: Any) -> None:
        self.values[key] = value
        self.save()

    def reset(self) -> None:
        self.values = dict(DEFAULTS)
        self.save()
