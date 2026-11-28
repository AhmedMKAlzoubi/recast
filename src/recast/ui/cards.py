"""Small popup cards beside the flower: options (gear) and the problems list (done page)."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

THEMES = [("system", "Follow Windows"), ("light", "Light"), ("dark", "Dark")]


class Card(QWidget):
    """A frameless popup with the card look. It closes when you click elsewhere.

    The popup itself is transparent; the inner frame draws the rounded card, so no square corners show."""

    def __init__(self, parent: QWidget, width: int):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = QFrame(objectName="card")
        outer.addWidget(frame)
        self.box = QVBoxLayout(frame)
        self.box.setContentsMargins(14, 12, 14, 12)
        self.box.setSpacing(9)

    def heading(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setProperty("role", "small")
        self.box.addWidget(lab)
        return lab

    def show_beside(self, flower_window: QWidget) -> None:
        """Right of the flower if the screen has room there, else left of it."""
        self.adjustSize()
        geo = flower_window.frameGeometry()
        screen = (flower_window.screen() or QApplication.primaryScreen()).availableGeometry()
        x = geo.right() - 40 if geo.right() - 40 + self.width() <= screen.right() else geo.left() + 40 - self.width()
        y = min(max(geo.top() + 120, screen.top()), screen.bottom() - self.height())
        self.move(QPoint(x, y))
        self.show()


class OptionsCard(Card):
    """Options for the current file type, plus the theme. Only options that apply are shown."""

    def __init__(self, parent: QWidget, settings):
        super().__init__(parent, 220)
        self.settings = settings
        self.title = self.heading("Options")
        self.rows: dict[str, QWidget] = {}
        self.boxes: dict[str, QCheckBox] = {}
        for name, key, text, tip in [
            ("save_images", "images", "Save images", "Keep figures as image files next to the Markdown"),
            ("verify_tables", "verify", "Verify tables", "Flags PDF tables that may be wrong"),
            ("combine", "combine", "Combine into one PDF", "One PDF per folder of images"),
        ]:
            box = QCheckBox(text)
            box.setToolTip(tip)
            box.setChecked(settings.value(f"opt/{key}", "false") == "true")
            box.toggled.connect(lambda on, k=key: settings.setValue(f"opt/{k}", "true" if on else "false"))
            self.box.addWidget(box)
            self.rows[name], self.boxes[name] = box, box
        self.app_heading = self.heading("App")
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("Theme"))
        self.theme_combo = QComboBox()
        for key, text in THEMES:
            self.theme_combo.addItem(text, key)
        self.theme_combo.setCurrentIndex(max(self.theme_combo.findData(settings.value("theme", "system")), 0))
        rl.addWidget(self.theme_combo, 1)
        self.box.addWidget(row)
        self.rows["theme"] = row

    def show_for(self, ext: str, target: str, applies: dict[str, bool]) -> None:
        """`applies` maps option name -> whether it applies to this type and target."""
        self.title.setText(f"{ext.upper()} → {target}" if ext else "Options")
        for name, row in self.rows.items():
            row.setVisible(applies.get(name, name == "theme"))

    def visible_options(self) -> list[str]:
        return [n for n, row in self.rows.items() if not row.isHidden()]

    def checked(self, name: str) -> bool:
        return not self.rows[name].isHidden() and self.boxes[name].isChecked()


class ProblemsCard(Card):
    """Failed files, files to check and skipped files from the last run."""

    def __init__(self, parent: QWidget):
        super().__init__(parent, 340)
        self.heading("Problems")
        scroll = QScrollArea(widgetResizable=True)
        scroll.setMaximumHeight(320)
        holder = QWidget()
        self.list = QVBoxLayout(holder)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(8)
        scroll.setWidget(holder)
        self.box.addWidget(scroll)
        self.note = QLabel()
        self.note.setProperty("role", "small")
        self.box.addWidget(self.note)

    def fill(self, rows: list[tuple[str, str]], note: str) -> None:
        """rows: (rich text, role) where role is 'bad' or 'warn'."""
        while self.list.count():
            self.list.takeAt(0).widget().deleteLater()
        for text, role in rows[:200]:
            lab = QLabel(text)
            lab.setTextFormat(Qt.TextFormat.RichText)
            lab.setWordWrap(True)
            lab.setProperty("role", "muted")
            self.list.addWidget(lab)
        self.note.setText(note)
