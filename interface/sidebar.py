"""Left navigation bar."""
from __future__ import annotations

from typing import List

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from utils.formatting import format_speed
from widgets import theme
from widgets.controls import label
from widgets.icons import make_icon
from widgets.status_indicator import StatusIndicator

PAGES = ["Overview", "Bandwidth", "Connections", "Latency", "Interfaces", "History", "Alerts", "Settings"]
COMPACT_BELOW = 1020


class Sidebar(QWidget):
    page_selected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.compact = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 18, 14, 14)
        lay.setSpacing(4)
        self.logo = label("PULSE", "logo")
        self.logo_sub = label("NETWORK OBSERVATORY", "logoSub")
        lay.addWidget(self.logo)
        lay.addWidget(self.logo_sub)
        lay.addSpacing(18)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: List[QPushButton] = []
        for i, name in enumerate(PAGES):
            b = QPushButton("  " + name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setIconSize(QSize(20, 20))
            b.setToolTip(name)
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b)
        self.group.idClicked.connect(self.page_selected)
        lay.addStretch(1)
        self.status = StatusIndicator("Checking…", "unknown")
        self.speeds = label("", "muted")
        lay.addWidget(self.status)
        lay.addWidget(self.speeds)
        self.refresh_icons()
        self.set_compact(False)

    def refresh_icons(self) -> None:
        for i, b in enumerate(self.buttons):
            color = theme.C["accent"] if b.isChecked() else theme.C["muted"]
            b.setIcon(make_icon(PAGES[i], color))

    def select(self, index: int) -> None:
        self.buttons[index].setChecked(True)
        self.refresh_icons()

    def mousePressEvent(self, e) -> None:
        super().mousePressEvent(e)
        self.refresh_icons()

    def set_compact(self, compact: bool) -> None:
        self.compact = compact
        self.setFixedWidth(68 if compact else 212)
        self.logo.setVisible(not compact)
        self.logo_sub.setVisible(not compact)
        for b, name in zip(self.buttons, PAGES):
            b.setText("" if compact else "  " + name)
        self.speeds.setVisible(not compact)
        self.status.text.setVisible(not compact)

    def set_connectivity(self, state: str, text: str) -> None:
        self.status.set_state(state, text)

    def set_speeds(self, down: float | None, up: float | None) -> None:
        if down is None:
            self.speeds.setText("")
        else:
            self.speeds.setText(f"↓ {format_speed(down)}\n↑ {format_speed(up)}")
