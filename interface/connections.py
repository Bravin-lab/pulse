"""Connection observatory."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QPushButton, QSplitter

from core.connection_monitor import (ACCESS_OK, ConnectionInfo, filter_connections, inspect_process, summarize)
from core.context import AppContext
from interface.base import Page
from utils.formatting import format_clock
from utils.windows_utils import is_admin
from widgets import theme
from widgets.controls import Panel, SegmentedControl, label, page_header
from widgets.data_table import Column, DataTable

STATE_COLORS = {"Established": "ok", "Listening": "accent", "Time-wait": "warn", "Close-wait": "warn"}


def _state_color(value):
    key = STATE_COLORS.get(value)
    return theme.C[key] if key else None


def _proc_color(value):
    if value in ("Access denied", "Exited") or str(value).startswith("Unavailable"):
        return theme.C["muted"]
    return None


class ConnectionsPage(Page):
    scrollable = False

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, parent)
        _, head = page_header("Connections", "Open TCP/UDP endpoints and the processes that own them")
        self.refresh_btn = QPushButton("Refresh now")
        self.auto = QCheckBox("Auto-refresh")
        self.auto.setChecked(True)
        head.addWidget(self.auto)
        head.addWidget(self.refresh_btn)
        self.content.addLayout(head)

        self.banner = label("", "bannerWarn", wrap=True)
        self.banner.hide()
        self.content.addWidget(self.banner)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.proto = SegmentedControl([("All", None), ("TCP", "TCP"), ("UDP", "UDP")])
        self.proto.set_value(None)
        self.state = QComboBox()
        for text, key in [("Any state", None), ("Established", "established"), ("Listening", "listening"),
                          ("Time-wait", "time_wait")]:
            self.state.addItem(text, key)
        self.process = QLineEdit(); self.process.setPlaceholderText("Process name or PID")
        self.remote = QLineEdit(); self.remote.setPlaceholderText("Remote address")
        self.search = QLineEdit(); self.search.setPlaceholderText("Search everything…")
        self.search.setClearButtonEnabled(True)
        for w in (self.proto, self.state, self.process, self.remote):
            bar.addWidget(w)
        bar.addWidget(self.search, 1)
        self.content.addLayout(bar)

        self.counts = label("", "muted")
        self.content.addWidget(self.counts)

        split = QSplitter(Qt.Orientation.Horizontal)
        cols = [Column("Proto", width=60), Column("Local address", width=140),
                Column("Local port", numeric=True, width=80, fmt=lambda v: str(v)),
                Column("Remote address", width=150),
                Column("Remote port", numeric=True, width=90, fmt=lambda v: "—" if v is None else str(v)),
                Column("State", color=_state_color, width=100),
                Column("PID", numeric=True, width=70, fmt=lambda v: "—" if v is None else str(v)),
                Column("Process", color=_proc_color, width=170)]
        self.table = DataTable(cols, key=lambda r: r[8])
        split.addWidget(self.table)
        self.detail = Panel("Connection details")
        self.detail_text = label("Select a connection to inspect it.", "muted", wrap=True, selectable=True)
        self.detail.add(self.detail_text)
        self.detail.body.addStretch(1)
        self.detail.setMinimumWidth(250)
        split.addWidget(self.detail)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 1)
        split.setSizes([800, 300])
        self.content.addWidget(split, 1)

        self.proto.changed.connect(lambda _v: self._apply_filters())
        self.state.currentIndexChanged.connect(lambda _i: self._apply_filters())
        for w in (self.process, self.remote, self.search):
            w.textChanged.connect(lambda _t: self._apply_filters())
        self.refresh_btn.clicked.connect(ctx.refresh_connections)
        self.auto.toggled.connect(lambda _on: self.on_show() if self.isVisible() else None)
        self.table.row_selected.connect(self._show_detail)
        ctx.connections.connect(self._on_snapshot)
        self._snap = None
        if ctx.last_connections:
            self._on_snapshot(ctx.last_connections)

    def on_show(self) -> None:
        self.ctx.conn_fast(self.auto.isChecked())
        self.ctx.refresh_connections()

    def on_hide(self) -> None:
        self.ctx.conn_fast(False)

    def _on_snapshot(self, snap) -> None:
        self._snap = snap
        if snap.error:
            self.banner.setText(snap.error)
            self.banner.show()
        elif not is_admin() and any(c.access == "denied" for c in snap.connections):
            self.banner.setText("Some process names are hidden by Windows permissions (shown as 'Access denied'). "
                                "Run PULSE as administrator to see every process - it is optional.")
            self.banner.show()
        else:
            self.banner.hide()
        if self.isVisible() or self.table.row_count() == 0:
            self._apply_filters()

    def _apply_filters(self) -> None:
        if not self._snap:
            return
        rows = filter_connections(self._snap.connections, self.proto.value(), self.state.currentData(),
                                  self.process.text(), self.remote.text(), self.search.text())
        self.table.set_rows([(c.proto, c.laddr, c.lport, c.raddr or "—", c.rport, c.state, c.pid, c.process,
                              c.key, c) for c in rows])
        s = summarize(self._snap.connections)
        self.counts.setText(
            f"Showing {len(rows)} of {s.get('total', 0)}   ·   TCP {s.get('tcp', 0)}   ·   UDP {s.get('udp', 0)}"
            f"   ·   Established {s.get('established', 0)}   ·   Listening {s.get('listening', 0)}"
            f"   ·   Time-wait {s.get('time_wait', 0)}   ·   updated {format_clock(self._snap.ts)}")

    def _show_detail(self, row) -> None:
        if row is None:
            self.detail_text.setText("Select a connection to inspect it.")
            return
        c: ConnectionInfo = row[9]
        lines = [f"<b>{c.proto} · {c.family}</b>",
                 f"Local: {c.laddr}:{c.lport}",
                 f"Remote: {c.raddr}:{c.rport}" if c.raddr else "Remote: — (not connected)",
                 f"State: {c.state}", ""]
        if c.access == ACCESS_OK or c.pid is not None:
            for k, v in inspect_process(c.pid).items():
                lines.append(f"<span style='color:{theme.C['muted']}'>{k}</span><br>{v}".replace("\n", " "))
        else:
            lines.append("Process information is unavailable. Windows restricts this for some system "
                         "connections unless PULSE runs as administrator.")
        self.detail_text.setText("<br>".join(lines))
        self.detail_text.setTextFormat(Qt.TextFormat.RichText)
