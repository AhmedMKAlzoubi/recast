"""The flower: a circle with one petal per target format. It draws and hit-tests; it knows nothing about conversion.

Geometry is in logical pixels of a 460 x 460 flower (docs/design/mockup-v3.html) and scales with the widget."""
from __future__ import annotations

import time
from math import cos, radians, sin
from typing import Literal

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

SIZE = 460
RC, R0, R1 = 104, 110, 214  # circle radius, petal base, petal tip
MAX_PETALS = 12
BUDS = 8
OPEN_MS, STAGGER_MS = 160, 15
RING_R, RING_W = RC - 20, 6
Mode = Literal["buds", "petals", "single", "none"]


def petal_angles(n: int) -> list[float]:
    """Degrees, first petal at the top, then clockwise."""
    return [-90 + i * 360 / n for i in range(n)]


def _half_width(n: int) -> float:
    half = radians(min(360 / max(n, 1) / 2 - 3, 24))
    return min(R1 * 0.62 * sin(half) * 1.9, 56)


def petal_path(angle: float, n: int) -> QPainterPath:
    """A petal pointing out from the centre at `angle`, narrow at the circle and round at the tip."""
    w = _half_width(n)
    p = QPainterPath(QPointF(0, -R0 + 14))
    p.cubicTo(w, -R0 - 26, w, -R1, 0, -R1)
    p.cubicTo(-w, -R1, -w, -R0 - 26, 0, -R0 + 14)
    return QTransform().rotate(angle + 90).map(p)


def bud_path(angle: float) -> QPainterPath:
    p = QPainterPath(QPointF(0, -R0 + 10))
    p.cubicTo(22, -R0 - 8, 22, -R0 - 46, 0, -R0 - 50)
    p.cubicTo(-22, -R0 - 46, -22, -R0 - 8, 0, -R0 + 10)
    return QTransform().rotate(angle + 90).map(p)


