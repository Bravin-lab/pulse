"""Network helpers: default route, interface classification and host probing.

Probing never needs administrator rights: ICMP uses the Windows IcmpSendEcho
API (not raw sockets), with a TCP-connect fallback for hosts that block ICMP.
"""
from __future__ import annotations

import ctypes
import errno
import ipaddress
import re
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Iterable, Optional, Tuple

from utils.windows_utils import CREATE_NO_WINDOW, is_windows

# --- default route ----------------------------------------------------------

_ROUTE_RE = re.compile(
    r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+)", re.M)


def parse_route_print(text: str) -> Optional[Tuple[str, str]]:
    """Parse ``route print -4`` output -> (gateway, interface_ip) with lowest metric."""
    best = None
    for gw, ifaddr, metric in _ROUTE_RE.findall(text):
        if best is None or int(metric) < best[2]:
            best = (gw, ifaddr, int(metric))
    return (best[0], best[1]) if best else None


def _read_linux_default_route() -> Optional[Tuple[str, str]]:
    try:
        with open("/proc/net/route") as fh:
            next(fh)
            for line in fh:
                parts = line.split()
                if len(parts) > 2 and parts[1] == "00000000" and int(parts[3], 16) & 2:
                    gw = socket.inet_ntoa(struct.pack("<L", int(parts[2], 16)))
                    return gw, ""
    except (OSError, StopIteration, ValueError):
        pass
    return None


def get_default_route() -> Optional[Tuple[str, str]]:
    """(gateway, local interface IP) of the preferred IPv4 default route."""
    if is_windows():
        try:
            out = subprocess.run(["route", "print", "-4", "0.0.0.0"], capture_output=True,
                                 text=True, timeout=5, creationflags=CREATE_NO_WINDOW).stdout
            return parse_route_print(out)
        except Exception:
            return None
    return _read_linux_default_route()


# --- interface classification -----------------------------------------------

_VIRTUAL_HINTS = ("vethernet", "virtual", "vmware", "vmnet", "vbox", "virtualbox", "hyper-v",
                  "tap-", "tap ", "tun", "wsl", "docker", "veth", "br-", "bluetooth", "vpn",
                  "wireguard", "tailscale", "zerotier", "npcap", "pseudo", "teredo", "isatap",
                  "6to4", "loopback")
_WIFI_HINTS = ("wi-fi", "wifi", "wlan", "wireless", "802.11", "wlp")
_ETH_HINTS = ("ethernet", "eth", "lan", "enp", "eno", "ens", "local area")


def classify_interface(name: str, ipv4: Optional[str] = None) -> str:
    """Returns Loopback / Wi-Fi / Ethernet / Virtual / Other."""
    low = name.lower()
    if "loopback" in low or low == "lo" or (ipv4 and ipv4.startswith("127.")):
        return "Loopback"
    if any(h in low for h in _VIRTUAL_HINTS):
        return "Virtual"
    if any(h in low for h in _WIFI_HINTS):
        return "Wi-Fi"
    if any(h in low for h in _ETH_HINTS):
        return "Ethernet"
    return "Other"


def is_valid_host(host: str) -> bool:
    host = host.strip()
    if not host or len(host) > 253:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    return bool(re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9\-]{0,61}[A-Za-z0-9])?"
                             r"(\.[A-Za-z0-9]([A-Za-z0-9\-]{0,61}[A-Za-z0-9])?)*", host))


# --- probing ----------------------------------------------------------------

@dataclass
class ProbeResult:
    ok: bool
    ms: Optional[float]
    method: str            # "icmp", "tcp" or "none"
    message: str
    icmp_blocked: bool = False


_ICMP_STATUS = {
    11001: "buffer too small", 11002: "destination network unreachable",
    11003: "destination host unreachable", 11004: "destination protocol unreachable",
    11005: "destination port unreachable", 11010: "request timed out",
    11013: "TTL expired in transit", 11050: "general failure",
}


class _IcmpEchoReply(ctypes.Structure):
    _fields_ = [("Address", ctypes.c_uint32), ("Status", ctypes.c_uint32),
                ("RoundTripTime", ctypes.c_uint32), ("DataSize", ctypes.c_ushort),
                ("Reserved", ctypes.c_ushort), ("Data", ctypes.c_void_p),
                ("Ttl", ctypes.c_ubyte), ("Tos", ctypes.c_ubyte), ("Flags", ctypes.c_ubyte),
                ("OptionsSize", ctypes.c_ubyte), ("OptionsData", ctypes.c_void_p)]


_icmp_local = threading.local()
_PAYLOAD = b"PULSE-network-observatory!"  # 26 bytes


