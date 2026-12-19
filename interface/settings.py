"""Settings page."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLineEdit, QMessageBox, QPushButton, QSpinBox, QWidget)

from core.context import AppContext
from interface.alerts import AlertRulesEditor
from interface.base import Page
from interface.sidebar import PAGES
from utils import windows_utils
from widgets.controls import Panel, label, page_header


def _form() -> QFormLayout:
    f = QFormLayout()
    f.setHorizontalSpacing(20)
    f.setVerticalSpacing(11)
    return f


class SettingsPage(Page):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, parent)
        _, head = page_header("Settings", "Saved locally on this computer")
        self.content.addLayout(head)
        elevated = "running as administrator" if windows_utils.is_admin() else "running as a standard user"
        self.content.addWidget(label(f"PULSE is {elevated}. Administrator rights are never required for normal "
                                     "monitoring; they only reveal process names for some system connections.",
                                     "muted", wrap=True))

        # ---- general
        g = Panel("General"); f = _form()
        self.theme = QComboBox(); self.theme.addItem("Dark (Observatory)", "dark"); self.theme.addItem("Light", "light")
        self.page = QComboBox(); [self.page.addItem(p, p) for p in PAGES]
        self.startup = QCheckBox("Start PULSE when I sign in to Windows")
        self.start_min = QCheckBox("Start minimised to the system tray")
        self.min_tray = QCheckBox("Minimise to the system tray instead of the taskbar")
        self.close_tray = QCheckBox("Keep running in the tray when the window is closed")
        self.n_app = QCheckBox("Show in-app notifications")
        self.n_sys = QCheckBox("Show Windows tray notifications")
        for k, w in [("Theme", self.theme), ("Default page", self.page), ("Startup", self.startup), ("", self.start_min),
                     ("Tray", self.min_tray), ("", self.close_tray), ("Notifications", self.n_app), ("", self.n_sys)]:
            f.addRow(k, w)
        g.body.addLayout(f); self.content.addWidget(g)

        # ---- monitoring
        m = Panel("Monitoring"); f = _form()
        self.interval = QComboBox()
        for t, v in [("0.5 seconds", 0.5), ("1 second", 1.0), ("2 seconds", 2.0), ("5 seconds", 5.0)]:
            self.interval.addItem(t, v)
        self.iface = QComboBox()
        self.graph = QComboBox()
        for t, v in [("30 seconds", 30), ("1 minute", 60), ("5 minutes", 300), ("15 minutes", 900), ("1 hour", 3600)]:
            self.graph.addItem(t, v)
        self.retention = QSpinBox(); self.retention.setRange(1, 3650); self.retention.setSuffix(" days")
        self.bg = QComboBox()
        for t, v in [("Keep monitoring normally", "full"), ("Reduced polling (every 5 s)", "reduced"),
                     ("Pause while the window is hidden", "pause")]:
            self.bg.addItem(t, v)
        for k, w in [("Sampling interval", self.interval), ("Monitored interface", self.iface),
                     ("Graph duration", self.graph), ("History retention", self.retention),
                     ("Window hidden in tray", self.bg)]:
            f.addRow(k, w)
        m.body.addLayout(f); self.content.addWidget(m)

        # ---- alerts
        a = Panel("Alerts and thresholds")
        a.add(AlertRulesEditor(ctx))
        f = _form()
        self.sustain = QSpinBox(); self.sustain.setRange(1, 600); self.sustain.setSuffix(" s")
        self.cooldown = QSpinBox(); self.cooldown.setRange(5, 86400); self.cooldown.setSuffix(" s")
        f.addRow("Bandwidth must stay above limit for", self.sustain)
        f.addRow("Minimum time between repeat alerts", self.cooldown)
        a.body.addLayout(f)
        self.content.addWidget(a)

        # ---- intelligence
        i = Panel("Network intelligence"); f = _form()
        self.intel = QCheckBox("Enable statistical observations")
        self.sens = QComboBox()
        for t, v in [("Low (fewer observations)", "low"), ("Medium", "medium"), ("High (more observations)", "high")]:
            self.sens.addItem(t, v)
        self.baseline = QSpinBox(); self.baseline.setRange(1, 120); self.baseline.setSuffix(" minutes")
        f.addRow("", self.intel); f.addRow("Sensitivity", self.sens); f.addRow("Baseline window", self.baseline)
        i.body.addLayout(f); self.content.addWidget(i)

        # ---- data
        d = Panel("Data"); f = _form()
        self.db_path = QLineEdit(); self.db_path.setPlaceholderText("Default location")
        db_btn = QPushButton("Browse…")
        self.export_dir = QLineEdit(); self.export_dir.setPlaceholderText("Documents/PULSE Exports")
        ex_btn = QPushButton("Browse…")
        row = QHBoxLayout(); row.addWidget(self.db_path, 1); row.addWidget(db_btn)
        row2 = QHBoxLayout(); row2.addWidget(self.export_dir, 1); row2.addWidget(ex_btn)
        f.addRow("Database file", row)
        f.addRow("", label("Changing the database location takes effect after restarting PULSE.", "muted"))
        f.addRow("Export folder", row2)
        d.body.addLayout(f)
        btns = QHBoxLayout()
        self.clear_btn = QPushButton("Clear historical records…"); self.clear_btn.setObjectName("danger")
        self.reset_btn = QPushButton("Reset settings…"); self.reset_btn.setObjectName("danger")
        btns.addWidget(self.clear_btn); btns.addWidget(self.reset_btn); btns.addStretch(1)
        d.body.addLayout(btns)
        self.content.addWidget(d)
        self.content.addStretch(1)

        # ---- wiring
        self.theme.activated.connect(lambda _i: ctx.set("general.theme", self.theme.currentData()))
        self.page.activated.connect(lambda _i: ctx.set("general.default_page", self.page.currentData()))
        self.startup.toggled.connect(self._startup)
        for chk, key in [(self.start_min, "general.start_minimized"), (self.min_tray, "general.minimize_to_tray"),
                         (self.close_tray, "general.close_to_tray"), (self.n_app, "general.notify_in_app"),
                         (self.n_sys, "general.notify_system"), (self.intel, "intelligence.enabled")]:
            chk.toggled.connect(lambda on, k=key: ctx.set(k, on))
        self.interval.activated.connect(lambda _i: ctx.set("monitoring.interval", self.interval.currentData()))
        self.iface.activated.connect(lambda _i: ctx.set("monitoring.interface", self.iface.currentData()))
        self.graph.activated.connect(lambda _i: ctx.set("monitoring.graph_seconds", self.graph.currentData()))
        self.bg.activated.connect(lambda _i: ctx.set("monitoring.background_mode", self.bg.currentData()))
        self.retention.editingFinished.connect(lambda: ctx.set("monitoring.retention_days", self.retention.value()))
        self.sustain.editingFinished.connect(lambda: ctx.set("alerts.sustain_seconds", self.sustain.value()))
        self.cooldown.editingFinished.connect(lambda: ctx.set("alerts.cooldown_seconds", self.cooldown.value()))
        self.sens.activated.connect(lambda _i: ctx.set("intelligence.sensitivity", self.sens.currentData()))
        self.baseline.editingFinished.connect(lambda: ctx.set("intelligence.baseline_minutes", self.baseline.value()))
        self.db_path.editingFinished.connect(lambda: ctx.set("data.db_path", self.db_path.text().strip()))
        self.export_dir.editingFinished.connect(lambda: ctx.set("data.export_dir", self.export_dir.text().strip()))
        db_btn.clicked.connect(self._pick_db)
        ex_btn.clicked.connect(self._pick_export)
        self.clear_btn.clicked.connect(self._clear)
        self.reset_btn.clicked.connect(self._reset)
        ctx.settings_changed.connect(lambda _k: self.load())
        ctx.interfaces.connect(lambda _i: self._fill_ifaces())
        self.load()

    def _fill_ifaces(self) -> None:
        cur = self.ctx.scope()
        self.iface.blockSignals(True)
        self.iface.clear()
        self.iface.addItem("All interfaces (combined)", "ALL")
        names = [i.name for i in self.ctx.interface_list if i.kind != "Loopback"]
        if cur != "ALL" and cur not in names:
            names.append(cur)
        for n in names:
            self.iface.addItem(n, n)
        self.iface.setCurrentIndex(max(0, self.iface.findData(cur)))
        self.iface.blockSignals(False)

    def load(self) -> None:
        c = self.ctx
        def sel(combo, value):
            combo.blockSignals(True); combo.setCurrentIndex(max(0, combo.findData(value))); combo.blockSignals(False)
        def chk(box, value):
            box.blockSignals(True); box.setChecked(bool(value)); box.blockSignals(False)
        def num(box, value):
            box.blockSignals(True); box.setValue(value); box.blockSignals(False)
        sel(self.theme, c.get("general.theme")); sel(self.page, c.get("general.default_page"))
        chk(self.startup, windows_utils.get_run_at_startup() if windows_utils.is_windows() else c.get("general.start_with_windows"))
        self.startup.setEnabled(windows_utils.is_windows())
        for box, key in [(self.start_min, "general.start_minimized"), (self.min_tray, "general.minimize_to_tray"),
                         (self.close_tray, "general.close_to_tray"), (self.n_app, "general.notify_in_app"),
                         (self.n_sys, "general.notify_system"), (self.intel, "intelligence.enabled")]:
            chk(box, c.get(key))
        sel(self.interval, float(c.get("monitoring.interval"))); sel(self.graph, c.get("monitoring.graph_seconds"))
        sel(self.bg, c.get("monitoring.background_mode")); sel(self.sens, c.get("intelligence.sensitivity"))
        num(self.retention, int(c.get("monitoring.retention_days")))
        num(self.sustain, int(c.get("alerts.sustain_seconds"))); num(self.cooldown, int(c.get("alerts.cooldown_seconds")))
        num(self.baseline, int(c.get("intelligence.baseline_minutes")))
        self.db_path.setText(c.get("data.db_path")); self.export_dir.setText(c.get("data.export_dir"))
        self._fill_ifaces()

    def _startup(self, on: bool) -> None:
        ok = windows_utils.set_run_at_startup(on)
        if not ok and windows_utils.is_windows():
            QMessageBox.warning(self, "Startup", "Windows did not allow changing the startup entry.")
        self.ctx.set("general.start_with_windows", on)

    def _pick_db(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Database file", self.db_path.text() or "pulse.db",
                                              "SQLite database (*.db)", options=QFileDialog.Option.DontConfirmOverwrite)
        if path:
            self.db_path.setText(path)
            self.ctx.set("data.db_path", path)
            QMessageBox.information(self, "Database location", "Restart PULSE to start using the new database file.")

    def _pick_export(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Export folder", self.export_dir.text())
        if path:
            self.export_dir.setText(path)
            self.ctx.set("data.export_dir", path)

    def _clear(self) -> None:
        if QMessageBox.question(self, "Clear history", "Delete all stored bandwidth, latency and event history? "
                                "This cannot be undone.") == QMessageBox.StandardButton.Yes:
            self.ctx.clear_history()

    def _reset(self) -> None:
        if QMessageBox.question(self, "Reset settings", "Restore every setting to its default?") \
                == QMessageBox.StandardButton.Yes:
            self.ctx.reset_settings()
