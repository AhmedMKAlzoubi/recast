"""Entry point: `convertr` launches the window."""
from __future__ import annotations

import sys


def main() -> None:
    from PySide6.QtWidgets import QApplication

    from ..registry import load_all
    from .main_window import MainWindow

    load_all()
    app = QApplication(sys.argv)
    app.setApplicationName("convertr")
    app.setStyle("Fusion")  # consistent base so the stylesheet looks the same everywhere
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
