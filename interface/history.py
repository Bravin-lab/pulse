"""History and analytics."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtWidgets import QComboBox, QFileDialog, QMenu, QPushButton, QMessageBox

from core.context import AppContext
from interface.base import Page
from storage.repository import AGGREGATE
from utils.formatting import format_bytes, format_clock, format_duration, format_percent, format_speed
from widgets.bandwidth_graph import BarChart, Series, TimeSeriesGraph
from widgets.controls import Panel, ResponsiveGrid, SegmentedControl, label, page_header
from widgets.data_table import Column, DataTable
from widgets.stat_card import StatCard

RANGES = [("1 hour", 3600), ("24 hours", 86400), ("7 days", 7 * 86400), ("30 days", 30 * 86400),
          ("All", 0)]


class HistoryPage(Page):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, parent)
        _, head = page_header("History", "Stored locally - nothing leaves this computer unless you export it")
        self.iface = QComboBox(); self.iface.setMinimumWidth(170)
        self.export_btn = QPushButton("Export CSV ▾")
        menu = QMenu(self)
        menu.addAction("Bandwidth samples…", lambda: self._export("bandwidth"))
        menu.addAction("Latency measurements…", lambda: self._export("latency"))
        menu.addAction("Events and alerts…", lambda: self._export("events"))
        self.export_btn.setMenu(menu)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.reload)
        head.addWidget(self.iface); head.addWidget(refresh); head.addWidget(self.export_btn)
        self.content.addLayout(head)

        self.db_note = label(ctx.storage_warning or "", "bannerWarn", wrap=True)
        self.db_note.setVisible(bool(ctx.storage_warning))
        self.content.addWidget(self.db_note)

        gp = Panel("Bandwidth over time")
        self.range = SegmentedControl(RANGES)
        self.range.set_value(86400)
        gp.add_header(self.range)
        self.graph = TimeSeriesGraph("speed")
        self.graph.setMinimumHeight(260)
        self.graph.empty_text = "No stored data in this range yet - PULSE saves a data point every 10 seconds."
        gp.add(self.graph, 1)
        self.content.addWidget(gp, 1)

        self.cards = ResponsiveGrid(200)
        self.k = {n: StatCard(t, a) for n, t, a in [
            ("rx", "Downloaded", "download"), ("tx", "Uploaded", "upload"),
            ("pd", "Peak download", "download"), ("pu", "Peak upload", "upload"),
            ("up", "Uptime estimate", None), ("out", "Outages", None), ("busy", "Busiest hour", None)]}
        for c in self.k.values():
            self.cards.add(c)
        self.content.addWidget(self.cards)

        sp = Panel("Usage summary")
        self.period = SegmentedControl([("Daily", "day"), ("Weekly", "week"), ("Monthly", "month")])
        self.period.set_value("day")
        sp.add_header(self.period)
        self.bars = BarChart()
        self.bars.setMinimumHeight(170)
        sp.add(self.bars)
        cols = [Column("Period", width=150), Column("Downloaded", numeric=True, fmt=format_bytes, width=100),
                Column("Uploaded", numeric=True, fmt=format_bytes, width=100),
                Column("Total", numeric=True, fmt=format_bytes, width=100),
                Column("Peak ↓", numeric=True, fmt=format_speed, width=100),
                Column("Peak ↑", numeric=True, fmt=format_speed, width=100),
                Column("Avg ↓", numeric=True, fmt=format_speed, width=100),
                Column("Avg ↑", numeric=True, fmt=format_speed, width=100),
                Column("Uptime", numeric=True, fmt=lambda v: format_percent(v), width=80)]
        self.table = DataTable(cols)
        self.table.setMinimumHeight(220)
        sp.add(self.table)
        self.content.addWidget(sp)

        hp = Panel("When is the network busiest? (total traffic by hour of day)")
        self.hours = BarChart()
        self.hours.setMinimumHeight(150)
        hp.add(self.hours)
        self.content.addWidget(hp)

        self.range.changed.connect(lambda _v: self.reload())
        self.period.changed.connect(lambda _v: self._reload_summary())
        self.iface.activated.connect(lambda _i: self._reload_chart())

    # --------------------------------------------------------------
    def on_show(self) -> None:
        self.reload()

    def _bounds(self):
        secs = self.range.value()
        end = time.time()
        if secs:
            return end - secs, end
        first, _last = self.ctx.repo.data_range()
        return (first or end - 3600), end

    def reload(self) -> None:
        self.ctx.writer and self.ctx._flush_buffers()
        names = self.ctx.repo.interfaces()
        current = self.iface.currentData() or AGGREGATE
        self.iface.blockSignals(True)
        self.iface.clear()
        for n in names:
            self.iface.addItem("All interfaces (combined)" if n == AGGREGATE else n, n)
        self.iface.setCurrentIndex(max(0, self.iface.findData(current)))
        self.iface.blockSignals(False)
        # give the background writer a moment to commit the flushed rows
        from PySide6.QtCore import QTimer
        QTimer.singleShot(250, self._reload_all)

    def _reload_all(self) -> None:
        self._reload_chart()
        self._reload_summary()

    def _reload_chart(self) -> None:
        repo = self.ctx.repo
        start, end = self._bounds()
        rows = repo.query_samples(start, end, self.iface.currentData() or AGGREGATE, 700)
        self.graph.set_fixed_range(start, end)
        self.graph.set_series([Series("Download", "download", [(r[0], r[1]) for r in rows]),
                               Series("Upload", "upload", [(r[0], r[2]) for r in rows])])
        pk = repo.peak_analysis(start, end)
        up = repo.uptime_estimate(start, end)
        total_rx = total_tx = 0
        for r in repo.db.conn.execute("SELECT SUM(rx_delta), SUM(tx_delta) FROM samples WHERE iface=? AND ts BETWEEN ? AND ?",
                                      (AGGREGATE, start, end)):
            total_rx, total_tx = r[0] or 0, r[1] or 0
        self.k["rx"].set_value(*self._split(format_bytes(total_rx)), "combined, selected range")
        self.k["tx"].set_value(*self._split(format_bytes(total_tx)), "combined, selected range")
        for key, item in (("pd", pk["peak_down"]), ("pu", pk["peak_up"])):
            if item:
                self.k[key].set_value(*self._split(format_speed(item[0])), format_clock(item[1], True))
            else:
                self.k[key].set_unavailable("No data")
        if up["uptime_pct"] is None:
            self.k["up"].set_unavailable("Not enough data")
        else:
            self.k["up"].set_value(f"{up['uptime_pct']:.2f}", "%", "while PULSE was running",
                                   "ok" if up["uptime_pct"] >= 99 else "warn" if up["uptime_pct"] >= 95 else "crit")
        self.k["out"].set_value(str(up["outages"]), "", f"down {format_duration(up['downtime_s'])}, longest "
                                f"{format_duration(up['longest_s'])}" if up["outages"] else "none recorded")
        bh = pk["busiest_hour"]
        self.k["busy"].set_value(f"{bh:02d}:00" if bh is not None else "—", "", "highest total traffic")
        self.hours.set_data([(f"{h:02d}", a, b) for h, (a, b) in enumerate(pk["hourly"])] if bh is not None else [])

    @staticmethod
    def _split(text: str):
        parts = text.rsplit(" ", 1)
        return (parts[0], parts[1]) if len(parts) == 2 else (text, "")

    def _reload_summary(self) -> None:
        period = self.period.value()
        limit = {"day": 30, "week": 26, "month": 12}[period]
        rows = self.ctx.repo.usage_summary(period, limit=limit)
        self.table.set_rows([(r["key"] if period != "week" else f"{r['key']} (from {time.strftime('%b %d', time.localtime(r['first_ts']))})",
                              r["rx"], r["tx"], r["rx"] + r["tx"], r["peak_down"], r["peak_up"],
                              r["avg_down"], r["avg_up"], r["uptime"]) for r in rows])
        self.bars.set_data([(r["key"][-5:] if period == "day" else r["key"], r["rx"], r["tx"])
                            for r in reversed(rows)])

    def _export(self, kind: str) -> None:
        folder = self.ctx.export_dir()
        folder.mkdir(parents=True, exist_ok=True)
        default = str(folder / f"pulse-{kind}-{time.strftime('%Y%m%d-%H%M%S')}.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", default, "CSV files (*.csv)")
        if not path:
            return
        start, end = self._bounds()
        try:
            n = self.ctx.repo.export_csv(kind, path, start, end,
                                         self.iface.currentData() if kind == "bandwidth" else None)
            QMessageBox.information(self, "Export complete", f"{n:,} rows written to\n{path}")
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
