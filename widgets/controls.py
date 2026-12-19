"""Small reusable layout widgets: Panel, SegmentedControl, ResponsiveGrid, labels."""
from __future__ import annotations

from typing import Callable, List, Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)


def label(text: str = "", name: str = "", wrap: bool = False, selectable: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lb


class Panel(QFrame):
    """Rounded container with an optional small-caps title and a right-hand header slot."""

    def __init__(self, title: str = "", parent: Optional[QWidget] = None, margins: int = 16):
        super().__init__(parent)
        self.setObjectName("panel")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(margins, 14 if title else margins, margins, margins)
        self.outer.setSpacing(10)
        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        self.title_label = label(title.upper(), "panelTitle")
        if title:
            self.header.addWidget(self.title_label)
            self.header.addStretch(1)
            self.outer.addLayout(self.header)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        self.outer.addLayout(self.body, 1)

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_header(self, widget: QWidget) -> QWidget:
        self.header.addWidget(widget)
        return widget


class SegmentedControl(QWidget):
    """Mutually-exclusive button row. ``changed`` emits the selected *value*."""
    changed = Signal(object)

    def __init__(self, options: Sequence[tuple], parent: Optional[QWidget] = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self._values: List[object] = []
        for i, (text, value) in enumerate(options):
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setProperty("pos", "first" if i == 0 else "last" if i == len(options) - 1 else "mid")
            self.group.addButton(b, i)
            self._values.append(value)
            lay.addWidget(b)
        self.group.idClicked.connect(lambda i: self.changed.emit(self._values[i]))

    def set_value(self, value: object) -> None:
        if value in self._values:
            self.group.button(self._values.index(value)).setChecked(True)

    def value(self) -> object:
        i = self.group.checkedId()
        return self._values[i] if i >= 0 else None


class ResponsiveGrid(QWidget):
    """Lays children out in as many columns as fit ``min_item_width``."""

    def __init__(self, min_item_width: int = 210, spacing: int = 12, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._items: List[QWidget] = []
        self._min = min_item_width
        self._cols = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(spacing)

    def add(self, widget: QWidget) -> None:
        self._items.append(widget)
        self._relayout(force=True)

    def _relayout(self, force: bool = False) -> None:
        cols = max(1, min(len(self._items) or 1, self.width() // self._min))
        if cols == self._cols and not force:
            return
        self._cols = cols
        for i, w in enumerate(self._items):
            self._grid.addWidget(w, i // cols, i % cols)
        for c in range(cols):
            self._grid.setColumnStretch(c, 1)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._relayout()


def page_header(title: str, subtitle: str = "") -> tuple[QVBoxLayout, QHBoxLayout]:
    """Returns (layout containing titles, row for right-aligned controls)."""
    box = QVBoxLayout()
    box.setSpacing(2)
    box.addWidget(label(title, "pageTitle"))
    if subtitle:
        box.addWidget(label(subtitle, "pageSub"))
    row = QHBoxLayout()
    row.setSpacing(10)
    row.addLayout(box, 1)
    return box, row


def hbox(*widgets: QWidget, spacing: int = 8, stretch_end: bool = False) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        lay.addWidget(w)
    if stretch_end:
        lay.addStretch(1)
    return lay
