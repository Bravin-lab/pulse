"""Colour palettes and the application stylesheet."""
from __future__ import annotations

import sys
from typing import Dict

from PySide6.QtGui import QColor

DARK: Dict[str, str] = dict(
    bg="#080D18", bg2="#0D1625", panel="#111E30", panel2="#16263C",
    border="#1E3049", border_soft="#182840",
    accent="#43D9FF", accent2="#A56BFF", download="#43D9FF", upload="#A56BFF",
    ok="#40DCA0", warn="#FFB454", crit="#FF5F70",
    text="#E7F0FA", muted="#71859F", on_accent="#04141C", grid="#1B2C44",
)
LIGHT: Dict[str, str] = dict(
    bg="#EEF3F9", bg2="#E3EAF3", panel="#FFFFFF", panel2="#F2F6FB",
    border="#CCD8E6", border_soft="#DCE5F0",
    accent="#0A93B8", accent2="#7A3FE0", download="#0A93B8", upload="#7A3FE0",
    ok="#119B6C", warn="#CC7F0C", crit="#D3384B",
    text="#14202E", muted="#5C6F86", on_accent="#FFFFFF", grid="#DDE6F0",
)
THEMES = {"dark": DARK, "light": LIGHT}
C: Dict[str, str] = dict(DARK)
current = "dark"

FONT_UI = "Segoe UI" if sys.platform == "win32" else "Inter, Segoe UI, Helvetica Neue, Arial"
FONT_MONO = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono, Menlo, monospace"


import re
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage, QPainter, QPolygonF


def _rgba(css: str) -> str:
    """Qt style sheets read #RRGGBBAA as #AARRGGBB; convert 8-digit hex to rgba()."""
    def repl(m):
        h = m.group(1)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        a = int(m.group(2), 16)
        return f"rgba({r},{g},{b},{a})"
    return re.sub(r"#([0-9A-Fa-f]{6})([0-9A-Fa-f]{2})\b", repl, css)


def _arrow(color: str, direction: str) -> str:
    """Small triangle PNG for combo/spin-box arrows (written once per colour)."""
    folder = Path(tempfile.gettempdir()) / "pulse_ui"
    folder.mkdir(exist_ok=True)
    path = folder / f"arrow_{direction}_{color.lstrip('#')}.png"
    if not path.exists():
        img = QImage(20, 20, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        pts = [(4, 7), (16, 7), (10, 14)] if direction == "down" else [(4, 14), (16, 14), (10, 7)]
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        p.end()
        img.save(str(path))
    return path.as_posix()


def set_theme(name: str) -> None:
    global current
    current = name if name in THEMES else "dark"
    C.clear()
    C.update(THEMES[current])


def qcolor(key: str, alpha: int = 255) -> QColor:
    col = QColor(C.get(key, key))
    col.setAlpha(alpha)
    return col


def state_color(state: str) -> str:
    return {"ok": C["ok"], "warn": C["warn"], "warning": C["warn"], "crit": C["crit"],
            "critical": C["crit"], "info": C["accent"], "unknown": C["muted"]}.get(state, C["muted"])


def stylesheet() -> str:
    c = C
    arrows = {k: _arrow(c['muted'], k) for k in ('up', 'down')}
    return _rgba(f"""
* {{ font-family: {FONT_UI}; font-size: 13px; color: {c['text']}; outline: none; }}
QMainWindow, QWidget#root, QStackedWidget, QWidget#page {{ background: {c['bg']}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QWidget#sidebar {{ background: {c['bg2']}; border-right: 1px solid {c['border_soft']}; }}
QWidget#statusbar {{ background: {c['bg2']}; border-top: 1px solid {c['border_soft']}; }}
QFrame#panel {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px; }}
QFrame#panelInner {{ background: {c['panel2']}; border: 1px solid {c['border_soft']}; border-radius: 8px; }}
QFrame#toast {{ background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 10px; }}
QLabel {{ background: transparent; }}
QLabel#pageTitle {{ font-size: 22px; font-weight: 600; }}
QLabel#pageSub, QLabel#muted {{ color: {c['muted']}; }}
QLabel#panelTitle {{ font-size: 11px; font-weight: 600; color: {c['muted']}; letter-spacing: 1px; }}
QLabel#cardValue {{ font-size: 26px; font-weight: 600; }}
QLabel#cardUnit {{ font-size: 13px; color: {c['muted']}; }}
QLabel#logo {{ font-size: 20px; font-weight: 700; letter-spacing: 4px; color: {c['accent']}; }}
QLabel#logoSub {{ font-size: 9px; letter-spacing: 2px; color: {c['muted']}; }}
QLabel#mono {{ font-family: {FONT_MONO}; }}
QLabel#bannerWarn {{ background: {c['warn']}22; border: 1px solid {c['warn']}66; border-radius: 8px;
                     padding: 8px 10px; color: {c['warn']}; }}
QLabel#bannerCrit {{ background: {c['crit']}22; border: 1px solid {c['crit']}66; border-radius: 8px;
                     padding: 8px 10px; color: {c['crit']}; }}

QPushButton {{ background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 8px;
               padding: 6px 14px; }}
QPushButton:hover {{ border-color: {c['accent']}; }}
QPushButton:pressed {{ background: {c['bg2']}; }}
QPushButton:disabled {{ color: {c['muted']}; border-color: {c['border_soft']}; }}
QPushButton#primary {{ background: {c['accent']}; color: {c['on_accent']}; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: {c['accent']}; opacity: 0.9; }}
QPushButton#danger {{ color: {c['crit']}; border-color: {c['crit']}66; }}
QPushButton#danger:hover {{ background: {c['crit']}22; border-color: {c['crit']}; }}
QPushButton#seg {{ border-radius: 0; padding: 6px 12px; border-right-width: 0; background: {c['panel2']}; }}
QPushButton#seg[pos="first"] {{ border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}
QPushButton#seg[pos="last"] {{ border-top-right-radius: 8px; border-bottom-right-radius: 8px;
                              border-right-width: 1px; }}
QPushButton#seg:checked {{ background: {c['accent']}33; color: {c['accent']}; border-color: {c['accent']}88; }}
QPushButton#nav {{ text-align: left; padding: 10px 14px; border: none; border-radius: 10px;
                   background: transparent; color: {c['muted']}; font-size: 14px; }}
QPushButton#nav:hover {{ background: {c['panel']}; color: {c['text']}; }}
QPushButton#nav:checked {{ background: {c['accent']}22; color: {c['accent']}; font-weight: 600; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {c['bg2']}; border: 1px solid {c['border']};
    border-radius: 8px; padding: 5px 9px; selection-background-color: {c['accent']}66; min-height: 20px; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url({arrows['down']}); width: 10px; height: 10px; margin-right: 8px; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']};
    selection-background-color: {c['accent']}33; selection-color: {c['text']}; padding: 4px; outline: none; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button
    {{ border: none; width: 16px; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({arrows['up']}); width: 8px; height: 8px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({arrows['down']}); width: 8px; height: 8px; }}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid {c['border']};
    background: {c['bg2']}; }}
QCheckBox::indicator:hover {{ border-color: {c['accent']}; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; }}

QTableView {{ background: {c['panel']}; alternate-background-color: {c['panel2']}; border: 1px solid {c['border']};
    border-radius: 10px; gridline-color: transparent; selection-background-color: {c['accent']}33;
    selection-color: {c['text']}; }}
QTableView::item {{ padding: 3px 8px; border: none; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {c['bg2']}; color: {c['muted']}; border: none; border-bottom: 1px solid {c['border']};
    padding: 7px 8px; font-weight: 600; font-size: 11px; }}
QTableCornerButton::section {{ background: {c['bg2']}; border: none; }}
QListWidget {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 4px; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {c['accent']}33; color: {c['text']}; }}
QPlainTextEdit, QTextEdit {{ background: {c['bg2']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 6px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: {c['muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: {c['panel2']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px 6px; }}
QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; padding: 6px; border-radius: 8px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: {c['accent']}33; }}
QMenu::item:disabled {{ color: {c['muted']}; }}
QMenu::separator {{ height: 1px; background: {c['border_soft']}; margin: 5px 4px; }}
QMessageBox, QDialog {{ background: {c['panel']}; }}
QSplitter::handle {{ background: transparent; }}
""")