def _ease(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3  # ease-out cubic: quick start, soft landing, no overshoot


class Flower(QWidget):
    petal_clicked = Signal(str)
    more_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._keys: list[str] = []
        self._labels: dict[str, str] = {}
        self._tips: dict[str, str] = {}
        self._chosen: str | None = None
        self._mode: Mode = "buds"
        self._progress: float | None = None
        self._hover_drag = False
        self._hover: str | None = None
        self._kbd_focus = False  # the focus ring shows only when Tab brought focus here
        self.tokens: dict = {}
        self._vis: dict[str, float] = {}  # drawn openness per petal, 0..1
        self._from: dict[str, float] = {}
        self._t0 = 0.0
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._tick)

    # ---------- state ----------
    def set_tokens(self, tokens: dict) -> None:
        self.tokens = tokens
        self.update()

    def set_petals(self, labels: list[tuple[str, str]], chosen: str | None, tips: dict[str, str] | None = None) -> None:
        if len(labels) > MAX_PETALS:
            labels = labels[:MAX_PETALS - 1] + [("more", "More…")]
        self._keys = [k for k, _ in labels]
        self._labels = dict(labels)
        self._tips = tips or {}
        self._chosen = chosen
        self._vis = {k: self._vis.get(k, 0.0) for k in self._keys}
        self._animate()
        self._update_name()

    def set_chosen(self, key: str) -> None:
        self._chosen = key
        self._animate()
        self._update_name()

    def set_mode(self, mode: Mode) -> None:
        self._mode = mode
        self._animate()

    def set_progress(self, fraction: float | None) -> None:
        self._progress = fraction
        self.update()

    def set_drag_hover(self, on: bool) -> None:
        self._hover_drag = on
        self.update()

    def visible_keys(self) -> list[str]:
        return [k for k in self._keys if self._target(k) > 0]

    def _target(self, key: str) -> float:
        if self._mode == "petals":
            return 1.0
        return 1.0 if self._mode == "single" and key == self._chosen else 0.0

    # ---------- animation ----------
    def _animate(self) -> None:
        if not QApplication.isEffectEnabled(Qt.UIEffect.UI_General):  # Windows animations off: no motion
            self._vis = {k: self._target(k) for k in self._keys}
            self._timer.stop()
            self.update()
            return
        self._from = dict(self._vis)
        self._t0 = time.monotonic()
        self._timer.start()
        self._tick()

    def _tick(self) -> None:
        ms = (time.monotonic() - self._t0) * 1000
        done = True
        for i, k in enumerate(self._keys):
            e = _ease((ms - i * STAGGER_MS) / OPEN_MS)
            a, b = self._from.get(k, 0.0), self._target(k)
            self._vis[k] = a + (b - a) * e
            done &= e >= 1
        if done:
            self._timer.stop()
        self.update()

    # ---------- geometry ----------
    def _scale(self) -> float:
        return min(self.width(), self.height()) / SIZE

    def _to_flower(self, pos: QPointF) -> QPointF:
        s = self._scale()
        return QPointF((pos.x() - self.width() / 2) / s, (pos.y() - self.height() / 2) / s)

    def petal_at(self, pos: QPointF) -> str | None:
        q = self._to_flower(pos)
        keys = self.visible_keys()
        for k in keys:
            if petal_path(self._angle(k), len(self._keys)).contains(q):
                return k
        return None

    def in_shape(self, pos: QPointF) -> bool:
        q = self._to_flower(pos)
        return (q.x() ** 2 + q.y() ** 2) ** 0.5 <= RC + 12 or self.petal_at(pos) is not None

    def _angle(self, key: str) -> float:
        return petal_angles(len(self._keys))[self._keys.index(key)]

    # ---------- input ----------
    def click(self, pos: QPointF) -> None:
        key = self.petal_at(pos)
        if key == "more":
            self.more_clicked.emit()
        elif key is not None:
            self.set_chosen(key)
            self.petal_clicked.emit(key)

    def mousePressEvent(self, e):
        if self.petal_at(e.position()) is not None:
            e.accept()  # the release comes back here and picks the petal
        else:
            e.ignore()  # the window moves when the circle is dragged

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.petal_at(e.position()) is not None:
            self.click(e.position())
        else:
            super().mouseReleaseEvent(e)

    def mouseMoveEvent(self, e):
        key = self.petal_at(e.position())
        if key != self._hover:
            self._hover = key
            self.setCursor(Qt.CursorShape.PointingHandCursor if key else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(e)

    def focusInEvent(self, e):
        self._kbd_focus = e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(e)

    def leaveEvent(self, e):
        self._hover = None
        self.update()

    def event(self, e):
        if e.type() == e.Type.ToolTip:
            key = self.petal_at(e.pos().toPointF())
            if key and key in self._tips:
                QToolTip.showText(e.globalPos(), self._tips[key], self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        step = {Qt.Key.Key_Right: 1, Qt.Key.Key_Down: 1, Qt.Key.Key_Left: -1, Qt.Key.Key_Up: -1}.get(e.key())
        keys = [k for k in self.visible_keys() if k != "more"]
        if step is None or self._mode != "petals" or not keys:
            return super().keyPressEvent(e)
        i = keys.index(self._chosen) if self._chosen in keys else -step
        key = keys[(i + step) % len(keys)]
        self.set_chosen(key)
        self.petal_clicked.emit(key)

    def _update_name(self) -> None:
        if self._chosen in self._keys:
            name = self._tips.get(self._chosen, self._labels[self._chosen])
            self.setAccessibleName(f"Convert to: {name}, {self._keys.index(self._chosen) + 1} of {len(self._keys)}")

    # ---------- painting ----------
    def _c(self, name: str) -> QColor:
        return QColor(self.tokens.get(name, "#888888"))

    def paintEvent(self, _):
        if not self.tokens:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self._scale()
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(s, s)
        shapes = self._shapes()
        self._paint_shadow(p, shapes, s)
        for key, path, opened in shapes:
            self._paint_petal(p, key, path, opened)
        self._paint_circle(p)
        p.end()

    def _shapes(self) -> list[tuple[str | None, QPainterPath, float]]:
        if self._mode == "buds":
            return [(None, bud_path(a), 1.0) for a in petal_angles(BUDS)]
        out = []
        for k in self._keys:
            v = self._vis.get(k, 0.0)
            if v > 0.01:
                grow = QTransform().scale(0.55 + 0.45 * v, 0.55 + 0.45 * v)
                out.append((k, grow.map(petal_path(self._angle(k), len(self._keys))), v))
        return out

    def _paint_shadow(self, p: QPainter, shapes, s: float) -> None:
        """A soft shadow under circle and petals: the shape, blurred, slightly below."""
        whole = QPainterPath()
        whole.addEllipse(QPointF(0, 0), RC, RC)
        for _, path, _ in shapes:
            whole = whole.united(path)
        key = (round(s, 2), self.tokens.get("shadow"), self._mode, tuple((k, round(v, 1)) for k, _, v in shapes))
        if getattr(self, "_shadow_key", None) != key:
            self._shadow_key, self._shadow_img = key, _blurred(whole, self._c("shadow"),
                                                               int(self.tokens.get("shadow_alpha", 40)), s)
        p.save()
        p.resetTransform()
        side = self._shadow_img.width()
        p.drawImage(QPointF((self.width() - side) / 2, (self.height() - side) / 2 + 6 * s), self._shadow_img)
        p.restore()

    def _paint_petal(self, p: QPainter, key, path: QPainterPath, opened: float) -> None:
        on = key is not None and key == self._chosen
        hover = key is not None and key == self._hover and not on
        if key is None:  # bud
            p.setPen(QPen(self._c("line_strong"), 1.2))
            p.setBrush(self._c("surface"))
            p.drawPath(path)
            return
        p.setOpacity(min(opened * 1.4, 1.0))
        p.setPen(QPen(self._c("accent_lo" if on else "line"), 1.2))
        p.setBrush(self._c("accent" if on else "accent_soft" if hover else "surface"))
        p.drawPath(path)
        a = radians(self._angle(key))
        r = ((R0 + R1) / 2 + 16) * (0.55 + 0.45 * opened)
        label = self._labels[key]
        f = QFont(self.font())
        f.setPixelSize(11 if len(label) > 6 else 12)
        f.setWeight(QFont.Weight.DemiBold if on else QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(self._c("on_accent" if on else "ink"))
        p.drawText(QRectF(r * cos(a) - 50, r * sin(a) - 10, 100, 20), Qt.AlignmentFlag.AlignCenter, label)
        p.setOpacity(1.0)

    def _paint_circle(self, p: QPainter) -> None:
        p.setPen(QPen(self._c("accent" if self._hover_drag else "line_strong"), 1.5 if self._hover_drag else 1.2))
        p.setBrush(self._c("accent_soft" if self._hover_drag else "bg"))
        p.drawEllipse(QPointF(0, 0), RC, RC)
        if self._progress is not None:
            rect = QRectF(-RING_R, -RING_R, 2 * RING_R, 2 * RING_R)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(self._c("sunken"), RING_W))
            p.drawEllipse(rect)
            pen = QPen(self._c("accent"), RING_W)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, -int(360 * 16 * max(min(self._progress, 1.0), 0.0)))
        if self.hasFocus() and self._kbd_focus and self._mode == "petals":
            p.setPen(QPen(self._c("accent"), 1.5, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, 0), RC + 3, RC + 3)


def _blurred(path: QPainterPath, color: QColor, alpha: int, s: float) -> QImage:
    """The path filled in `color`, Gaussian-blurred (Pillow), as an image the size of the flower at scale `s`."""
    from PIL import Image, ImageFilter

    side = int(SIZE * s)
    img = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    q = QPainter(img)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.translate(side / 2, side / 2)
    q.scale(s, s)
    c = QColor(color)
    c.setAlpha(alpha)
    q.fillPath(path, c)
    q.end()
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    pil = Image.frombuffer("RGBA", (side, side), bytes(img.constBits()), "raw", "RGBA", 0, 1)
    pil = pil.filter(ImageFilter.GaussianBlur(10 * s))
    out = QImage(pil.tobytes(), side, side, QImage.Format.Format_RGBA8888)
    return out.copy()
