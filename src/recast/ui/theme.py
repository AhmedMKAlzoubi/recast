"""Drafting-table design tokens (light + dark twin), stylesheet and line icons. Source: docs/design/mockup.html."""
from __future__ import annotations

from pathlib import Path
from string import Template

LIGHT = {
    "canvas": "#EDE7DC", "bg": "#F3EFE7", "surface": "#FBFAF6", "sunken": "#EAE4D8", "line": "#DCD3C3",
    "line_strong": "#C4B8A2", "ink": "#1F2328", "muted": "#6A6358", "accent": "#2D4A77", "accent_hi": "#36578A",
    "accent_lo": "#233B5F", "on_accent": "#FFFFFF", "accent_soft": "#E3E8F0", "mark": "#2D4A77",
    "warn": "#8C5E0A", "bad": "#A0362A", "btn_lo": "#F4F0E8", "shadow": "#463418", "shadow_alpha": 34,
}
DARK = {
    "canvas": "#161412", "bg": "#1C1A17", "surface": "#24211D", "sunken": "#141210", "line": "#34302A",
    "line_strong": "#4A443B", "ink": "#ECE6DA", "muted": "#A69D8F", "accent": "#4A6A9E", "accent_hi": "#5677AC",
    "accent_lo": "#3A5785", "on_accent": "#FFFFFF", "accent_soft": "#263040", "mark": "#8FAAD6",
    "warn": "#D9A441", "bad": "#E58272", "btn_lo": "#201D1A", "shadow": "#000000", "shadow_alpha": 90,
}

_ICONS = {
    "drop": '<path d="M12 4v11"/><path d="m7.5 10.5 4.5 4.5 4.5-4.5"/><path d="M4 16v2.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V16"/>',
    "ok": '<path d="m5.25 12.75 4.5 4.5 9-10.5"/>',
    "warn": '<path d="M12 3.75 21 19.5H3z"/><path d="M12 9.75v4.5"/><path d="M12 17.1v.15"/>',
    "bad": '<circle cx="12" cy="12" r="8.25"/><path d="m9 9 6 6m0-6-6 6"/>',
    "moon": '<path d="M19.5 14.25A8.25 8.25 0 1 1 9.75 4.5a6.75 6.75 0 0 0 9.75 9.75z"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 3.5v2.2M12 18.3v2.2M3.5 12h2.2M18.3 12h2.2M6 6l1.6 1.6M16.4 16.4 18 18M6 18l1.6-1.6M16.4 7.6 18 6"/>',
    "minimize": '<path d="M6.5 12h11"/>',
    "close": '<path d="m7 7 10 10M17 7 7 17"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
}


def _assets(tokens: dict) -> dict:
    """Small SVGs the stylesheet points at (Qt stylesheets can only use image files)."""
    import tempfile

    folder = Path(tempfile.gettempdir()) / "recast-ui" / tokens["bg"].lstrip("#")
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        "chevron": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><path d="M3 4.5 6 7.5 9 4.5" '
                   f'fill="none" stroke="{tokens["muted"]}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "check": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><path d="M2.6 6.3 5 8.6 9.4 3.6" '
                 f'fill="none" stroke="{tokens["on_accent"]}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    }
    out = {}
    for name, svg in files.items():
        (folder / f"{name}.svg").write_text(svg, encoding="utf-8")
        out[name] = (folder / f"{name}.svg").as_posix()
    return out


def qss(tokens: dict) -> str:
    return Template(Path(__file__).with_name("style.qss").read_text(encoding="utf-8")).substitute(tokens, **_assets(tokens))


def icon_pixmap(name: str, color: str, size: int = 16):
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{_ICONS[name]}</svg>')
    pm = QPixmap(size * 2, size * 2)  # 2x for crisp rendering on high-DPI screens
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm
