"""Statistic card: caption, large value with unit, optional sub-caption."""
from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from widgets import theme
from widgets.controls import label


class StatCard(QFrame):
    def __init__(self, title: str, accent: Optional[str] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("panel")
        self._accent_key = accent
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        self.title = label(title.upper(), "panelTitle")
        lay.addWidget(self.title)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.value = label("—", "cardValue")
        self.unit = label("", "cardUnit")
        row.addWidget(self.value)
        row.addWidget(self.unit)
        row.addStretch(1)
        lay.addLayout(row)
        self.sub = label("", "muted")
        lay.addWidget(self.sub)
        self._state: Optional[str] = None
        self.refresh_style()

    def refresh_style(self) -> None:
        color = theme.state_color(self._state) if self._state else \
            (theme.C.get(self._accent_key, theme.C["text"]) if self._accent_key else theme.C["text"])
        self.value.setStyleSheet(f"color: {color};")

    def set_value(self, value: str, unit: str = "", sub: Optional[str] = None,
                  state: Optional[str] = None) -> None:
        self.value.setText(value)
        self.unit.setText(unit)
        if sub is not None:
            self.sub.setText(sub)
        if state != self._state:
            self._state = state
            self.refresh_style()

    def set_unavailable(self, reason: str = "Unavailable") -> None:
        self.set_value("—", "", reason, None)
