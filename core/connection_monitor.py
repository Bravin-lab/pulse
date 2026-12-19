"""Active connection snapshots (psutil.net_connections) with process lookup."""
from __future__ import annotations

import socket
import time
from collections import Counter
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

import psutil
from PySide6.QtCore import Signal, Slot

from core.worker import PollingWorker

STATE_LABELS = {
    "ESTABLISHED": "Established", "LISTEN": "Listening", "TIME_WAIT": "Time-wait",
    "CLOSE_WAIT": "Close-wait", "SYN_SENT": "Syn-sent", "SYN_RECV": "Syn-recv",
    "FIN_WAIT1": "Fin-wait-1", "FIN_WAIT2": "Fin-wait-2", "LAST_ACK": "Last-ack",
    "CLOSING": "Closing", "CLOSE": "Closed", "NONE": "—", "BOUND": "Bound",
}
STATE_FILTERS = {            # filter key -> psutil status(es)
    "established": {"ESTABLISHED"},
    "listening": {"LISTEN"},
    "time_wait": {"TIME_WAIT"},
}

ACCESS_OK, ACCESS_DENIED, ACCESS_UNAVAILABLE, ACCESS_EXITED = "ok", "denied", "unavailable", "exited"


@dataclass(frozen=True)
class ConnectionInfo:
    proto: str            # TCP / UDP
    family: str           # IPv4 / IPv6
    laddr: str
    lport: int
    raddr: str
    rport: Optional[int]
    state: str            # human label
    raw_state: str
    pid: Optional[int]
    process: str          # name or an explanatory placeholder
    access: str           # ok / denied / unavailable / exited

    @property
    def key(self) -> tuple:
        return (self.proto, self.laddr, self.lport, self.raddr, self.rport, self.pid)


@dataclass
class ConnectionSnapshot:
    ts: float
    connections: List[ConnectionInfo]
    error: Optional[str] = None

    def counts(self) -> Dict[str, int]:
        return summarize(self.connections)


class ProcessResolver:
    """Caches pid -> name lookups; never raises for inaccessible processes."""

    def __init__(self, ttl: float = 30.0):
        self.ttl = ttl
        self._cache: Dict[int, Tuple[str, str, float]] = {}

    def resolve(self, pid: Optional[int], now: Optional[float] = None) -> Tuple[str, str]:
        if pid is None:
            return "Unavailable (needs elevation)", ACCESS_UNAVAILABLE
        now = now or time.monotonic()
        hit = self._cache.get(pid)
        if hit and now - hit[2] < self.ttl:
            return hit[0], hit[1]
        try:
            name, access = psutil.Process(pid).name(), ACCESS_OK
        except psutil.AccessDenied:
            name, access = "Access denied", ACCESS_DENIED
        except psutil.NoSuchProcess:
            name, access = "Exited", ACCESS_EXITED
        except Exception:
            name, access = "Unavailable", ACCESS_UNAVAILABLE
        self._cache[pid] = (name, access, now)
        if len(self._cache) > 4096:
            self._cache = {k: v for k, v in self._cache.items() if now - v[2] < self.ttl}
        return name, access


def collect_connections(resolver: ProcessResolver) -> ConnectionSnapshot:
    try:
        raw = psutil.net_connections(kind="inet")
    except psutil.AccessDenied:
        return ConnectionSnapshot(time.time(), [], "Access denied - run PULSE elevated to list connections.")
    except Exception as exc:
        return ConnectionSnapshot(time.time(), [], f"Could not read connections: {exc}")
    out: List[ConnectionInfo] = []
    for c in raw:
        proto = "TCP" if c.type == socket.SOCK_STREAM else "UDP"
        family = "IPv6" if c.family == socket.AF_INET6 else "IPv4"
        laddr, lport = (c.laddr.ip, c.laddr.port) if c.laddr else ("", 0)
        raddr, rport = (c.raddr.ip, c.raddr.port) if c.raddr else ("", None)
        raw_state = c.status or "NONE"
        name, access = resolver.resolve(c.pid)
        out.append(ConnectionInfo(proto, family, laddr, lport, raddr, rport,
                                  STATE_LABELS.get(raw_state, raw_state.title()), raw_state,
                                  c.pid, name, access))
    return ConnectionSnapshot(time.time(), out)


def filter_connections(conns: Iterable[ConnectionInfo], protocol: Optional[str] = None,
                       state: Optional[str] = None, process: str = "", remote: str = "",
                       search: str = "") -> List[ConnectionInfo]:
    """Pure filter used by the UI. ``protocol``: TCP/UDP/None; ``state``: key of STATE_FILTERS/None."""
    process, remote, search = process.strip().lower(), remote.strip().lower(), search.strip().lower()
    wanted = STATE_FILTERS.get(state) if state else None
    out = []
    for c in conns:
        if protocol and c.proto != protocol:
            continue
        if wanted is not None and c.raw_state not in wanted:
            continue
        if process and process not in c.process.lower() and process != str(c.pid):
            continue
        if remote and remote not in c.raddr.lower():
            continue
        if search:
            hay = (f"{c.proto} {c.laddr} {c.lport} {c.raddr} {c.rport or ''} {c.state} "
                   f"{c.pid or ''} {c.process}").lower()
            if search not in hay:
                continue
        out.append(c)
    return out


def summarize(conns: Iterable[ConnectionInfo]) -> Dict[str, int]:
    cnt: Counter = Counter()
    for c in conns:
        cnt["total"] += 1
        cnt[c.proto.lower()] += 1
        if c.raw_state == "ESTABLISHED":
            cnt["established"] += 1
        elif c.raw_state == "LISTEN":
            cnt["listening"] += 1
        elif c.raw_state == "TIME_WAIT":
            cnt["time_wait"] += 1
    return dict(cnt)


def inspect_process(pid: Optional[int]) -> Dict[str, str]:
    """Details for the inspector pane. Missing data is reported, never raised."""
    if pid is None:
        return {"Process": "Unavailable - the OS did not report a process ID (elevation may be required)."}
    info: Dict[str, str] = {}
    try:
        p = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return {"Process": f"PID {pid} has exited."}
    except Exception as exc:
        return {"Process": f"Unavailable ({exc})"}
    fields = [
        ("Name", lambda: p.name()), ("Executable", lambda: p.exe() or "Unavailable"),
        ("Command line", lambda: " ".join(p.cmdline()) or "Unavailable"),
        ("User", lambda: p.username()), ("Status", lambda: p.status()),
        ("Started", lambda: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(p.create_time()))),
        ("Parent PID", lambda: str(p.ppid())),
        ("Threads", lambda: str(p.num_threads())),
    ]
    for label, fn in fields:
        try:
            info[label] = str(fn())
        except psutil.AccessDenied:
            info[label] = "Access denied (elevated rights needed)"
        except psutil.NoSuchProcess:
            info[label] = "Process exited"
        except Exception:
            info[label] = "Unavailable"
    return info


class ConnectionMonitor(PollingWorker):
    snapshot = Signal(object)

    def __init__(self, fast: float = 3.0, slow: float = 10.0):
        super().__init__(slow, "connections")
        self.fast, self.slow = fast, slow
        self.resolver = ProcessResolver()

    def set_fast(self, fast: bool) -> None:
        self._interval = self.fast if fast else self.slow
        if fast:
            self.poll_now()

    def tick(self) -> None:
        self.snapshot.emit(collect_connections(self.resolver))
