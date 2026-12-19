"""Build PULSE.exe with PyInstaller (run on Windows):  python build_exe.py"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))


def make_icon() -> Path:
    from PySide6.QtGui import QGuiApplication
    from widgets.icons import app_icon_image
    app = QGuiApplication.instance() or QGuiApplication([])
    target = ROOT / "assets" / "icons" / "pulse.ico"
    app_icon_image(256).save(str(target))
    return target


def main() -> None:
    icon = make_icon()
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
           "--name", "PULSE", "--icon", str(icon), "--add-data", f"{ROOT / 'assets'}{os.pathsep}assets",
           "--exclude-module", "PySide6.QtWebEngineCore", "--exclude-module", "PySide6.QtQml",
           "--exclude-module", "PySide6.Qt3DCore", "--exclude-module", "PySide6.QtCharts",
           "--exclude-module", "tkinter", str(ROOT / "main.py")]
    subprocess.check_call(cmd, cwd=ROOT)
    print("\nBuilt: dist/PULSE/PULSE.exe")


if __name__ == "__main__":
    main()
