"""Coloured status dot with text."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from widgets import theme
from widgets.controls import label


class _Dot(QWidget):
    def __init__(self, size: int = 10):
        super().__init__()
        self._size = size
        self.state = "unknown"
        self.setFixedSize(size + 4, size + 4)

    def sizeHint(self) -> QSize:
        return QSize(self._size + 4, self._size + 4)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = theme.qcolor(theme.state_color(self.state))
        halo = theme.qcolor(theme.state_color(self.state), 50)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(self.rect().adjusted(0, 0, -1, -1))
        p.setBrush(col)
        m = (self.width() - self._size) / 2
        p.drawEllipse(int(m), int(m), self._size, self._size)


class StatusIndicator(QWidget):
    """States: ok, warn, crit, unknown."""

    def __init__(self, text: str = "", state: str = "unknown", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.dot = _Dot()
        self.text = label(text)
        lay.addWidget(self.dot)
        lay.addWidget(self.text)
        lay.addStretch(1)
        self.set_state(state, text)

    def set_state(self, state: str, text: str | None = None) -> None:
        self.dot.state = state
        self.dot.update()
        if text is not None:
            self.text.setText(text)
