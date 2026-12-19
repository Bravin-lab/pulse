"""Shared page base class."""
from __future__ import annotations

from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from core.context import AppContext


class Page(QWidget):
    """A sidebar page. Subclasses build UI into ``self.content`` (a QVBoxLayout).

    ``on_show`` / ``on_hide`` let pages ask the services for faster polling only while visible.
    """
    scrollable = True

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.ctx = ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        host = QWidget()
        host.setObjectName("page")
        self.content = QVBoxLayout(host)
        self.content.setContentsMargins(26, 22, 26, 22)
        self.content.setSpacing(16)
        if self.scrollable:
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QScrollArea.Shape.NoFrame)
            area.setWidget(host)
            outer.addWidget(area)
        else:
            outer.addWidget(host)

    def on_show(self) -> None:
        pass

    def on_hide(self) -> None:
        pass

    def refresh_theme(self) -> None:
        pass

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.on_show()

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        self.on_hide()
