"""Queries and write-buffers for historical data.

``SampleBuffer`` / ``LatencyBuffer`` aggregate live measurements in memory so the
database is written once per bucket (default 10 s / 30 s) instead of every frame.
"""
from __future__ import annotations

import csv
import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from storage.database import Database

AGGREGATE = "ALL"
PERIOD_FORMATS = {
    "day": "%Y-%m-%d",
    "week": "%Y-W%W",       # Monday-based week number
    "month": "%Y-%m",
}
CLOSING_EVENTS = ("connectivity_restored", "monitor_stopped", "monitor_started")


# --------------------------------------------------------------------------- buffers

class SampleBuffer:
    """Aggregates per-tick rates into one row per interface per bucket."""

    def __init__(self, bucket_seconds: float = 10.0):
        self.bucket = bucket_seconds
        self._reset()

    def _reset(self) -> None:
        self._start: Optional[float] = None
        self._acc: Dict[str, dict] = {}

    def add(self, ts: float, dt: float, rates: Dict[str, Tuple[float, float, int, int, int, int]]
            ) -> List[tuple]:
        """``rates``: name -> (down_bps, up_bps, rx_delta, tx_delta, rx_total, tx_total).

        Returns rows to insert when a bucket completed (otherwise an empty list).
        """
        if self._start is None:
            self._start = ts - dt
        for name, (down, up, rxd, txd, rxt, txt) in rates.items():
            a = self._acc.setdefault(name, dict(pd=0.0, pu=0.0, rx=0, tx=0, rxt=0, txt=0))
            a["pd"] = max(a["pd"], down)
            a["pu"] = max(a["pu"], up)
            a["rx"] += rxd
            a["tx"] += txd
            a["rxt"], a["txt"] = rxt, txt
        if ts - self._start >= self.bucket:
            return self.flush(ts)
        return []

    def flush(self, ts: Optional[float] = None) -> List[tuple]:
        if self._start is None:
            return []
        ts = ts or time.time()
        span = max(ts - self._start, 0.001)
        rows = []
        for name, a in self._acc.items():
            if name != AGGREGATE and a["rx"] == 0 and a["tx"] == 0:
                continue                               # skip idle interfaces
            rows.append((ts, name, a["rx"] / span, a["tx"] / span, a["pd"], a["pu"],
                         a["rx"], a["tx"], a["rxt"], a["txt"]))
        self._reset()
        return rows


class LatencyBuffer:
    def __init__(self, bucket_seconds: float = 30.0):
        self.bucket = bucket_seconds
        self._acc: Dict[str, dict] = {}
        self._start: Optional[float] = None

    def add(self, ts: float, target: str, host: str, ms: Optional[float]) -> List[tuple]:
        if self._start is None:
            self._start = ts
        a = self._acc.setdefault(target, dict(host=host, vals=[], sent=0, lost=0))
        a["host"] = host
        a["sent"] += 1
        if ms is None:
            a["lost"] += 1
        else:
            a["vals"].append(ms)
        return self.flush(ts) if ts - self._start >= self.bucket else []

    def flush(self, ts: Optional[float] = None) -> List[tuple]:
        ts = ts or time.time()
        rows = []
        for target, a in self._acc.items():
            v = a["vals"]
            rows.append((ts, target, a["host"], sum(v) / len(v) if v else None,
                         min(v) if v else None, max(v) if v else None, a["sent"], a["lost"]))
        self._acc, self._start = {}, None
        return rows


# ------------------------------------------------------------------------ repository

