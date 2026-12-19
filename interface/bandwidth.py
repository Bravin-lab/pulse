"""Bandwidth monitor page."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton

from core.context import AppContext
from core.network_monitor import AGGREGATE
from interface.base import Page
from interface.overview import WINDOWS
from utils.formatting import UNAVAILABLE, format_bytes, format_speed, split_bytes, split_speed
from widgets.bandwidth_graph import Series, TimeSeriesGraph
from widgets.controls import Panel, ResponsiveGrid, SegmentedControl, label, page_header
from widgets.stat_card import StatCard


class BandwidthPage(Page):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, parent)
        _, head = page_header("Bandwidth", "Real-time download and upload rates")
        self.iface = QComboBox()
        self.iface.setMinimumWidth(190)
        self.pause_btn = QPushButton("Pause graph")
        self.pause_btn.setCheckable(True)
        head.addWidget(label("Interface", "muted"))
        head.addWidget(self.iface)
        head.addWidget(self.pause_btn)
        self.content.addLayout(head)
        self.note = label("", "muted")
        self.content.addWidget(self.note)

        gp = Panel("Bandwidth history")
        self.seg = SegmentedControl(WINDOWS)
        gp.add_header(self.seg)
        self.graph = TimeSeriesGraph("speed")
        self.graph.setMinimumHeight(300)
        self.graph.set_series([Series("Download", "download", ctx.history.down_pts),
                               Series("Upload", "upload", ctx.history.up_pts)])
        gp.add(self.graph, 1)
        self.content.addWidget(gp, 1)

        self.cards = ResponsiveGrid(200)
        self.k = {name: StatCard(title, acc) for name, title, acc in [
            ("cur_d", "Current download", "download"), ("cur_u", "Current upload", "upload"),
            ("peak_d", "Peak download", "download"), ("peak_u", "Peak upload", "upload"),
            ("avg_d", "Average download", "download"), ("avg_u", "Average upload", "upload"),
            ("tot_d", "Total downloaded", None), ("tot_u", "Total uploaded", None),
            ("ratio", "Download / upload ratio", None)]}
        for c in self.k.values():
            self.cards.add(c)
        self.content.addWidget(self.cards)

        self.iface.activated.connect(self._iface_chosen)
        self.pause_btn.toggled.connect(self._toggle_pause)
        self.seg.changed.connect(lambda v: ctx.set("monitoring.graph_seconds", v))
        ctx.sample.connect(self._update_stats)
        ctx.interfaces.connect(self._fill_interfaces)
        ctx.settings_changed.connect(self._on_setting)
        self._fill_interfaces(ctx.interface_list)
        self._on_setting("*")

    def _on_setting(self, key: str) -> None:
        if key in ("*", "monitoring.graph_seconds"):
            secs = int(self.ctx.get("monitoring.graph_seconds"))
            self.seg.set_value(secs)
            self.graph.set_window(secs)
            self._update_stats()
        if key in ("*", "monitoring.interface"):
            self._fill_interfaces(self.ctx.interface_list)

    def _fill_interfaces(self, items) -> None:
        current = self.ctx.scope()
        self.iface.blockSignals(True)
        self.iface.clear()
        self.iface.addItem("All interfaces (combined)", AGGREGATE)
        names = [i.name for i in items if i.kind != "Loopback"]
        if current != AGGREGATE and current not in names:
            names.append(current)
        for n in names:
            self.iface.addItem(n, n)
        self.iface.setCurrentIndex(max(0, self.iface.findData(current)))
        self.iface.blockSignals(False)

    def _iface_chosen(self, _i: int) -> None:
        self.ctx.set("monitoring.interface", self.iface.currentData())

    def _toggle_pause(self, paused: bool) -> None:
        self.graph.set_paused(paused)
        self.pause_btn.setText("Resume graph" if paused else "Pause graph")
        self.note.setText("Graph paused - data collection continues in the background." if paused else "")

    def _update_stats(self, *_a) -> None:
        h = self.ctx.history
        if h.current_down is None:
            for c in self.k.values():
                c.set_unavailable("Waiting for data")
            return
        win = self.ctx.get("monitoring.graph_seconds")
        ws = h.window_stats(win)
        label_w = self.seg.group.checkedButton().text() if self.seg.group.checkedButton() else "window"
        n, u = split_speed(h.current_down); self.k["cur_d"].set_value(n, u, "now")
        n, u = split_speed(h.current_up); self.k["cur_u"].set_value(n, u, "now")
        n, u = split_speed(ws["peak_down"]); self.k["peak_d"].set_value(n, u, f"last {label_w}")
        n, u = split_speed(ws["peak_up"]); self.k["peak_u"].set_value(n, u, f"last {label_w}")
        n, u = split_speed(ws["avg_down"]); self.k["avg_d"].set_value(n, u, f"last {label_w}")
        n, u = split_speed(ws["avg_up"]); self.k["avg_u"].set_value(n, u, f"last {label_w}")
        n, u = split_bytes(h.total_rx); self.k["tot_d"].set_value(n, u, "this session")
        n, u = split_bytes(h.total_tx); self.k["tot_u"].set_value(n, u, "this session")
        if h.total_tx > 0:
            self.k["ratio"].set_value(f"{h.total_rx / h.total_tx:.2f}", ":1", "downloaded per uploaded byte")
        elif h.total_rx > 0:
            self.k["ratio"].set_value("∞", "", "nothing uploaded yet")
        else:
            self.k["ratio"].set_unavailable("No traffic yet")
