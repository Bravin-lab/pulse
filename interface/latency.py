"""Latency laboratory."""
from __future__ import annotations

import time
from typing import Dict

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLineEdit, QPushButton

from core.context import AppContext
from core.latency_monitor import MIN_INTERVAL, TARGET_LABELS, TARGETS, ProbeEvent
from interface.base import Page
from utils.formatting import format_clock, format_ms, format_percent
from utils.network_utils import is_valid_host
from widgets import theme
from widgets.bandwidth_graph import Series, TimeSeriesGraph
from widgets.controls import Panel, SegmentedControl, label, page_header
from widgets.data_table import Column, DataTable

COLORS = {"public": "accent", "gateway": "accent2", "custom": "ok"}
WINDOWS = [("5m", 300), ("15m", 900), ("1h", 3600)]


class LatencyPage(Page):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, parent)
        _, head = page_header("Latency", "Round-trip time, packet loss and interruptions")
        self.probe_btn = QPushButton("Probe now")
        head.addWidget(self.probe_btn)
        self.content.addLayout(head)

        # configuration ------------------------------------------------------
        cfg = Panel("Targets")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self.public_host = QLineEdit(); self.public_host.setPlaceholderText("1.1.1.1")
        self.gw_check = QCheckBox("Default gateway")
        self.gw_host = label("Detecting…", "muted")
        self.custom_check = QCheckBox("Custom host")
        self.custom_host = QLineEdit(); self.custom_host.setPlaceholderText("example.com or 192.168.1.10")
        self.interval = QDoubleSpinBox()
        self.interval.setRange(MIN_INTERVAL, 60); self.interval.setSingleStep(1); self.interval.setSuffix(" s")
        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setObjectName("primary")
        self.form_msg = label("", "muted")
        always = QCheckBox("Public connectivity endpoint")
        always.setChecked(True); always.setEnabled(False)
        always.setToolTip("Always on - used to decide whether the internet is reachable.")
        grid.addWidget(always, 0, 0); grid.addWidget(self.public_host, 0, 1)
        grid.addWidget(self.gw_check, 1, 0); grid.addWidget(self.gw_host, 1, 1)
        grid.addWidget(self.custom_check, 2, 0); grid.addWidget(self.custom_host, 2, 1)
        grid.addWidget(label("Probe interval", "muted"), 0, 2); grid.addWidget(self.interval, 0, 3)
        grid.addWidget(self.apply_btn, 2, 3)
        grid.setColumnStretch(1, 1)
        cfg.body.addLayout(grid)
        cfg.add(label(f"One small probe per target every {MIN_INTERVAL:.0f}+ seconds (rate-limited to protect remote hosts). "
                      "ICMP is tried first, with a TCP fallback when a host ignores ping.", "muted", wrap=True))
        cfg.add(self.form_msg)
        self.content.addWidget(cfg)

        # graph --------------------------------------------------------------
        gp = Panel("Latency history")
        self.seg = SegmentedControl(WINDOWS)
        self.seg.set_value(300)
        gp.add_header(self.seg)
        self.graph = TimeSeriesGraph("ms")
        self.graph.setMinimumHeight(240)
        self.graph.empty_text = "Waiting for the first probe…"
        self.points: Dict[str, list] = {t: [] for t in TARGETS}
        self._rebuild_series()
        gp.add(self.graph, 1)
        self.graph.set_window(300)
        self.content.addWidget(gp, 1)

        # stats table --------------------------------------------------------
        ms = lambda v: format_ms(v)
        cols = [Column("Target", width=140), Column("Host", width=150), Column("Last", numeric=True, fmt=ms, width=80),
                Column("Average", numeric=True, fmt=ms, width=80), Column("Min", numeric=True, fmt=ms, width=80),
                Column("Max", numeric=True, fmt=ms, width=80), Column("Jitter", numeric=True, fmt=ms, width=80),
                Column("Loss", numeric=True, fmt=lambda v: format_percent(v), width=70),
                Column("Sent / received", width=110), Column("Status", width=200)]
        self.stats_table = DataTable(cols, key=lambda r: r[0])
        self.stats_table.setMinimumHeight(140)
        self.stats_table.setMaximumHeight(160)
        self.content.addWidget(self.stats_table)

        # feedback + interruptions -------------------------------------------
        fp = Panel("Diagnostics")
        self.feedback = label("Waiting for probe results…", wrap=True, selectable=True)
        fp.add(self.feedback)
        self.content.addWidget(fp)
        ip = Panel("Connectivity interruptions")
        self.interruptions = label("None recorded in this session.", "muted", wrap=True)
        ip.add(self.interruptions)
        self.content.addWidget(ip)

        self.apply_btn.clicked.connect(self._apply)
        self.probe_btn.clicked.connect(ctx.probe_now)
        self.seg.changed.connect(self.graph.set_window)
        ctx.probe.connect(self._on_probe)
        ctx.connectivity.connect(lambda _s: QTimer.singleShot(1500, self._refresh_interruptions))
        ctx.net_info.connect(self._on_net_info)
        ctx.settings_changed.connect(lambda _k: self._load())
        self._outages: list = []
        self._load()
        self._on_net_info(ctx.net_info_data)

    def _load(self) -> None:
        c = self.ctx
        self.public_host.setText(c.get("latency.public_host"))
        self.gw_check.setChecked(c.get("latency.gateway_enabled"))
        self.custom_check.setChecked(c.get("latency.custom_enabled"))
        self.custom_host.setText(c.get("latency.custom_host"))
        self.interval.setValue(float(c.get("latency.interval")))

    def _on_net_info(self, info) -> None:
        gw = (info or {}).get("gateway")
        self.gw_host.setText(gw if gw else "Not detected (no default gateway)")

    def _apply(self) -> None:
        pub = self.public_host.text().strip() or "1.1.1.1"
        custom = self.custom_host.text().strip()
        if not is_valid_host(pub):
            self.form_msg.setText(f"'{pub}' is not a valid host name or IP address.")
            return
        if self.custom_check.isChecked() and not is_valid_host(custom):
            self.form_msg.setText("Enter a valid host name or IP address for the custom host.")
            return
        c = self.ctx
        c.set("latency.public_host", pub)
        c.set("latency.gateway_enabled", self.gw_check.isChecked())
        c.set("latency.custom_enabled", self.custom_check.isChecked())
        c.set("latency.custom_host", custom)
        c.set("latency.interval", float(self.interval.value()))
        self.form_msg.setText("Applied.")
        c.apply_latency_config()
        c.probe_now()

    def _rebuild_series(self) -> None:
        self.graph.set_series([Series(TARGET_LABELS[t], COLORS[t], self.points[t], fill=(t == "public"),
                                      mark_gaps=True) for t in TARGETS if self.points[t] or t == "public"])

    def _on_probe(self, ev: ProbeEvent) -> None:
        pts = self.points[ev.target]
        first = not pts
        pts.append((ev.ts, ev.ms if ev.ok else None))
        cutoff = ev.ts - 3700
        while pts and pts[0][0] < cutoff:
            pts.pop(0)
        if first:
            self._rebuild_series()
        self._refresh_table()
        self._refresh_feedback()

    def _refresh_table(self) -> None:
        rows = []
        for t in TARGETS:
            s = self.ctx.latency_stats[t]
            if not s.sent:
                continue
            host = {"public": self.ctx.get("latency.public_host"),
                    "gateway": (self.ctx.net_info_data or {}).get("gateway") or "",
                    "custom": self.ctx.get("latency.custom_host")}[t]
            status = ("Online" if s.consecutive_failures == 0 else f"No reply ×{s.consecutive_failures}")
            if s.icmp_blocked and s.consecutive_failures == 0:
                status = "Online (ICMP blocked, TCP)"
            rows.append((TARGET_LABELS[t], host, s.last_ms, s.avg_ms, s.min_ms, s.max_ms, s.jitter_ms,
                         s.session_loss_pct, f"{s.sent} / {s.received}", status))
        self.stats_table.set_rows(rows)

    def _refresh_feedback(self) -> None:
        lines = []
        for t in TARGETS:
            s = self.ctx.latency_stats[t]
            if s.sent:
                lines.append(f"<b>{TARGET_LABELS[t]}</b> - {s.last_message}")
        self.feedback.setText("<br>".join(lines) or "Waiting for probe results…")

    def _refresh_interruptions(self) -> None:
        # Rebuilt from persisted events so it also shows earlier outages.
        events = self.ctx.repo.query_events(time.time() - 86400, kinds=["connectivity_lost", "connectivity_restored"],
                                            limit=12) if self.ctx.repo else []
        if not events:
            return
        self.interruptions.setText("\n".join(
            f"{format_clock(e['ts'], True)}   {'Lost' if e['kind'] == 'connectivity_lost' else 'Restored'}"
            for e in events))

    def on_show(self) -> None:
        self._refresh_interruptions()
        self._refresh_table()
