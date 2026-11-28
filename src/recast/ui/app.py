"""Entry point: `recast` launches the window."""
from __future__ import annotations

import sys


def main() -> None:
    from PySide6.QtWidgets import QApplication

    from ..registry import load_all
    from . import logo
    from .main_window import MainWindow

    load_all()
    if sys.platform == "win32":  # taskbar groups and shows Recast's icon, not Python's
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Recast.Recast")
    app = QApplication(sys.argv)
    app.setApplicationName("Recast")
    app.setWindowIcon(logo.icon())
    app.setStyle("Fusion")  # consistent base so the stylesheet looks the same everywhere
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
