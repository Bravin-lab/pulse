"""Sortable table with raw-value sorting, per-column colours and selection retention."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Hashable, List, Optional, Sequence

from PySide6.QtCore import (QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView

SORT_ROLE = Qt.ItemDataRole.UserRole + 1


@dataclass
class Column:
    title: str
    numeric: bool = False
    fmt: Optional[Callable[[Any], str]] = None
    color: Optional[Callable[[Any], Optional[str]]] = None   # value -> hex colour
    align_right: bool = False
    width: Optional[int] = None


class _Model(QAbstractTableModel):
    def __init__(self, columns: Sequence[Column]):
        super().__init__()
        self.columns = list(columns)
        self.rows: List[Sequence[Any]] = []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section].title
        return None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        col = self.columns[index.column()]
        value = self.rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            if col.fmt:
                return col.fmt(value)
            return "—" if value is None else str(value)
        if role == SORT_ROLE:
            if col.numeric:
                return -1.0 if value is None else float(value)
            return "" if value is None else str(value).lower()
        if role == Qt.ItemDataRole.ForegroundRole and col.color:
            hexcol = col.color(value)
            return QColor(hexcol) if hexcol else None
        if role == Qt.ItemDataRole.TextAlignmentRole and (col.numeric or col.align_right):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def replace(self, rows: List[Sequence[Any]]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class DataTable(QTableView):
    row_selected = Signal(object)        # the raw row (or None)

    def __init__(self, columns: Sequence[Column], key: Optional[Callable[[Sequence[Any]], Hashable]] = None,
                 parent=None):
        super().__init__(parent)
        self._model = _Model(columns)
        self._proxy = QSortFilterProxyModel(self)
        self._proxy.setSourceModel(self._model)
        self._proxy.setSortRole(SORT_ROLE)
        self.setModel(self._proxy)
        self._key = key
        self.setSortingEnabled(True)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(28)
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setHighlightSections(False)
        for i, c in enumerate(columns):
            self.setColumnWidth(i, c.width or 110)
        self._selected_key: Optional[Hashable] = None
        self.selectionModel().selectionChanged.connect(self._on_selection)

    def _on_selection(self, *_):
        row = self.selected_row()
        self._selected_key = self._key(row) if (row is not None and self._key) else None
        self.row_selected.emit(row)

    def selected_row(self) -> Optional[Sequence[Any]]:
        idx = self.selectionModel().currentIndex()
        sel = self.selectionModel().selectedRows()
        if sel:
            idx = sel[0]
        elif not idx.isValid() or not self.selectionModel().isSelected(idx):
            return None
        return self._model.rows[self._proxy.mapToSource(idx).row()]

    def set_rows(self, rows: List[Sequence[Any]]) -> None:
        """Replace content while keeping sort order, scroll position and selection."""
        scroll = self.verticalScrollBar().value()
        wanted = self._selected_key
        self.selectionModel().blockSignals(True)
        self._model.replace(rows)
        self.selectionModel().blockSignals(False)
        if wanted is not None and self._key:
            for r, row in enumerate(rows):
                if self._key(row) == wanted:
                    idx = self._proxy.mapFromSource(self._model.index(r, 0))
                    self.selectionModel().select(idx, self.selectionModel().SelectionFlag.ClearAndSelect
                                                 | self.selectionModel().SelectionFlag.Rows)
                    break
        self.verticalScrollBar().setValue(scroll)

    def row_count(self) -> int:
        return len(self._model.rows)

    def rows(self) -> List[Sequence[Any]]:
        return self._model.rows
