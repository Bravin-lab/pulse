"""Alerts page: rule editor, alert history and statistical observations."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QGridLayout, QPushButton, QWidget

from core.alert_engine import RULES, Alert
from core.context import AppContext
from interface.base import Page
from utils.formatting import format_clock
from widgets import theme
from widgets.controls import Panel, label, page_header
from widgets.data_table import Column, DataTable


class AlertRulesEditor(QWidget):
    """Enable/disable switches and thresholds. Used by this page and by Settings."""

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self.checks, self.spins = {}, {}
        for r, rule in enumerate(RULES):
            chk = QCheckBox(rule.label)
            chk.setToolTip(rule.description)
            grid.addWidget(chk, r, 0)
            grid.addWidget(label(rule.description, "muted"), r, 1)
            self.checks[rule.key] = chk
            chk.toggled.connect(lambda on, k=rule.toggle_key: ctx.set(k, on))
            if rule.threshold_key:
                sp = QDoubleSpinBox()
                sp.setRange(rule.minimum, rule.maximum)
                sp.setDecimals(rule.decimals)
                sp.setSingleStep(rule.step)
                sp.setSuffix(f" {rule.unit}")
                sp.setMinimumWidth(130)
                sp.editingFinished.connect(lambda s=sp, k=rule.threshold_key: ctx.set(k, s.value()))
                grid.addWidget(sp, r, 2)
                self.spins[rule.key] = sp
        grid.setColumnStretch(1, 1)
        ctx.settings_changed.connect(lambda _k: self.load())
        self.load()

    def load(self) -> None:
        for rule in RULES:
            chk = self.checks[rule.key]
            chk.blockSignals(True)
            chk.setChecked(bool(self.ctx.get(rule.toggle_key)))
            chk.blockSignals(False)
            if rule.key in self.spins:
                sp = self.spins[rule.key]
                sp.blockSignals(True)
                sp.setValue(float(self.ctx.get(rule.threshold_key)))
                sp.blockSignals(False)


def _sev_color(v):
    return theme.state_color({"Critical": "crit", "Warning": "warn", "OK": "ok"}.get(v, "info"))


class AlertsPage(Page):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, parent)
        _, head = page_header("Alerts", "Notifications only - PULSE never blocks traffic or changes firewall rules")
        clear = QPushButton("Clear list")
        clear.clicked.connect(self._clear)
        head.addWidget(clear)
        self.content.addLayout(head)

        rules = Panel("Alert rules")
        rules.add(AlertRulesEditor(ctx))
        self.content.addWidget(rules)

        hp = Panel("Alert history")
        cols = [Column("Time", width=150), Column("Severity", color=_sev_color, width=90),
                Column("Alert", width=220), Column("Details", width=500)]
        self.table = DataTable(cols)
        self.table.setMinimumHeight(220)
        hp.add(self.table)
        self.content.addWidget(hp)

        op = Panel("Observations requiring investigation")
        op.add(label("Statistical comparisons with a rolling baseline. They highlight unusual activity - they do "
                     "not confirm a fault or an attack.", "muted", wrap=True))
        cols2 = [Column("Time", width=150), Column("Observation", width=220), Column("Details", width=500)]
        self.obs_table = DataTable(cols2)
        self.obs_table.setMinimumHeight(200)
        op.add(self.obs_table)
        self.content.addWidget(op)

        ctx.alert.connect(lambda _a: self._fill())
        ctx.observation.connect(lambda _o: self._fill())
        self._fill()

    def _fill(self) -> None:
        sev = {"critical": "Critical", "warning": "Warning", "ok": "OK", "info": "Info"}
        self.table.set_rows([(format_clock(a.ts, True), sev.get(a.severity, a.severity), a.title, a.message)
                             for a in reversed(self.ctx.alert_history)])
        self.obs_table.set_rows([(format_clock(o.ts, True), o.title, o.message)
                                 for o in reversed(self.ctx.observations)])

    def _clear(self) -> None:
        self.ctx.clear_alert_history()
        self._fill()
