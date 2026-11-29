"""Small popup cards beside the flower: options (gear) and the problems list (done page)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea,
    QSpinBox, QVBoxLayout, QWidget,
)

from ..links import BROWSERS, default_folder, parse_clip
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
        super().__init__(parent, 248)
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
        self._link_rows(settings)
        self.app_heading = self.heading("App")
        self._save_to_row(settings)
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

    @staticmethod
    def _row(label: str, field: QWidget) -> QWidget:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel(label))
        rl.addWidget(field, 1)
        return row

    def _link_rows(self, settings) -> None:
        """Links: only part of a video, the sign-in to use, and where downloads go."""
        self.clip = QLineEdit(placeholderText="whole video", objectName="field")
        self.clip.setToolTip("Only this part, like 1:20-3:45")
        self.clip.textChanged.connect(lambda: self._mark(self.clip, self.clip_ok()))
        self.rows["clip"] = self._row("From – To", self.clip)
        self.box.addWidget(self.rows["clip"])
        self.signin = QComboBox()
        self.signin.setToolTip("Only for posts that need you signed in. Recast never stores your sign-in.")
        self.signin.addItem("None", "")
        for b in BROWSERS:
            self.signin.addItem(b.capitalize(), b)
        saved = settings.value("links/signin", "") or ""
        if saved and saved not in BROWSERS:
            self.signin.addItem(Path(saved).name, saved)
        self.signin.addItem("cookies.txt file…", "?file")
        self.signin.setCurrentIndex(max(self.signin.findData(saved), 0))
        self._signin_at = self.signin.currentIndex()
        self.signin.currentIndexChanged.connect(self._signin_chosen)
        self.rows["signin"] = self._row("Sign in with", self.signin)
        self.box.addWidget(self.rows["signin"])

    def _signin_chosen(self, i: int) -> None:
        value = self.signin.itemData(i)
        if value == "?file":
            path, _ = QFileDialog.getOpenFileName(self, "Cookies file", "", "Cookies (*.txt);;All files (*)")
            self.signin.blockSignals(True)
            if path:
                self.signin.insertItem(i, Path(path).name, path)
                self.signin.setCurrentIndex(i)
            else:
                self.signin.setCurrentIndex(self._signin_at)
            self.signin.blockSignals(False)
            value = self.signin.currentData()
        self._signin_at = self.signin.currentIndex()
        self.settings.setValue("links/signin", value)
        self.changed.emit()

    def _save_to_row(self, settings) -> None:
        """Where converted files go: next to each original, or one folder chosen once."""
        self.save_to_combo = QComboBox()
        self.save_to_combo.setToolTip("Where converted files go. Links go to Downloads\\Recast unless you "
                                      "choose a folder.")
        self.save_to_combo.addItem("Next to the original", "")
        saved = settings.value("out/folder", "") or ""
        if saved:
            self.save_to_combo.addItem(Path(saved).name or saved, saved)
        self.save_to_combo.addItem("Choose a folder…", "?pick")
        self.save_to_combo.setCurrentIndex(max(self.save_to_combo.findData(saved), 0))
        self._save_to_at = self.save_to_combo.currentIndex()
        self.save_to_combo.currentIndexChanged.connect(self._save_to_chosen)
        self.rows["save_to"] = self._row("Save to", self.save_to_combo)
        self.box.addWidget(self.rows["save_to"])

    def _save_to_chosen(self, i: int) -> None:
        combo = self.save_to_combo
        if combo.itemData(i) == "?pick":
            path = QFileDialog.getExistingDirectory(self, "Save converted files to", str(self.links_folder()))
            combo.blockSignals(True)
            if path:
                at = combo.findData(path)
                if at < 0:
                    combo.insertItem(i, Path(path).name or path, path)
                    at = i
                combo.setCurrentIndex(at)
            else:
                combo.setCurrentIndex(self._save_to_at)
            combo.blockSignals(False)
        self._save_to_at = combo.currentIndex()
        self.settings.setValue("out/folder", combo.currentData())
        self.changed.emit()

    def save_to(self) -> Path | None:
        """The chosen folder, or None for next to the original."""
        value = self.save_to_combo.currentData()
        return Path(value) if value else None

    def links_folder(self) -> Path:
        """Links have no original to sit next to: the chosen folder, else Downloads\\Recast."""
        return self.save_to() or default_folder()

    def clip_range(self) -> tuple[float, float] | None:
        """The clip field, parsed; raises ValueError if it isn't a range."""
        return parse_clip(self.clip.text())

    def clip_ok(self) -> bool:
        try:
            self.clip_range()
            return True
        except ValueError:
            return False

    def _mark(self, field: QLineEdit, ok: bool) -> None:
        field.setProperty("bad", not ok)
        field.style().unpolish(field)
        field.style().polish(field)
        self.changed.emit()

    def show_for(self, ext: str, target: str, applies: dict[str, bool]) -> None:
        """`applies` maps option name -> whether it applies to this type and target."""
        self.title.setText(f"{ext.upper()} → {target}" if ext else "Options")
        for name, row in self.rows.items():
            row.setVisible(applies.get(name, name in ("theme", "save_to")))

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
        self._mark(self.pages, self.pages_ok())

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
