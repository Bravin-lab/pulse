"""In-application toast notifications stacked in the bottom-right corner."""
from __future__ import annotations

from typing import List

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from widgets import theme
from widgets.controls import label

MAX_TOASTS = 4


class Toast(QFrame):
    def __init__(self, parent: QWidget, title: str, message: str, severity: str):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setFixedWidth(340)
        color = theme.state_color(severity)
        self.setStyleSheet(f"QFrame#toast {{ border-left: 4px solid {color}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 10, 12)
        lay.setSpacing(3)
        head = QHBoxLayout()
        t = label(title)
        t.setStyleSheet(f"font-weight: 600; color: {color};")
        close = QPushButton("✕")
        close.setFixedSize(22, 22)
        close.setStyleSheet("QPushButton { border: none; background: transparent; padding: 0; }")
        close.clicked.connect(self.dismiss)
        head.addWidget(t, 1)
        head.addWidget(close)
        lay.addLayout(head)
        body = label(message, "muted", wrap=True)
        lay.addWidget(body)
        self.adjustSize()

    def dismiss(self) -> None:
        self.hide()
        self.deleteLater()
        self.dismissed()

    def dismissed(self) -> None:           # replaced by the centre
        pass


class NotificationCenter(QObject):
    def __init__(self, host: QWidget):
        super().__init__(host)
        self.host = host
        self.toasts: List[Toast] = []
        host.installEventFilter(self)

    def show(self, title: str, message: str, severity: str = "info", timeout_ms: int = 7000) -> None:
        toast = Toast(self.host, title, message, severity)
        toast.dismissed = lambda t=toast: self._remove(t)
        self.toasts.append(toast)
        while len(self.toasts) > MAX_TOASTS:
            self.toasts[0].dismiss()
        toast.show()
        toast.raise_()
        self._layout()
        QTimer.singleShot(timeout_ms, lambda t=toast: t in self.toasts and t.dismiss())

    def _remove(self, toast: Toast) -> None:
        if toast in self.toasts:
            self.toasts.remove(toast)
        self._layout()

    def _layout(self) -> None:
        margin, gap = 18, 10
        y = self.host.height() - margin - 30           # keep clear of the status bar
        for toast in reversed(self.toasts):
            toast.adjustSize()
            y -= toast.height()
            toast.move(QPoint(self.host.width() - toast.width() - margin, y))
            toast.raise_()
            y -= gap

    def eventFilter(self, obj, event) -> bool:
        if obj is self.host and event.type() == QEvent.Type.Resize:
            self._layout()
        return False
