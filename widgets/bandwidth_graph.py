"""Custom QPainter charts: live/fixed time-series graph and a stacked bar chart.

No Qt Charts dependency. Rendering is cheap: points are decimated to the pixel
width, the repaint timer only runs while the widget is visible, live and not paused.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from utils.formatting import (format_bytes, format_ms, format_speed, format_window, nice_binary_max,
                              nice_ms_max, nice_time_step)
from widgets import theme

Point = Tuple[float, Optional[float]]


@dataclass
class Series:
    name: str
    color: str                         # theme key ("download") or hex
    points: Sequence[Point]
    fill: bool = True
    width: float = 1.8
    mark_gaps: bool = False            # draw red ticks where value is None (packet loss)


def _col(key: str, alpha: int = 255) -> QColor:
    c = QColor(theme.C.get(key, key))
    c.setAlpha(alpha)
    return c


class TimeSeriesGraph(QWidget):
    """kind: 'speed' (B/s..GB/s), 'ms' or 'bytes'."""

    def __init__(self, kind: str = "speed", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.kind = kind
        self.series: List[Series] = []
        self._snapshot: Optional[List[Series]] = None
        self.window = 60.0
        self.live = True
        self.fixed: Tuple[float, float] = (0.0, 1.0)
        self.paused = False
        self._frozen_now = 0.0
        self._ydisp = 0.0
        self._hover: Optional[QPointF] = None
        self.empty_text = "Waiting for data…"
        self.show_legend = True
        self.setMouseTracking(True)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    # ---- configuration -------------------------------------------------
    def set_series(self, series: List[Series]) -> None:
        self.series = series
        if not self.live or self.paused:
            self.update()

    def set_window(self, seconds: float) -> None:
        self.window = float(seconds)
        self.update()

    def set_live(self) -> None:
        self.live = True
        self._sync_timer()
        self.update()

    def set_fixed_range(self, t0: float, t1: float) -> None:
        self.live = False
        self.fixed = (t0, max(t1, t0 + 1))
        self._ydisp = 0.0
        self._sync_timer()
        self.update()

    def set_paused(self, paused: bool) -> None:
        if paused and not self.paused:
            self._frozen_now = time.time()
            self._snapshot = [Series(s.name, s.color, list(s.points), s.fill, s.width, s.mark_gaps)
                              for s in self.series]
        elif not paused:
            self._snapshot = None
        self.paused = paused
        self.update()

    def refresh_theme(self) -> None:
        self.update()

    # ---- helpers -------------------------------------------------------
    def _fmt(self, v: float) -> str:
        if self.kind == "ms":
            return f"{v:.0f} ms"
        return format_bytes(v) if self.kind == "bytes" else format_speed(v)

    def _nice(self, vmax: float) -> float:
        if self.kind == "ms":
            return nice_ms_max(vmax * 1.1)
        return nice_binary_max(vmax * 1.1, floor=1024 * 1024 if self.kind == "bytes" else 16 * 1024)

    def _sync_timer(self) -> None:
        if self.live and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._sync_timer()

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        self._timer.stop()

    def _tick(self) -> None:
        if not self.paused:
            self.update()

    def mouseMoveEvent(self, e) -> None:
        self._hover = e.position()
        self.update()

    def leaveEvent(self, e) -> None:
        self._hover = None
        self.update()

    @staticmethod
    def _visible(points: Sequence[Point], t0: float, t1: float) -> List[Point]:
        out: List[Point] = []
        for pt in reversed(points):                 # newest first, stop once older than the window
            if pt[0] > t1 + 1:
                continue
            if pt[0] < t0 - 2:
                break
            out.append(pt)
        out.reverse()
        return out

    @staticmethod
    def _decimate(vis: List[Point], t0: float, span: float, buckets: int) -> List[Point]:
        if len(vis) <= buckets * 1.5:
            return vis
        groups: dict = {}
        for t, v in vis:
            i = int((t - t0) / span * buckets)
            g = groups.setdefault(i, [0.0, 0, 0.0, 0])    # sum, n_valid, t_sum, n
            g[2] += t
            g[3] += 1
            if v is not None:
                g[0] += v
                g[1] += 1
        out: List[Point] = []
        for i in sorted(groups):
            s, n, ts, cnt = groups[i]
            out.append((ts / cnt, s / n if n else None))
        return out

    # ---- painting ------------------------------------------------------
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPointSizeF(max(7.5, font.pointSizeF() - 1.5))
        p.setFont(font)
        fm = p.fontMetrics()
        series = self._snapshot if (self.paused and self._snapshot is not None) else self.series
        now = self._frozen_now if self.paused else time.time()
        if self.live:
            t1 = now
            t0 = t1 - self.window
        else:
            t0, t1 = self.fixed
        span = t1 - t0

        vis_all = [(s, self._visible(s.points, t0, t1)) for s in series]
        vmax = max((v for _, vis in vis_all for _, v in vis if v is not None), default=0.0)
        target = self._nice(vmax)
        if not self.live or self._ydisp == 0.0:
            self._ydisp = target
        else:
            diff = target - self._ydisp
            self._ydisp = target if abs(diff) < target * 0.003 else self._ydisp + diff * 0.18
        ymax = self._ydisp

        labels = [self._fmt(ymax * i / 4) for i in range(5)]
        left = max(fm.horizontalAdvance(t) for t in labels) + 14
        plot = QRectF(left, 12, max(10, self.width() - left - 14), max(10, self.height() - 12 - 24))
        grid = _col("grid")
        muted = _col("muted")

        # horizontal grid + y labels
        for i in range(5):
            y = plot.bottom() - plot.height() * i / 4
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(muted)
            p.drawText(QRectF(0, y - 9, left - 8, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       labels[i])

        # vertical grid + time labels
        step = nice_time_step(span, max(3, int(plot.width() // 90)))
        if self.live:
            k = 0
            while k * step <= span:
                x = plot.right() - plot.width() * (k * step) / span
                p.setPen(QPen(grid, 1))
                p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
                p.setPen(muted)
                txt = "now" if k == 0 else f"-{format_window(k * step)}"
                p.drawText(QRectF(x - 30, plot.bottom() + 4, 60, 16), Qt.AlignmentFlag.AlignCenter, txt)
                k += 1
        else:
            offset = time.localtime(t0).tm_gmtoff
            tick = math.ceil((t0 + offset) / step) * step - offset
            fmt = "%m-%d" if step >= 86400 else ("%m-%d %H:%M" if span > 129600 else "%H:%M")
            while tick <= t1:
                x = plot.left() + plot.width() * (tick - t0) / span
                p.setPen(QPen(grid, 1))
                p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
                p.setPen(muted)
                p.drawText(QRectF(x - 40, plot.bottom() + 4, 80, 16), Qt.AlignmentFlag.AlignCenter,
                           time.strftime(fmt, time.localtime(tick)))
                tick += step

        has_data = any(vis for _, vis in vis_all)
        if not has_data:
            p.setPen(muted)
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter, self.empty_text)
            self._draw_legend(p, plot, vis_all, fm)
            return

        def to_x(t: float) -> float:
            return plot.left() + plot.width() * (t - t0) / span

        def to_y(v: float) -> float:
            return plot.bottom() - plot.height() * min(v / ymax, 1.0)

        p.save()
        p.setClipRect(plot.adjusted(-1, -4, 1, 1))
        drawn: List[Tuple[Series, List[Point]]] = []
        for s, vis in vis_all:
            vis = self._decimate(vis, t0, span, max(20, int(plot.width() / 2)))
            drawn.append((s, vis))
            col = _col(s.color)
            run: List[QPointF] = []
            runs: List[List[QPointF]] = []
            for t, v in vis:
                if v is None:
                    if len(run) > 0:
                        runs.append(run)
                    run = []
                    if s.mark_gaps:
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(_col("crit", 190))
                        p.drawRoundedRect(QRectF(to_x(t) - 1.5, plot.bottom() - 14, 3, 14), 1.5, 1.5)
                else:
                    run.append(QPointF(to_x(t), to_y(v)))
            if run:
                runs.append(run)
            for pts in runs:
                path = QPainterPath(pts[0])
                if len(pts) == 1:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(col)
                    p.drawEllipse(pts[0], 2.2, 2.2)
                    continue
                for i in range(1, len(pts) - 1):
                    mid = QPointF((pts[i].x() + pts[i + 1].x()) / 2, (pts[i].y() + pts[i + 1].y()) / 2)
                    path.quadTo(pts[i], mid)
                path.lineTo(pts[-1])
                if s.fill:
                    fill = QPainterPath(path)
                    fill.lineTo(QPointF(pts[-1].x(), plot.bottom()))
                    fill.lineTo(QPointF(pts[0].x(), plot.bottom()))
                    fill.closeSubpath()
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(_col(s.color, 34))
                    p.drawPath(fill)
                pen = QPen(col, s.width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
        p.restore()

        self._draw_legend(p, plot, vis_all, fm)
        if self._hover is not None and plot.contains(self._hover):
            self._draw_hover(p, plot, drawn, t0, span, to_x, to_y, fm)

    def _draw_legend(self, p: QPainter, plot: QRectF, vis_all, fm) -> None:
        if not self.show_legend:
            return
        x = plot.left() + 8
        for s, vis in vis_all:
            if not s.name:
                continue
            last = next((v for _, v in reversed(vis) if v is not None), None)
            text = s.name if last is None or not self.live else f"{s.name}  {self._fmt(last)}"
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_col(s.color))
            p.drawEllipse(QPointF(x + 4, plot.top() + 11), 4, 4)
            p.setPen(_col("text"))
            w = fm.horizontalAdvance(text)
            p.drawText(QPointF(x + 14, plot.top() + 15), text)
            x += w + 34

    def _draw_hover(self, p: QPainter, plot: QRectF, drawn, t0: float, span: float, to_x, to_y, fm) -> None:
        hx = self._hover.x()
        t_at = t0 + (hx - plot.left()) / plot.width() * span
        p.setPen(QPen(_col("muted", 120), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(hx, plot.top()), QPointF(hx, plot.bottom()))
        lines: List[Tuple[str, str]] = []
        for s, vis in drawn:
            cands = [pt for pt in vis if pt[1] is not None]
            if not cands:
                continue
            t, v = min(cands, key=lambda pt: abs(pt[0] - t_at))
            if abs(to_x(t) - hx) > 40:
                continue
            p.setPen(QPen(_col(s.color), 2))
            p.setBrush(_col("panel"))
            p.drawEllipse(QPointF(to_x(t), to_y(v)), 3.5, 3.5)
            lines.append((s.color, f"{s.name}: {self._fmt(v)}" if s.name else self._fmt(v)))
        stamp = time.strftime("%H:%M:%S" if span < 86400 else "%m-%d %H:%M", time.localtime(t_at))
        rows = [("muted", stamp)] + lines
        w = max(fm.horizontalAdvance(t) for _, t in rows) + 20
        h = len(rows) * (fm.height() + 3) + 10
        bx = hx + 12 if hx + 12 + w < plot.right() else hx - 12 - w
        box = QRectF(bx, plot.top() + 22, w, h)
        p.setPen(QPen(_col("border"), 1))
        p.setBrush(_col("panel2", 245))
        p.drawRoundedRect(box, 6, 6)
        y = box.top() + 5 + fm.ascent()
        for color, text in rows:
            p.setPen(_col(color if color == "muted" else "text"))
            p.drawText(QPointF(box.left() + 10, y), text)
            y += fm.height() + 3


class BarChart(QWidget):
    """Stacked bars (download + upload bytes) with hover details."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.data: List[Tuple[str, float, float]] = []
        self._hover: Optional[QPointF] = None
        self.empty_text = "No data for this range yet."
        self.setMouseTracking(True)
        self.setMinimumHeight(150)

    def set_data(self, data: Sequence[Tuple[str, float, float]]) -> None:
        self.data = list(data)
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._hover = e.position()
        self.update()

    def leaveEvent(self, e) -> None:
        self._hover = None
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPointSizeF(max(7.5, font.pointSizeF() - 1.5))
        p.setFont(font)
        fm = p.fontMetrics()
        muted, grid = _col("muted"), _col("grid")
        total_max = max((a + b for _, a, b in self.data), default=0.0)
        if total_max <= 0:
            p.setPen(muted)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.empty_text)
            return
        ymax = nice_binary_max(total_max * 1.05, floor=1024 * 1024)
        labels = [format_bytes(ymax * i / 4) for i in range(5)]
        left = max(fm.horizontalAdvance(t) for t in labels) + 14
        plot = QRectF(left, 8, max(10, self.width() - left - 10), max(10, self.height() - 8 - 22))
        for i in range(5):
            y = plot.bottom() - plot.height() * i / 4
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(muted)
            p.drawText(QRectF(0, y - 9, left - 8, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       labels[i])
        n = len(self.data)
        slot = plot.width() / n
        bar_w = max(2.0, min(34.0, slot * 0.64))
        every = max(1, int(math.ceil((fm.horizontalAdvance(self.data[0][0]) + 10) / slot)))
        hovered = None
        for i, (lab, down, up) in enumerate(self.data):
            cx = plot.left() + slot * (i + 0.5)
            hd, hu = plot.height() * down / ymax, plot.height() * up / ymax
            x = cx - bar_w / 2
            if self._hover is not None and abs(self._hover.x() - cx) <= slot / 2 and plot.contains(self._hover):
                hovered = i
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_col("accent", 18))
                p.drawRect(QRectF(cx - slot / 2, plot.top(), slot, plot.height()))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_col("download"))
            p.drawRoundedRect(QRectF(x, plot.bottom() - hd, bar_w, max(hd, 0)), 2, 2) if down > 0 else None
            p.setBrush(_col("upload"))
            p.drawRoundedRect(QRectF(x, plot.bottom() - hd - hu, bar_w, max(hu, 0)), 2, 2) if up > 0 else None
            if i % every == 0:
                p.setPen(muted)
                p.drawText(QRectF(cx - slot * every / 2, plot.bottom() + 4, slot * every, 16),
                           Qt.AlignmentFlag.AlignCenter, lab)
        if hovered is not None:
            lab, down, up = self.data[hovered]
            rows = [("muted", lab), ("download", f"Download: {format_bytes(down)}"),
                    ("upload", f"Upload: {format_bytes(up)}")]
            w = max(fm.horizontalAdvance(t) for _, t in rows) + 20
            h = len(rows) * (fm.height() + 3) + 10
            hx = self._hover.x()
            bx = hx + 14 if hx + 14 + w < plot.right() else hx - 14 - w
            box = QRectF(bx, plot.top() + 4, w, h)
            p.setPen(QPen(_col("border"), 1))
            p.setBrush(_col("panel2", 245))
            p.drawRoundedRect(box, 6, 6)
            y = box.top() + 5 + fm.ascent()
            for color, text in rows:
                p.setPen(_col(color if color == "muted" else "text"))
                p.drawText(QPointF(box.left() + 10, y), text)
                y += fm.height() + 3
