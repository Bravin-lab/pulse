"""Main window, system tray integration and theme switching."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QMainWindow, QMenu, QStackedWidget, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

from core.alert_engine import Alert
from core.context import AppContext
from interface.alerts import AlertsPage
from interface.bandwidth import BandwidthPage
from interface.connections import ConnectionsPage
from interface.history import HistoryPage
from interface.interfaces import InterfacesPage
from interface.latency import LatencyPage
from interface.overview import OverviewPage
from interface.settings import SettingsPage
from interface.sidebar import COMPACT_BELOW, PAGES, Sidebar
from utils.formatting import format_speed
from utils.windows_utils import is_admin
from widgets import theme
from widgets.controls import label
from widgets.icons import app_icon
from widgets.notification import NotificationCenter

PAGE_CLASSES = [OverviewPage, BandwidthPage, ConnectionsPage, LatencyPage, InterfacesPage, HistoryPage,
                AlertsPage, SettingsPage]


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self._quitting = False
        self.setWindowTitle("PULSE — Network Observatory")
        self.setWindowIcon(app_icon())
        self.resize(1240, 800)
        self.setMinimumSize(900, 600)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.sidebar = Sidebar()
        outer.addWidget(self.sidebar)
        right = QVBoxLayout()
        right.setSpacing(0)
        outer.addLayout(right, 1)
        self.stack = QStackedWidget()
        self.pages = [cls(ctx) for cls in PAGE_CLASSES]
        for p in self.pages:
            self.stack.addWidget(p)
        right.addWidget(self.stack, 1)

        bar = QWidget()
        bar.setObjectName("statusbar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 5, 16, 5)
        self.status_left = label("", "muted")
        self.status_right = label("", "muted")
        bl.addWidget(self.status_left)
        bl.addStretch(1)
        bl.addWidget(self.status_right)
        right.addWidget(bar)

        self.toasts = NotificationCenter(root)
        self.sidebar.page_selected.connect(self.show_page)
        self._build_tray()

        ctx.sample.connect(self._on_sample)
        ctx.alert.connect(self._on_alert)
        ctx.connectivity.connect(lambda _s: self._update_connectivity())
        ctx.paused_changed.connect(lambda _p: self._update_status())
        ctx.settings_changed.connect(self._on_setting)
        self._update_connectivity()
        self._update_status()

        self.apply_theme()
        start = PAGES.index(ctx.get("general.default_page")) if ctx.get("general.default_page") in PAGES else 0
        self.show_page(start)
        if ctx.storage_warning:
            QTimer.singleShot(500, lambda: self.toasts.show("Storage", ctx.storage_warning, "warn", 12000))

    # ------------------------------------------------------------------ pages / theme
    def show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.sidebar.select(index)

    def apply_theme(self) -> None:
        theme.set_theme(self.ctx.get("general.theme"))
        QApplication.instance().setStyleSheet(theme.stylesheet())
        self.sidebar.refresh_icons()
        for p in self.pages:
            p.refresh_theme()
        self._update_status()
        self.update()

    def _on_setting(self, key: str) -> None:
        if key in ("*", "general.theme"):
            self.apply_theme()
        if key in ("*", "monitoring.interval", "monitoring.interface", "monitoring.background_mode"):
            self._update_status()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        compact = self.width() < COMPACT_BELOW
        if compact != self.sidebar.compact:
            self.sidebar.set_compact(compact)

    # ------------------------------------------------------------------ status
    def _update_connectivity(self) -> None:
        online = self.ctx.online
        state, text = {True: ("ok", "Online"), False: ("crit", "Offline"), None: ("unknown", "Checking…")}[online]
        self.sidebar.set_connectivity(state, text)

    def _update_status(self) -> None:
        c = self.ctx
        scope = "all interfaces" if c.scope() == "ALL" else c.scope()
        state = "Paused" if c.paused else "Monitoring"
        self.status_left.setText(f"●  {state}  ·  {scope}  ·  every {c.get('monitoring.interval'):g} s")
        color = theme.C["warn"] if c.paused else theme.C["ok"]
        self.status_left.setStyleSheet(f"color: {color};")
        self.status_right.setText(("Administrator" if is_admin() else "Standard user")
                                  + "  ·  data stays on this computer")
        self.pause_action.setText("Resume monitoring" if c.paused else "Pause monitoring")

    def _on_sample(self, _s) -> None:
        h = self.ctx.history
        self.sidebar.set_speeds(h.current_down, h.current_up)
        d, u = format_speed(h.current_down), format_speed(h.current_up)
        self.down_action.setText(f"↓  {d}")
        self.up_action.setText(f"↑  {u}")
        self.tray.setToolTip(f"PULSE\n↓ {d}\n↑ {u}")

    def _on_alert(self, alert: Alert) -> None:
        if self.ctx.get("general.notify_in_app"):
            self.toasts.show(alert.title, alert.message, alert.severity)
        if self.ctx.get("general.notify_system") and self.tray.isVisible() and not self.isActiveWindow():
            icon = {"critical": QSystemTrayIcon.MessageIcon.Critical,
                    "warning": QSystemTrayIcon.MessageIcon.Warning}.get(alert.severity,
                                                                        QSystemTrayIcon.MessageIcon.Information)
            self.tray.showMessage(f"PULSE — {alert.title}", alert.message, icon, 8000)

    # ------------------------------------------------------------------ tray
    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip("PULSE — Network Observatory")
        menu = QMenu()
        self.down_action = QAction("↓  —", menu); self.down_action.setEnabled(False)
        self.up_action = QAction("↑  —", menu); self.up_action.setEnabled(False)
        show = QAction("Open PULSE", menu); show.triggered.connect(self.restore_window)
        self.pause_action = QAction("Pause monitoring", menu)
        self.pause_action.triggered.connect(lambda: self.ctx.set_paused(not self.ctx.paused))
        quit_action = QAction("Exit", menu); quit_action.triggered.connect(self.quit_app)
        for a in (self.down_action, self.up_action):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(show); menu.addAction(self.pause_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.restore_window()
                                    if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                                                  QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    @property
    def tray_ok(self) -> bool:
        return self.tray.isVisible()

    def restore_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.ctx.set_window_visible(True)

    def hide_to_tray(self) -> None:
        self.hide()
        self.ctx.set_window_visible(False)

    def changeEvent(self, e) -> None:
        super().changeEvent(e)
        if (e.type().name == "WindowStateChange" and self.isMinimized() and self.tray_ok
                and self.ctx.get("general.minimize_to_tray")):
            QTimer.singleShot(0, self.hide_to_tray)

    def closeEvent(self, e) -> None:
        if not self._quitting and self.tray_ok and self.ctx.get("general.close_to_tray"):
            e.ignore()
            self.hide_to_tray()
            return
        self.quit_app()
        e.accept()

    def quit_app(self) -> None:
        """Exit: stop every worker thread, flush the database, remove the tray icon."""
        if self._quitting:
            return
        self._quitting = True
        self.tray.hide()
        self.ctx.shutdown()
        self.ctx.settings.save()
        QApplication.quit()
