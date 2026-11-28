"""App settings. The first start after the rename copies what convertr (the old name) remembered."""
from __future__ import annotations

from PySide6.QtCore import QSettings


def _old() -> QSettings:
    return QSettings("convertr", "convertr")


def _new() -> QSettings:
    return QSettings("recast", "recast")


def open_settings() -> QSettings:
    s = _new()
    if not s.allKeys():
        old = _old()
        for key in old.allKeys():
            s.setValue(key, old.value(key))
        s.sync()
    return s
