"""Small popup cards beside the flower: options (gear) and the problems list (done page)."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSpinBox, QVBoxLayout,
    QWidget,
)

from ..split import parse_pages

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

    changed = Signal()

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
        # PDFs: one page range for every PDF in the drop
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("Pages"))
        self.pages = QLineEdit(placeholderText="all", objectName="field")
        self.pages.setToolTip("All pages, or a range like 40-60")
        self.pages.textChanged.connect(self._check_pages)
        rl.addWidget(self.pages, 1)
        self.box.addWidget(row)
        self.rows["pages"] = row
        # Markdown: split into parts under a token budget
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        split = QCheckBox("Split over")
        split.setToolTip("Split long Markdown into parts, cut between pages, never inside a table")
        split.setChecked(settings.value("opt/split", "false") == "true")
        split.toggled.connect(lambda on: settings.setValue("opt/split", "true" if on else "false"))
        self.split_k = QSpinBox(suffix="k tokens", minimum=10, maximum=2000, singleStep=10)
        self.split_k.setValue(int(settings.value("opt/split_k", 150)))
        self.split_k.valueChanged.connect(lambda v: settings.setValue("opt/split_k", v))
        rl.addWidget(split)
        rl.addWidget(self.split_k, 1)
        self.box.addWidget(row)
        self.rows["split"], self.boxes["split"] = row, split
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

    def page_range(self) -> tuple[int, int] | None:
        """The pages field, parsed; raises ValueError if it isn't a range."""
        return parse_pages(self.pages.text()) if not self.rows["pages"].isHidden() else None

    def pages_ok(self) -> bool:
        try:
            self.page_range()
            return True
        except ValueError:
            return False

    def _check_pages(self) -> None:
        self.pages.setProperty("bad", not self.pages_ok())
        self.pages.style().unpolish(self.pages)
        self.pages.style().polish(self.pages)
        self.changed.emit()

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
