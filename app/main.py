"""CNC Technolab - entry point. A personal, scriptable GRBL sender (PySide6, dark theme)."""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

if __package__ in (None, ""):
    # Allow running as `python app/main.py` directly, not only `python -m app.main`.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "app"

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from . import config
from .gui.main_window import MainWindow
from .theme import DARK_QSS

ICON_PATH = Path(__file__).resolve().parent / "resources" / "icon.ico"


def main() -> int:
    cfg = config.load()
    if not cfg.get("api_token"):
        cfg["api_token"] = secrets.token_hex(16)
        config.save(cfg)

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_QSS)
    app.setApplicationName("CNC Technolab")
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))

    window = MainWindow()
    window.showMaximized()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
