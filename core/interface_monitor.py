"""Network adapter inventory and general network information."""
from __future__ import annotations

import socket
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import psutil
from PySide6.QtCore import Signal, Slot

from core.worker import PollingWorker
from utils.network_utils import classify_interface, get_default_route
from utils.windows_utils import get_dns_servers


@dataclass
class InterfaceInfo:
    name: str
    kind: str
    is_up: bool
    speed_mbps: int = 0
    mtu: int = 0
    mac: Optional[str] = None
    ipv4: Optional[str] = None
    netmask: Optional[str] = None
    broadcast: Optional[str] = None
    ipv6: Optional[str] = None
    bytes_sent: int = 0
    bytes_recv: int = 0
    packets_sent: int = 0
    packets_recv: int = 0
    errin: int = 0
    errout: int = 0
    dropin: int = 0
    dropout: int = 0


def collect_interfaces() -> List[InterfaceInfo]:
    addrs = psutil.net_if_addrs()
    try:
        stats = psutil.net_if_stats()
    except OSError:
        stats = {}
    io = psutil.net_io_counters(pernic=True)
    out: List[InterfaceInfo] = []
    for name, alist in addrs.items():
        info = InterfaceInfo(name=name, kind="Other", is_up=False)
        for a in alist:
            if a.family == socket.AF_INET and info.ipv4 is None:
                info.ipv4, info.netmask, info.broadcast = a.address, a.netmask, a.broadcast
            elif a.family == socket.AF_INET6 and info.ipv6 is None:
                info.ipv6 = a.address.split("%")[0]
            elif a.family == psutil.AF_LINK and info.mac is None and a.address:
                info.mac = a.address.replace("-", ":").upper()
        st = stats.get(name)
        if st:
            info.is_up, info.speed_mbps, info.mtu = st.isup, st.speed, st.mtu
        c = io.get(name)
        if c:
            info.bytes_sent, info.bytes_recv = c.bytes_sent, c.bytes_recv
            info.packets_sent, info.packets_recv = c.packets_sent, c.packets_recv
            info.errin, info.errout, info.dropin, info.dropout = c.errin, c.errout, c.dropin, c.dropout
        info.kind = classify_interface(name, info.ipv4)
        out.append(info)
    order = {"Ethernet": 0, "Wi-Fi": 1, "Other": 2, "Virtual": 3, "Loopback": 4}
    out.sort(key=lambda i: (not i.is_up, order.get(i.kind, 5), i.name.lower()))
    return out


def collect_net_info(interfaces: List[InterfaceInfo]) -> Dict[str, object]:
    """Default gateway, active adapter, local IP and DNS (None/[] when unavailable)."""
    route = get_default_route()
    gateway, route_ip = (route if route else (None, None))
    active: Optional[InterfaceInfo] = None
    if route_ip:
        active = next((i for i in interfaces if i.ipv4 == route_ip), None)
    if active is None and gateway:
        active = _match_subnet(interfaces, gateway)
    if active is None:
        candidates = [i for i in interfaces if i.is_up and i.kind not in ("Loopback", "Virtual") and i.ipv4
                      and not i.ipv4.startswith("169.254.")]
        active = candidates[0] if candidates else None
    local_ip = active.ipv4 if active else None
    return dict(gateway=gateway, active=active.name if active else None,
                kind=active.kind if active else None, local_ip=local_ip,
                dns=get_dns_servers(local_ip), online_link=bool(active and active.is_up))


def _match_subnet(interfaces: List[InterfaceInfo], gateway: str) -> Optional[InterfaceInfo]:
    import ipaddress
    try:
        gw = ipaddress.ip_address(gateway)
        for i in interfaces:
            if i.ipv4 and i.netmask and i.is_up:
                if gw in ipaddress.ip_network(f"{i.ipv4}/{i.netmask}", strict=False):
                    return i
    except ValueError:
        pass
    return None


class InterfaceMonitor(PollingWorker):
    interfaces = Signal(object)      # list[InterfaceInfo]
    net_info = Signal(object)        # dict

    def __init__(self, fast: float = 2.0, slow: float = 8.0):
        super().__init__(slow, "interfaces")
        self.fast, self.slow = fast, slow
        self._ticks_since_info = 999
        self._last_signature = None

    def set_fast(self, fast: bool) -> None:
        self._interval = self.fast if fast else self.slow
        if fast:
            self.poll_now()

    def refresh_info(self) -> None:
        self._ticks_since_info = 999
        self.poll_now()

    def tick(self) -> None:
        ifaces = collect_interfaces()
        self.interfaces.emit(ifaces)
        self._ticks_since_info += 1
        signature = tuple((i.name, i.is_up, i.ipv4) for i in ifaces)
        # route/DNS lookups spawn a process on Windows: refresh only on change or every ~30 s
        if signature != self._last_signature or self._ticks_since_info * self._interval >= 30:
            self._last_signature = signature
            self._ticks_since_info = 0
            self.net_info.emit(collect_net_info(ifaces))