class Repository:
    def __init__(self, db: Database):
        self.db = db

    # ---- writes ---------------------------------------------------------
    def insert_samples(self, rows: Sequence[tuple]) -> None:
        if rows:
            with self.db.conn as c:
                c.executemany("INSERT INTO samples VALUES (?,?,?,?,?,?,?,?,?,?)", rows)

    def insert_latency(self, rows: Sequence[tuple]) -> None:
        if rows:
            with self.db.conn as c:
                c.executemany("INSERT INTO latency VALUES (?,?,?,?,?,?,?,?)", rows)

    def insert_event(self, ts: float, kind: str, severity: str, message: str,
                     data: Optional[dict] = None) -> None:
        with self.db.conn as c:
            c.execute("INSERT INTO events(ts,kind,severity,message,data) VALUES (?,?,?,?,?)",
                      (ts, kind, severity, message, json.dumps(data) if data else None))

    # ---- reads ----------------------------------------------------------
    def query_samples(self, start: float, end: float, iface: str = AGGREGATE,
                      max_points: int = 600) -> List[tuple]:
        """Down-sampled (ts, down_bps, up_bps, peak_down, peak_up) rows."""
        span = max(end - start, 1.0)
        bucket = max(span / max_points, 1.0)
        rows = self.db.conn.execute(
            "SELECT CAST(ts/? AS INTEGER) AS b, AVG(ts), AVG(down_bps), AVG(up_bps),"
            " MAX(peak_down), MAX(peak_up) FROM samples"
            " WHERE iface=? AND ts BETWEEN ? AND ? GROUP BY b ORDER BY b",
            (bucket, iface, start, end)).fetchall()
        return [(r[1], r[2], r[3], r[4], r[5]) for r in rows]

    def query_latency(self, start: float, end: float, target: Optional[str] = None
                      ) -> List[tuple]:
        sql = "SELECT ts,target,host,avg_ms,min_ms,max_ms,sent,lost FROM latency WHERE ts BETWEEN ? AND ?"
        args: list = [start, end]
        if target:
            sql += " AND target=?"
            args.append(target)
        return [tuple(r) for r in self.db.conn.execute(sql + " ORDER BY ts", args)]

    def query_events(self, start: float = 0, end: Optional[float] = None,
                     kinds: Optional[Iterable[str]] = None, limit: int = 500) -> List[dict]:
        sql = "SELECT id,ts,kind,severity,message,data FROM events WHERE ts>=? AND ts<=?"
        args: list = [start, end if end is not None else time.time() + 1]
        if kinds:
            kinds = list(kinds)
            sql += f" AND kind IN ({','.join('?' * len(kinds))})"
            args += kinds
        sql += " ORDER BY ts DESC LIMIT ?"
        args.append(limit)
        out = []
        for r in self.db.conn.execute(sql, args):
            d = dict(r)
            d["data"] = json.loads(d["data"]) if d["data"] else None
            out.append(d)
        return out

    def interfaces(self) -> List[str]:
        rows = self.db.conn.execute("SELECT DISTINCT iface FROM samples ORDER BY iface").fetchall()
        names = [r[0] for r in rows]
        return [AGGREGATE] + [n for n in names if n != AGGREGATE]

    def data_range(self) -> Tuple[Optional[float], Optional[float]]:
        r = self.db.conn.execute("SELECT MIN(ts), MAX(ts) FROM samples").fetchone()
        return r[0], r[1]

    def usage_summary(self, period: str, start: float = 0, end: Optional[float] = None,
                      limit: int = 60) -> List[dict]:
        fmt = PERIOD_FORMATS[period]
        end = end if end is not None else time.time() + 1
        rows = self.db.conn.execute(
            f"SELECT strftime('{fmt}', ts, 'unixepoch', 'localtime') AS k, MIN(ts), MAX(ts),"
            " SUM(rx_delta), SUM(tx_delta), MAX(peak_down), MAX(peak_up), AVG(down_bps), AVG(up_bps)"
            " FROM samples WHERE iface=? AND ts BETWEEN ? AND ? GROUP BY k ORDER BY k DESC LIMIT ?",
            (AGGREGATE, start, end, limit)).fetchall()
        result = []
        for r in rows:
            up = self.uptime_estimate(r[1], r[2])
            result.append(dict(key=r[0], first_ts=r[1], last_ts=r[2], rx=r[3] or 0, tx=r[4] or 0,
                               peak_down=r[5] or 0, peak_up=r[6] or 0,
                               avg_down=r[7] or 0, avg_up=r[8] or 0, uptime=up["uptime_pct"]))
        return result

    def peak_analysis(self, start: float, end: float) -> dict:
        c = self.db.conn
        d = c.execute("SELECT peak_down, ts FROM samples WHERE iface=? AND ts BETWEEN ? AND ?"
                      " ORDER BY peak_down DESC LIMIT 1", (AGGREGATE, start, end)).fetchone()
        u = c.execute("SELECT peak_up, ts FROM samples WHERE iface=? AND ts BETWEEN ? AND ?"
                      " ORDER BY peak_up DESC LIMIT 1", (AGGREGATE, start, end)).fetchone()
        hours = c.execute(
            "SELECT CAST(strftime('%H', ts, 'unixepoch', 'localtime') AS INTEGER) AS h,"
            " SUM(rx_delta), SUM(tx_delta) FROM samples WHERE iface=? AND ts BETWEEN ? AND ?"
            " GROUP BY h", (AGGREGATE, start, end)).fetchall()
        profile = [[0, 0] for _ in range(24)]
        for h, rx, tx in hours:
            profile[h] = [rx or 0, tx or 0]
        busiest = max(range(24), key=lambda h: sum(profile[h])) if hours else None
        return dict(peak_down=(d[0], d[1]) if d else None, peak_up=(u[0], u[1]) if u else None,
                    hourly=profile, busiest_hour=busiest)

    # ---- uptime ---------------------------------------------------------
    def _monitored_intervals(self, start: float, end: float) -> List[Tuple[float, float]]:
        """Time spans in which PULSE was running (so app-off time is not 'downtime')."""
        c = self.db.conn
        ev = c.execute("SELECT ts, kind FROM events WHERE kind IN ('monitor_started','monitor_stopped')"
                       " AND ts<=? ORDER BY ts", (end,)).fetchall()
        spans: List[Tuple[float, float]] = []
        open_start: Optional[float] = None
        for ts, kind in ev:
            if kind == "monitor_started":
                if open_start is not None:                   # previous run crashed
                    last = c.execute("SELECT MAX(ts) FROM samples WHERE ts BETWEEN ? AND ?",
                                     (open_start, ts)).fetchone()[0]
                    spans.append((open_start, last or open_start))
                open_start = ts
            elif open_start is not None:
                spans.append((open_start, ts))
                open_start = None
        if open_start is not None:
            spans.append((open_start, end))
        clipped = [(max(s, start), min(e, end)) for s, e in spans if min(e, end) > max(s, start)]
        return clipped

    def _outages(self, start: float, end: float) -> List[Tuple[float, float]]:
        c = self.db.conn
        prior = c.execute("SELECT kind FROM events WHERE ts<? AND kind IN"
                          " ('connectivity_lost','connectivity_restored','monitor_stopped','monitor_started')"
                          " ORDER BY ts DESC LIMIT 1", (start,)).fetchone()
        lost_at: Optional[float] = start if prior and prior[0] == "connectivity_lost" else None
        outages = []
        for ts, kind in c.execute(
                "SELECT ts, kind FROM events WHERE ts BETWEEN ? AND ? AND kind IN"
                " ('connectivity_lost','connectivity_restored','monitor_stopped','monitor_started')"
                " ORDER BY ts", (start, end)):
            if kind == "connectivity_lost":
                if lost_at is None:
                    lost_at = ts
            elif lost_at is not None:
                outages.append((lost_at, ts))
                lost_at = None
        if lost_at is not None:
            outages.append((lost_at, end))
        return outages

    def uptime_estimate(self, start: float, end: float) -> dict:
        """Estimated connectivity uptime while PULSE was running."""
        monitored = sum(e - s for s, e in self._monitored_intervals(start, end))
        outages = self._outages(start, end)
        down = sum(e - s for s, e in outages)
        pct = max(0.0, 100.0 * (1 - down / monitored)) if monitored > 0 else None
        return dict(uptime_pct=pct, outages=len(outages), downtime_s=down,
                    longest_s=max((e - s for s, e in outages), default=0.0), monitored_s=monitored)

    # ---- maintenance ----------------------------------------------------
    def purge(self, retention_days: int, now: Optional[float] = None) -> int:
        cutoff = (now or time.time()) - retention_days * 86400
        removed = 0
        with self.db.conn as c:
            for table in ("samples", "latency", "events"):
                removed += c.execute(f"DELETE FROM {table} WHERE ts<?", (cutoff,)).rowcount
        return removed

    def clear_all(self) -> None:
        with self.db.conn as c:
            for table in ("samples", "latency", "events"):
                c.execute(f"DELETE FROM {table}")
        self.db.conn.execute("VACUUM")

    # ---- export ---------------------------------------------------------
    def export_csv(self, kind: str, path: str | Path, start: float = 0,
                   end: Optional[float] = None, iface: Optional[str] = None) -> int:
        end = end if end is not None else time.time() + 1
        iso = lambda ts: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
        c = self.db.conn
        if kind == "bandwidth":
            header = ["timestamp", "interface", "download_bytes_per_s", "upload_bytes_per_s",
                      "peak_download_bytes_per_s", "peak_upload_bytes_per_s", "bytes_received",
                      "bytes_sent", "total_bytes_received", "total_bytes_sent"]
            sql, args = "SELECT * FROM samples WHERE ts BETWEEN ? AND ?", [start, end]
            if iface:
                sql += " AND iface=?"
                args.append(iface)
            cursor = c.execute(sql + " ORDER BY ts", args)
        elif kind == "latency":
            header = ["timestamp", "target", "host", "avg_ms", "min_ms", "max_ms", "probes_sent", "probes_lost"]
            cursor = c.execute("SELECT * FROM latency WHERE ts BETWEEN ? AND ? ORDER BY ts", (start, end))
        elif kind == "events":
            header = ["timestamp", "kind", "severity", "message"]
            cursor = c.execute("SELECT ts,kind,severity,message FROM events WHERE ts BETWEEN ? AND ?"
                               " ORDER BY ts", (start, end))
        else:
            raise ValueError(f"unknown export kind: {kind}")
        count = 0
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh)
            writer.writerow(header)
            for row in cursor:
                row = list(row)
                row[0] = iso(row[0])
                writer.writerow(row)
                count += 1
        return count
