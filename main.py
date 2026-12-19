"""PULSE — Network Observatory. Entry point."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QLockFile, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from core.context import AppContext
from interface.main_window import MainWindow
from storage.settings_store import SettingsStore
from utils import windows_utils
from widgets import theme
from widgets.icons import app_icon


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    windows_utils.set_app_user_model_id()
    app = QApplication(argv)
    app.setApplicationName("PULSE")
    app.setOrganizationName("PULSE")
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)         # tray keeps the app alive; quit_app() exits explicitly

    data_dir = windows_utils.app_data_dir()
    lock = QLockFile(str(data_dir / "pulse.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.information(None, "PULSE", "PULSE is already running (check the system tray).")
        return 0

    settings = SettingsStore(data_dir / "settings.json")
    theme.set_theme(settings.get("general.theme"))
    app.setStyleSheet(theme.stylesheet())

    ctx = AppContext(settings)
    window = MainWindow(ctx)
    ctx.start()

    minimized = "--minimized" in argv or settings.get("general.start_minimized")
    if minimized and window.tray_ok:
        window.hide_to_tray()
    else:
        window.show()
    code = app.exec()
    ctx.shutdown()
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
