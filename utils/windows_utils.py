"""Windows-specific helpers. Every function degrades gracefully on other OSes."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List, Optional

APP_NAME = "PULSE"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "PULSE Network Observatory"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def is_windows() -> bool:
    return sys.platform == "win32"


def is_admin() -> bool:
    """True when the process is elevated (Windows) or root (POSIX)."""
    try:
        if is_windows():
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except Exception:
        return False


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def app_data_dir() -> Path:
    """Folder for settings and the database.

    Portable mode (a ``portable.flag`` file beside the app, or PULSE_PORTABLE=1)
    keeps everything inside ``data/`` next to the program.
    """
    base_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else project_root()
    if os.environ.get("PULSE_PORTABLE") == "1" or (base_dir / "portable.flag").exists():
        path = base_dir / "data"
    elif is_windows():
        path = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
    else:
        path = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME
    override = os.environ.get("PULSE_DATA_DIR")
    if override:
        path = Path(override)
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_export_dir() -> Path:
    docs = Path.home() / "Documents"
    path = (docs if docs.exists() else Path.home()) / "PULSE Exports"
    return path


def set_app_user_model_id() -> None:
    """Gives PULSE its own taskbar identity (grouping, notifications)."""
    if not is_windows():
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PULSE.NetworkObservatory")
    except Exception:
        pass


# --- start with Windows -----------------------------------------------------

def _startup_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else exe
    main = project_root() / "main.py"
    return f'"{runner}" "{main}" --minimized'


def get_run_at_startup() -> bool:
    if not is_windows():
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
            return True
    except OSError:
        return False


def set_run_at_startup(enabled: bool) -> bool:
    """Add/remove the per-user Run entry (no admin rights needed)."""
    if not is_windows():
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, _startup_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


# --- DNS servers ------------------------------------------------------------

def _split_servers(value: object) -> List[str]:
    if not value:
        return []
    text = value if isinstance(value, str) else " ".join(value)
    return [p for p in text.replace(",", " ").split() if p]


def get_dns_servers(local_ip: Optional[str]) -> List[str]:
    """DNS servers of the adapter owning ``local_ip`` (empty list if unknown).

    Read from the registry so it works regardless of the Windows display language.
    """
    if not is_windows():
        try:
            lines = Path("/etc/resolv.conf").read_text().splitlines()
            return [l.split()[1] for l in lines if l.startswith("nameserver") and len(l.split()) > 1]
        except OSError:
            return []
    if not local_ip:
        return []
    try:
        import winreg
        base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
            count = winreg.QueryInfoKey(root)[0]
            for i in range(count):
                try:
                    with winreg.OpenKey(root, winreg.EnumKey(root, i)) as sub:
                        def val(name):
                            try:
                                return winreg.QueryValueEx(sub, name)[0]
                            except OSError:
                                return None
                        ips = set(_split_servers(val("IPAddress"))) | set(_split_servers(val("DhcpIPAddress")))
                        if local_ip not in ips:
                            continue
                        servers = _split_servers(val("NameServer")) or _split_servers(val("DhcpNameServer"))
                        if servers:
                            return servers
                except OSError:
                    continue
    except OSError:
        pass
    return []
