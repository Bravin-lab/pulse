"""Human-readable formatting helpers (no Qt dependency)."""
from __future__ import annotations

import math
import time
from typing import Optional, Sequence

SPEED_UNITS = ("B/s", "KB/s", "MB/s", "GB/s")
BYTE_UNITS = ("B", "KB", "MB", "GB", "TB")
UNAVAILABLE = "—"


def _decimals(value: float) -> int:
    if value < 10:
        return 2
    if value < 100:
        return 1
    return 0


def split_speed(bps: Optional[float]) -> tuple[str, str]:
    """Return (number, unit) for a bytes-per-second value (1 KB = 1024 B)."""
    if bps is None or bps != bps:
        return UNAVAILABLE, ""
    bps = max(0.0, float(bps))
    idx = 0
    while bps >= 1024 and idx < len(SPEED_UNITS) - 1:
        bps /= 1024
        idx += 1
    if idx == 0:
        return f"{bps:.0f}", SPEED_UNITS[0]
    return f"{bps:.{_decimals(bps)}f}", SPEED_UNITS[idx]


def format_speed(bps: Optional[float]) -> str:
    num, unit = split_speed(bps)
    return f"{num} {unit}".strip()


def split_bytes(n: Optional[float]) -> tuple[str, str]:
    if n is None or n != n:
        return UNAVAILABLE, ""
    n = max(0.0, float(n))
    idx = 0
    while n >= 1024 and idx < len(BYTE_UNITS) - 1:
        n /= 1024
        idx += 1
    if idx == 0:
        return f"{n:.0f}", BYTE_UNITS[0]
    return f"{n:.{_decimals(n)}f}", BYTE_UNITS[idx]


def format_bytes(n: Optional[float]) -> str:
    num, unit = split_bytes(n)
    return f"{num} {unit}".strip()


def format_ms(ms: Optional[float]) -> str:
    if ms is None or ms != ms:
        return UNAVAILABLE
    if ms < 10:
        return f"{ms:.1f} ms"
    return f"{ms:.0f} ms"


def format_percent(p: Optional[float], decimals: int = 1) -> str:
    if p is None or p != p:
        return UNAVAILABLE
    return f"{p:.{decimals}f}%"


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None or seconds != seconds:
        return UNAVAILABLE
    s = int(max(0, seconds))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return f"{d}d {h:02d}h"
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def format_clock(ts: float, with_date: bool = False) -> str:
    t = time.localtime(ts)
    return time.strftime("%Y-%m-%d %H:%M:%S" if with_date else "%H:%M:%S", t)


def format_window(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


# --- axis helpers -----------------------------------------------------------

_BIN_STEPS = (1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024)
_MS_STEPS = (20, 40, 80, 100, 200, 400, 800, 1000, 2000, 4000, 8000, 16000)


def nice_binary_max(value: float, floor: float = 16 * 1024) -> float:
    """Round up to a clean axis maximum for byte-based quantities.

    Candidates are powers of two inside each 1024-based unit so that quarter
    gridlines land on clean numbers (e.g. 8 MB/s -> 2, 4, 6, 8).
    """
    value = max(value, floor)
    exp = min(max(int(math.log(value, 1024)), 0), 4)
    scale = 1024 ** exp
    scaled = value / scale
    for step in _BIN_STEPS:
        if scaled <= step:
            return step * scale
    return 1024 * scale


def nice_ms_max(value: float, floor: float = 20.0) -> float:
    value = max(value, floor)
    for step in _MS_STEPS:
        if value <= step:
            return float(step)
    return float(math.ceil(value / 1000) * 1000)


def nice_time_step(span_seconds: float, target_ticks: int = 6) -> float:
    steps: Sequence[float] = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800,
                              3600, 7200, 10800, 21600, 43200, 86400, 172800,
                              604800)
    raw = span_seconds / max(1, target_ticks)
    for s in steps:
        if s >= raw:
            return float(s)
    return float(steps[-1])
