"""Entry point: `recast [files...]` opens the window, or hands the files to the window that is already open."""
from __future__ import annotations

import sys
from pathlib import Path


def main() -> None:
    from PySide6.QtWidgets import QApplication

    from ..registry import load_all
    from . import logo, single
    from .main_window import MainWindow

    if sys.platform == "win32":  # taskbar groups and shows Recast's icon, not Python's
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Recast.Recast")
    app = QApplication(sys.argv)
    paths = [str(Path(a).resolve()) for a in sys.argv[1:]]
    lock = single.forward_or_claim(paths)  # held until exit: this process owns the window
    if lock is None:  # a Recast window is open already and took the files
        return
    load_all()
    app.setApplicationName("Recast")
    app.setWindowIcon(logo.icon())
    app.setStyle("Fusion")  # consistent base so the stylesheet looks the same everywhere
    w = MainWindow()
    w.show()
    server = single.listen(w.receive)  # noqa: F841 — kept alive for the app's lifetime
    if paths:
        w.receive([Path(p) for p in paths])
    code = app.exec()
    lock.unlock()
    sys.exit(code)


if __name__ == "__main__":
    main()