def _icmp_handle():
    handle = getattr(_icmp_local, "handle", None)
    if handle is None:
        lib = ctypes.WinDLL("iphlpapi", use_last_error=True)
        lib.IcmpCreateFile.restype = ctypes.c_void_p
        lib.IcmpSendEcho.restype = ctypes.c_uint32
        lib.IcmpSendEcho.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p,
                                     ctypes.c_ushort, ctypes.c_void_p, ctypes.c_void_p,
                                     ctypes.c_uint32, ctypes.c_uint32]
        lib.IcmpCloseHandle.argtypes = [ctypes.c_void_p]
        handle = lib.IcmpCreateFile()
        _icmp_local.lib, _icmp_local.handle = lib, handle
    return _icmp_local.lib, handle


def resolve_ipv4(host: str) -> Optional[str]:
    try:
        return socket.getaddrinfo(host, None, socket.AF_INET)[0][4][0]
    except (socket.gaierror, OSError):
        return None


def _icmp_windows(ip: str, timeout_ms: int) -> Tuple[bool, Optional[float], str]:
    lib, handle = _icmp_handle()
    if not handle or handle == ctypes.c_void_p(-1).value:
        return False, None, "ICMP unavailable"
    dest = struct.unpack("<I", socket.inet_aton(ip))[0]
    buf = ctypes.create_string_buffer(ctypes.sizeof(_IcmpEchoReply) + len(_PAYLOAD) + 8)
    start = time.perf_counter()
    count = lib.IcmpSendEcho(handle, dest, _PAYLOAD, len(_PAYLOAD), None, buf, len(buf), timeout_ms)
    elapsed = (time.perf_counter() - start) * 1000
    if count == 0:
        code = ctypes.get_last_error()
        return False, None, _ICMP_STATUS.get(code, f"ICMP error {code}")
    reply = _IcmpEchoReply.from_buffer(buf)
    if reply.Status != 0:
        return False, None, _ICMP_STATUS.get(reply.Status, f"ICMP status {reply.Status}")
    rtt = float(reply.RoundTripTime)
    if rtt < 1:
        rtt = max(0.1, min(elapsed, 1.0))
    return True, rtt, "ok"


_PING_TIME = re.compile(r"[=<]\s*([\d.]+)\s*ms", re.I)


def _icmp_subprocess(ip: str, timeout_ms: int) -> Tuple[bool, Optional[float], str]:
    cmd = ["ping", "-c", "1", "-W", str(max(1, timeout_ms // 1000)), ip]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_ms / 1000 + 2).stdout
    except (OSError, subprocess.SubprocessError):
        return False, None, "ping unavailable"
    m = _PING_TIME.search(out)
    if m:
        return True, float(m.group(1)), "ok"
    return False, None, "request timed out"


def icmp_ping(ip: str, timeout_ms: int = 1500) -> Tuple[bool, Optional[float], str]:
    try:
        if is_windows():
            return _icmp_windows(ip, timeout_ms)
        return _icmp_subprocess(ip, timeout_ms)
    except Exception as exc:  # defensive: never let a probe crash the worker
        return False, None, f"ICMP error: {exc}"


def tcp_probe(ip: str, ports: Iterable[int] = (443, 80), timeout: float = 1.0
              ) -> Tuple[bool, Optional[float], Optional[int]]:
    """TCP connect probe. A refused connection still proves the host is alive."""
    for port in ports:
        start = time.perf_counter()
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                return True, (time.perf_counter() - start) * 1000, port
        except ConnectionRefusedError:
            return True, (time.perf_counter() - start) * 1000, port
        except OSError as exc:
            if getattr(exc, "winerror", None) == 10061 or exc.errno == errno.ECONNREFUSED:
                return True, (time.perf_counter() - start) * 1000, port
    return False, None, None


def probe_host(host: str, timeout: float = 1.5, use_icmp: bool = True,
               tcp_ports: Iterable[int] = (443, 80)) -> ProbeResult:
    """Measure reachability/latency of one host with a single probe."""
    host = host.strip()
    if not is_valid_host(host):
        return ProbeResult(False, None, "none", f"'{host}' is not a valid host name or IP address.")
    ip = host if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host) else resolve_ipv4(host)
    if ip is None:
        return ProbeResult(False, None, "none", f"Could not resolve '{host}' (DNS failure or no connectivity).")
    if use_icmp:
        ok, ms, detail = icmp_ping(ip, int(timeout * 1000))
        if ok:
            return ProbeResult(True, ms, "icmp", f"Reply from {ip} in {ms:.0f} ms")
    else:
        detail = "ICMP skipped"
    ok, ms, port = tcp_probe(ip, tcp_ports, timeout=min(timeout, 1.0))
    if ok:
        return ProbeResult(True, ms, "tcp",
                           f"No ICMP reply ({detail}); host is reachable via TCP/{port} - ICMP is probably blocked.",
                           icmp_blocked=True)
    return ProbeResult(False, None, "none",
                       f"No response ({detail}). The host may be offline, unreachable, "
                       "or blocking both ICMP and TCP probes.")
