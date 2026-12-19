"""Network interface explorer."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QSplitter

from core.context import AppContext
from core.interface_monitor import InterfaceInfo
from core.network_monitor import AGGREGATE
from interface.base import Page
from utils.formatting import format_bytes, format_speed
from widgets import theme
from widgets.controls import Panel, label, page_header
from widgets.data_table import Column, DataTable


def _status_color(v):
    return theme.C["ok"] if v == "Connected" else theme.C["crit"]


class InterfacesPage(Page):
    scrollable = False

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, parent)
        _, head = page_header("Interfaces", "Ethernet, Wi-Fi, virtual and loopback adapters")
        self.monitor_btn = QPushButton("Monitor selected")
        self.monitor_btn.setObjectName("primary")
        self.monitor_btn.setEnabled(False)
        self.all_btn = QPushButton("Monitor all (combined)")
        head.addWidget(self.all_btn)
        head.addWidget(self.monitor_btn)
        self.content.addLayout(head)
        self.banner = label("", "bannerCrit", wrap=True)
        self.banner.hide()
        self.content.addWidget(self.banner)

        cols = [Column("Name", width=190), Column("Type", width=80),
                Column("Status", color=_status_color, width=100),
                Column("MAC", width=130), Column("IPv4", width=115), Column("Netmask", width=115),
                Column("Broadcast", width=115), Column("IPv6", width=190),
                Column("Sent", numeric=True, fmt=format_bytes, width=85),
                Column("Received", numeric=True, fmt=format_bytes, width=85),
                Column("Pkts sent", numeric=True, fmt=lambda v: f"{v:,}", width=90),
                Column("Pkts recv", numeric=True, fmt=lambda v: f"{v:,}", width=90),
                Column("Errors in/out", width=95), Column("Drops in/out", width=95),
                Column("↓ now", numeric=True, fmt=format_speed, width=90),
                Column("↑ now", numeric=True, fmt=format_speed, width=90),
                Column("Monitored", width=90)]
        self.table = DataTable(cols, key=lambda r: r[0])
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.table)
        self.detail = Panel("Selected adapter")
        self.detail_text = label("Select an interface for details.", "muted", wrap=True, selectable=True)
        self.detail.add(self.detail_text)
        split.addWidget(self.detail)
        split.setStretchFactor(0, 4)
        split.setSizes([420, 130])
        self.content.addWidget(split, 1)

        self.table.row_selected.connect(self._selected)
        self.monitor_btn.clicked.connect(self._monitor_selected)
        self.all_btn.clicked.connect(lambda: ctx.set("monitoring.interface", AGGREGATE))
        ctx.interfaces.connect(lambda _i: self._rebuild())
        ctx.sample.connect(lambda _s: self._rates_tick())
        ctx.interface_status.connect(lambda *_: self._rebuild())
        ctx.settings_changed.connect(lambda k: self._rebuild() if k in ("*", "monitoring.interface") else None)
        self._rebuild()

    def on_show(self) -> None:
        self.ctx.iface_fast(True)
        self.ctx.refresh_net_info()

    def on_hide(self) -> None:
        self.ctx.iface_fast(False)

    def _rates_tick(self) -> None:
        if self.isVisible():
            self._rebuild()

    def _rebuild(self) -> None:
        sample = self.ctx.last_sample
        scope = self.ctx.scope()
        rows = []
        for i in self.ctx.interface_list:
            r = sample.get(i.name) if sample else None
            rows.append((i.name, i.kind, "Connected" if i.is_up else "Disconnected", i.mac or "—",
                         i.ipv4 or "—", i.netmask or "—", i.broadcast or "—", i.ipv6 or "—",
                         i.bytes_sent, i.bytes_recv, i.packets_sent, i.packets_recv,
                         f"{i.errin} / {i.errout}", f"{i.dropin} / {i.dropout}",
                         r.down if r else None, r.up if r else None,
                         "● active" if i.name == scope else "", i))
        self.table.set_rows(rows)
        missing = scope != AGGREGATE and not any(i.name == scope for i in self.ctx.interface_list)
        down = next((i for i in self.ctx.interface_list if i.name == scope and not i.is_up), None)
        if missing or down:
            self.banner.setText(f"The monitored interface '{scope}' is "
                                + ("not present on this computer." if missing else "disconnected.")
                                + " Readings will resume when it reconnects, or choose another interface.")
            self.banner.show()
        else:
            self.banner.hide()

    def _selected(self, row) -> None:
        self.monitor_btn.setEnabled(row is not None)
        if row is None:
            self.detail_text.setText("Select an interface for details.")
            return
        i: InterfaceInfo = row[-1]
        speed = f"{i.speed_mbps} Mbps" if i.speed_mbps else "Unavailable"
        self.detail_text.setText(
            f"<b>{i.name}</b> - {i.kind}, {'connected' if i.is_up else 'disconnected'}<br>"
            f"Link speed: {speed} · MTU: {i.mtu or 'Unavailable'}<br>"
            f"IPv4: {i.ipv4 or '—'} / {i.netmask or '—'} · IPv6: {i.ipv6 or '—'}<br>"
            f"Errors in/out: {i.errin}/{i.errout} · Dropped in/out: {i.dropin}/{i.dropout}")
        self.detail_text.setTextFormat(Qt.TextFormat.RichText)

    def _monitor_selected(self) -> None:
        row = self.table.selected_row()
        if row is not None:
            self.ctx.set("monitoring.interface", row[0])
