"""Overview dashboard."""
from __future__ import annotations

from typing import Dict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QWidget

from core.context import AppContext
from core.network_monitor import AGGREGATE
from interface.base import Page
from utils.formatting import UNAVAILABLE, format_bytes, format_ms, format_percent, split_bytes, split_speed
from widgets import theme
from widgets.bandwidth_graph import Series, TimeSeriesGraph
from widgets.controls import Panel, ResponsiveGrid, SegmentedControl, label, page_header
from widgets.stat_card import StatCard
from widgets.status_indicator import StatusIndicator

WINDOWS = [("30s", 30), ("1m", 60), ("5m", 300), ("15m", 900), ("1h", 3600)]


def kv_grid(rows) -> tuple[QGridLayout, Dict[str, QLabel]]:
    grid = QGridLayout()
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(9)
    values: Dict[str, QLabel] = {}
    for r, (key, title) in enumerate(rows):
        grid.addWidget(label(title, "muted"), r, 0, Qt.AlignmentFlag.AlignTop)
        v = label("—", wrap=True, selectable=True)
        values[key] = v
        grid.addWidget(v, r, 1)
    grid.setColumnStretch(1, 1)
    return grid, values


class OverviewPage(Page):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, parent)
        _, head = page_header("Overview", "Live picture of this computer's network activity")
        self.content.addLayout(head)
        self.banner = label("", "bannerWarn", wrap=True)
        self.banner.hide()
        self.content.addWidget(self.banner)

        # status + health ---------------------------------------------------
        top = QHBoxLayout()
        top.setSpacing(14)
        status = Panel("Network status")
        grid, self.st = kv_grid([("conn", "Connectivity"), ("iface", "Active interface"),
                                 ("type", "Connection type"), ("ip", "Local IP address"),
                                 ("gw", "Default gateway"), ("dns", "DNS servers")])
        self.conn_ind = StatusIndicator("Checking…", "unknown")
        grid.addWidget(self.conn_ind, 0, 1)
        self.st["conn"].hide()
        status.body.addLayout(grid)
        health = Panel("Network health")
        hgrid, self.hl = kv_grid([("conn", "Connectivity"), ("lat", "Average latency"),
                                  ("loss", "Packet loss"), ("link", "Interface status")])
        self.health_ind = StatusIndicator("Checking…", "unknown")
        hgrid.addWidget(self.health_ind, 0, 1)
        self.hl["conn"].hide()
        health.body.addLayout(hgrid)
        health.body.addStretch(1)
        top.addWidget(status, 1)
        top.addWidget(health, 1)
        self.content.addLayout(top)

        # cards --------------------------------------------------------------
        self.cards = ResponsiveGrid(170)
        self.c_down = StatCard("Download", "download")
        self.c_up = StatCard("Upload", "upload")
        self.c_tdown = StatCard("Total downloaded")
        self.c_tup = StatCard("Total uploaded")
        self.c_pdown = StatCard("Peak download", "download")
        self.c_pup = StatCard("Peak upload", "upload")
        for c in (self.c_down, self.c_up, self.c_tdown, self.c_tup, self.c_pdown, self.c_pup):
            self.cards.add(c)
        self.content.addWidget(self.cards)

        # graph --------------------------------------------------------------
        gp = Panel("Live bandwidth")
        self.seg = SegmentedControl(WINDOWS)
        gp.add_header(self.seg)
        self.graph = TimeSeriesGraph("speed")
        self.graph.setMinimumHeight(240)
        self.graph.set_series([Series("Download", "download", ctx.history.down_pts),
                               Series("Upload", "upload", ctx.history.up_pts)])
        gp.add(self.graph, 1)
        self.content.addWidget(gp, 1)

        # observations -------------------------------------------------------
        op = Panel("Recent observations")
        self.obs_label = label("", wrap=True)
        op.add(self.obs_label)
        self.content.addWidget(op)

        self.seg.changed.connect(lambda v: ctx.set("monitoring.graph_seconds", v))
        ctx.sample.connect(self._on_sample)
        ctx.history_reset.connect(self._on_sample)
        ctx.net_info.connect(self._refresh_status)
        ctx.probe.connect(self._refresh_health)
        ctx.connectivity.connect(lambda _s: (self._refresh_status(), self._refresh_health()))
        ctx.interface_status.connect(lambda *_: self._refresh_health())
        ctx.observation.connect(lambda _o: self._refresh_obs())
        ctx.settings_changed.connect(self._on_setting)
        self._on_setting("*")
        self._refresh_status()
        self._refresh_health()
        self._refresh_obs()

    def _on_setting(self, key: str) -> None:
        if key in ("*", "monitoring.graph_seconds"):
            secs = int(self.ctx.get("monitoring.graph_seconds"))
            self.seg.set_value(secs)
            self.graph.set_window(secs)
        if key in ("*", "monitoring.interface"):
            self._on_sample()

    def refresh_theme(self) -> None:
        for c in (self.c_down, self.c_up, self.c_tdown, self.c_tup, self.c_pdown, self.c_pup):
            c.refresh_style()
        self.graph.refresh_theme()

    # ------------------------------------------------------------------
    def _on_sample(self, *_args) -> None:
        h = self.ctx.history
        if h.current_down is None:
            for c in (self.c_down, self.c_up):
                c.set_unavailable("Waiting for first sample")
            return
        n, u = split_speed(h.current_down)
        self.c_down.set_value(n, u, "current")
        n, u = split_speed(h.current_up)
        self.c_up.set_value(n, u, "current")
        scope = "this session" if self.ctx.scope() == AGGREGATE else f"{self.ctx.scope()} · this session"
        n, u = split_bytes(h.total_rx)
        self.c_tdown.set_value(n, u, scope)
        n, u = split_bytes(h.total_tx)
        self.c_tup.set_value(n, u, scope)
        n, u = split_speed(h.peak_down)
        self.c_pdown.set_value(n, u, "since monitoring began")
        n, u = split_speed(h.peak_up)
        self.c_pup.set_value(n, u, "since monitoring began")
        self.banner.setVisible(self.ctx.scope_missing)
        if self.ctx.scope_missing:
            self.banner.setText(f"The selected interface '{self.ctx.scope()}' is not present - showing the "
                                "combined total instead. Choose another interface on the Interfaces page.")

    def _refresh_status(self, *_args) -> None:
        info = self.ctx.net_info_data or {}
        online = self.ctx.online
        if online is True:
            self.conn_ind.set_state("ok", "Online")
        elif online is False:
            self.conn_ind.set_state("crit", "Offline - no internet reachability")
        else:
            self.conn_ind.set_state("unknown", "Checking…")
        self.st["iface"].setText(info.get("active") or "No active interface detected")
        self.st["type"].setText(info.get("kind") or "Unavailable")
        self.st["ip"].setText(info.get("local_ip") or "Unavailable")
        self.st["gw"].setText(info.get("gateway") or "Unavailable")
        dns = info.get("dns")
        self.st["dns"].setText(", ".join(dns) if dns else "Unavailable")

    def _refresh_health(self, *_args) -> None:
        online = self.ctx.online
        state, text = {True: ("ok", "Connected"), False: ("crit", "Disconnected"),
                       None: ("unknown", "Checking…")}[online]
        self.health_ind.set_state(state, text)
        pub = self.ctx.latency_stats["public"]
        self.hl["lat"].setText(f"{format_ms(pub.avg_ms)} avg · {format_ms(pub.last_ms)} last"
                               if pub.avg_ms is not None else ("No successful probe yet" if pub.sent else "Measuring…"))
        loss = pub.recent_loss_pct(5)
        self.hl["loss"].setText(f"{format_percent(loss)} (last {len(pub.window)} probes)" if loss is not None
                                else "Collecting data…")
        self.hl["link"].setText(self._link_text())
        if self.ctx.latency_stats["public"].icmp_blocked:
            self.hl["lat"].setToolTip("ICMP appears to be blocked; latency measured via TCP connect.")

    def _link_text(self) -> str:
        scope = self.ctx.scope()
        ifs = self.ctx.interface_list
        if not ifs:
            return "Detecting…"
        if scope == AGGREGATE:
            active = [i for i in ifs if i.is_up and i.kind not in ("Loopback",)]
            return f"{len(active)} adapter(s) up" if active else "No adapter is up"
        match = next((i for i in ifs if i.name == scope), None)
        if match is None:
            return f"'{scope}' not found"
        return f"'{scope}' is {'up' if match.is_up else 'DISCONNECTED'}"

    def _refresh_obs(self) -> None:
        items = list(self.ctx.observations)[-3:][::-1]
        if not items:
            self.obs_label.setText("Nothing unusual observed. PULSE compares live activity with a "
                                   "rolling baseline and lists anything notable here.")
            self.obs_label.setObjectName("muted")
        else:
            import time
            self.obs_label.setText("\n\n".join(
                f"{time.strftime('%H:%M:%S', time.localtime(o.ts))}  ·  {o.title}\n{o.message}" for o in items))
        self.obs_label.setStyleSheet("")

    def on_show(self) -> None:
        self._on_sample()
        self._refresh_health()
