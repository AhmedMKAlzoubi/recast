"""The Recast rosette: six petals around a circle, one filled (the chosen format). Source: docs/design/mockup-v3.html."""
from __future__ import annotations

from pathlib import Path

INK, PAPER, EDGE = "#2D4A77", "#F3EFE7", "#DCD3C3"
ICON_SIZES = (16, 24, 32, 48, 256)
SMALL = 24  # at this size and below outlines blur, so every petal is filled


def svg(size: int, filled: bool = False, tile: bool = True) -> str:
    petals = "".join(
        f'<path transform="rotate({i * 60})" d="M0 -17 C 13 -24, 13 -44, 0 -46 C -13 -44, -13 -24, 0 -17 Z" '
        f'fill="{INK if filled or i == 0 else "none"}" stroke="{INK}" stroke-width="3.2" stroke-linejoin="round"/>'
        for i in range(6))
    bg = (f'<rect x="-60" y="-60" width="120" height="120" rx="26" fill="{PAPER}" stroke="{EDGE}" stroke-width="1.5"/>'
          if tile else "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="-64 -64 128 128">'
            f'{bg}{petals}<circle r="10" fill="{PAPER}" stroke="{INK}" stroke-width="3.2"/></svg>')


def _image(size: int, tile: bool = True):
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    QSvgRenderer(QByteArray(svg(size, filled=size <= SMALL, tile=tile).encode())).render(p)
    p.end()
    return img


def pixmap(size: int, tile: bool = True):
    from PySide6.QtGui import QPixmap

    return QPixmap.fromImage(_image(size, tile))


def icon():
    from PySide6.QtGui import QIcon

    ic = QIcon()
    for s in ICON_SIZES:
        ic.addPixmap(pixmap(s))
    return ic


def write_ico(path: Path) -> None:
    """Multi-size .ico for the Start Menu shortcut and the Explorer menu, drawn per size (not scaled down)."""
    import io

    from PIL import Image
    from PySide6.QtCore import QBuffer, QIODevice

    frames = []
    for s in ICON_SIZES:
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        _image(s).save(buf, "PNG")
        frames.append(Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA"))
    frames[-1].save(path, format="ICO", sizes=[(s, s) for s in ICON_SIZES], append_images=frames[:-1])
