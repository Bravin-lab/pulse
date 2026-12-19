"""Vector icons drawn with QPainter so no image assets are required."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from widgets import theme


def _pen(color: QColor, w: float = 1.8) -> QPen:
    pen = QPen(color, w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _draw(name: str, p: QPainter, col: QColor) -> None:
    """All glyphs are designed on a 24x24 grid."""
    p.setPen(_pen(col))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if name == "Overview":
        path = QPainterPath(QPointF(2, 12))
        for x, y in ((6, 12), (8.5, 5), (12, 19), (15, 9), (17, 12), (22, 12)):
            path.lineTo(x, y)
        p.drawPath(path)
    elif name == "Bandwidth":
        for x, up in ((8, False), (16, True)):
            p.drawLine(QPointF(x, 5), QPointF(x, 19))
            tip, a, b = (5, 19, 19) if up else (19, 5, 5)
            p.drawLine(QPointF(x, tip), QPointF(x - 3.5, tip + (3.5 if up else -3.5)))
            p.drawLine(QPointF(x, tip), QPointF(x + 3.5, tip + (3.5 if up else -3.5)))
    elif name == "Connections":
        pts = [QPointF(5, 6), QPointF(19, 8), QPointF(12, 19)]
        p.drawLine(pts[0], pts[1]); p.drawLine(pts[1], pts[2]); p.drawLine(pts[2], pts[0])
        p.setBrush(col)
        for pt in pts:
            p.drawEllipse(pt, 2.6, 2.6)
    elif name == "Latency":
        p.drawEllipse(QPointF(12, 13.5), 8, 8)
        p.drawLine(QPointF(12, 13.5), QPointF(16, 10))
        p.drawLine(QPointF(9.5, 2.5), QPointF(14.5, 2.5))
    elif name == "Interfaces":
        p.drawRoundedRect(QRectF(3, 7, 18, 10), 2, 2)
        for x in (7, 10.5, 14, 17.5):
            p.drawLine(QPointF(x, 17), QPointF(x, 13.5))
    elif name == "History":
        p.drawEllipse(QPointF(12, 12), 9, 9)
        p.drawLine(QPointF(12, 7), QPointF(12, 12))
        p.drawLine(QPointF(12, 12), QPointF(16, 14.5))
    elif name == "Alerts":
        path = QPainterPath(QPointF(5, 17))
        path.cubicTo(6.5, 15, 7, 13, 7, 10)
        path.cubicTo(7, 6, 9.5, 4.5, 12, 4.5)
        path.cubicTo(14.5, 4.5, 17, 6, 17, 10)
        path.cubicTo(17, 13, 17.5, 15, 19, 17)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(9.5, 17.5, 5, 4), 200 * 16, 140 * 16)
    elif name == "Settings":
        for y, x in ((6, 9), (12, 15), (18, 8)):
            p.drawLine(QPointF(3, y), QPointF(21, y))
            p.setBrush(QBrush(QColor(theme.C["bg2"])))
            p.drawEllipse(QPointF(x, y), 2.6, 2.6)
            p.setBrush(Qt.BrushStyle.NoBrush)


def make_icon(name: str, color: str | QColor, size: int = 22) -> QIcon:
    col = QColor(color)
    icon = QIcon()
    for scale in (1, 2):
        px = QPixmap(size * scale, size * scale)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size * scale / 24, size * scale / 24)
        _draw(name, p, col)
        p.end()
        icon.addPixmap(px)
    return icon


def app_icon_image(size: int = 256) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0D1625"))
    p.drawRoundedRect(QRectF(s * .04, s * .04, s * .92, s * .92), s * .22, s * .22)
    p.setPen(QPen(QColor("#1E3049"), s * .02))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(s * .04, s * .04, s * .92, s * .92), s * .22, s * .22)
    pen = QPen(QColor("#43D9FF"), s * .075)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    path = QPainterPath(QPointF(s * .14, s * .52))
    for x, y in ((.32, .52), (.41, .26), (.54, .76), (.65, .40), (.71, .52), (.86, .52)):
        path.lineTo(s * x, s * y)
    p.drawPath(path)
    p.end()
    return img


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(app_icon_image(size)))
    return icon
