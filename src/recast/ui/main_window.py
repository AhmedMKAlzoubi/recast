"""The one window: empty -> files dropped -> converting -> done."""
from __future__ import annotations

import os
import time
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox, QProgressBar, QProgressDialog, QPushButton, QScrollArea, QStackedWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from .. import tools
from ..paths import plan_jobs, scan
from ..registry import IMAGE_EXTS, Options, targets_for
from . import theme
from .settings import open_settings
from .worker import RunWorker

NAMES = {"md": "Markdown", "pdf": "PDF", "docx": "Word (DOCX)", "docx-clean": "Word, clean structure", "jpg": "JPG",
         "tar.gz": "TAR.GZ", "tar.xz": "TAR.XZ"}


def target_label(src: str, target: str) -> str:
    if src == "pdf" and target == "docx":
        return "Word, keep layout"  # Microsoft Word's own PDF reflow; "clean structure" is the Docling route
    return NAMES.get(target, target.upper())
DEFAULTS = {"pdf": "md", "docx": "pdf", "doc": "pdf", "rtf": "pdf", "odt": "pdf", "xlsx": "pdf", "md": "docx",
            "mp4": "mkv"}
PREFERRED = ["png", "jpg", "mp4", "mp3", "wav", "zip", "pdf", "md", "docx"]  # first one a type can become
TOOL_NAMES = {"ffmpeg": "FFmpeg (video and audio)", "pandoc": "Pandoc (Markdown and documents)"}


def _label(text: str = "", role: str | None = None, rich: bool = False) -> QLabel:
    lab = QLabel(text)
    if role:
        lab.setProperty("role", role)
    lab.setTextFormat(Qt.TextFormat.RichText if rich else Qt.TextFormat.PlainText)
    return lab


def _button(text: str, primary: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        b.setProperty("primary", True)
    return b


def _repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


def _elapsed(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


PACE_S, LOAD_S = 2.0, 30.0  # first-run guesses (s per PDF page, Docling model load); measured values replace them


def _page_count(job) -> int | None:
    """Pages of a PDF on the Docling lane, so its progress can be estimated before Docling reports any."""
    if job.route.lane != "docling" or job.route.src != "pdf":
        return None
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(job.sources[0])
        try:
            return len(doc)
        finally:
            doc.close()
    except Exception:
        return None


class MainWindow(QMainWindow):
    finished = Signal(object)  # runner.Report

    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.settings = settings or open_settings()
        self.paths: list[Path] = []
        self.combos: dict[str, QComboBox] = {}
        self.thread: QThread | None = None
        self.worker: RunWorker | None = None
        self.models_loaded = False  # Docling keeps its models in memory once loaded
        self.setWindowTitle("Recast")
        self.setAcceptDrops(True)
        self.resize(640, 500)
        self.setMinimumSize(520, 420)
        if geo := self.settings.value("geometry"):
            self.restoreGeometry(geo)

        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QFrame(objectName="bar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 6, 10, 6)
        bl.addWidget(QLabel("Recast", objectName="brand"))
        bl.addStretch()
        self.mode_btn = QToolButton(objectName="mode")
        self.mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode_btn.clicked.connect(self.toggle_theme)
        bl.addWidget(self.mode_btn)
        lay.addWidget(bar)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.pages: dict[str, QWidget] = {}
        self._build_empty()
        self._build_dropped()
        self._build_progress()
        self._build_done()
        self._show("empty")
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.apply_theme())
        self.apply_theme()

    # ---------- theme ----------
    def theme(self) -> str:
        chosen = self.settings.value("theme", "system")
        if chosen in ("light", "dark"):
            return chosen
        return "dark" if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"

    def toggle_theme(self) -> None:
        self.settings.setValue("theme", "light" if self.theme() == "dark" else "dark")
        self.apply_theme()

    def apply_theme(self) -> None:
        dark = self.theme() == "dark"
        self.tokens = theme.DARK if dark else theme.LIGHT
        self.setStyleSheet(theme.qss(self.tokens))
        self.mode_btn.setIcon(theme.icon_pixmap("sun" if dark else "moon", self.tokens["muted"], 16))
        self.mode_btn.setToolTip("Switch to light mode" if dark else "Switch to dark mode")
        self.drop_icon.setPixmap(theme.icon_pixmap("drop", self.tokens["muted"], 30))
        for card in self.findChildren(QFrame, "card"):
            fx = QGraphicsDropShadowEffect(card, blurRadius=22, xOffset=0, yOffset=4)
            c = QColor(self.tokens["shadow"])
            c.setAlpha(self.tokens["shadow_alpha"])
            fx.setColor(c)
            card.setGraphicsEffect(fx)

    # ---------- pages ----------
    def _page(self, name: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget(objectName="page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QVBoxLayout()
        body.setContentsMargins(20, 20, 20, 16)
        body.setSpacing(14)
        outer.addLayout(body, 1)
        self.pages[name] = page
        self.stack.addWidget(page)
        return page, body

    def _foot(self, page: QWidget, note: QLabel, *buttons: QPushButton) -> None:
        foot = QFrame(objectName="foot")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(20, 10, 20, 10)
        fl.addWidget(note, 1)
        for b in buttons:
            fl.addWidget(b)
        page.layout().addWidget(foot)

    def _build_empty(self) -> None:
        page, body = self._page("empty")
        self.drop = QFrame(objectName="drop")
        dl = QVBoxLayout(self.drop)
        dl.addStretch()
        self.drop_icon = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        dl.addWidget(self.drop_icon)
        t = _label("Drop files or folders", "title")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dl.addWidget(t)
        s = _label("Documents, PDFs, images, video, audio, archives", "muted")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dl.addWidget(s)
        row = QHBoxLayout()
        row.addStretch()
        add_files, add_folder = _button("Add files"), _button("Add folder")
        add_files.clicked.connect(self._pick_files)
        add_folder.clicked.connect(self._pick_folder)
        row.addWidget(add_files)
        row.addWidget(add_folder)
        row.addStretch()
        dl.addSpacing(6)
        dl.addLayout(row)
        dl.addStretch()
        body.addWidget(self.drop, 1)

    def _build_dropped(self) -> None:
        page, body = self._page("dropped")
        scroll = QScrollArea(widgetResizable=True)
        holder = QWidget()
        holder_box = QVBoxLayout(holder)
        holder_box.setContentsMargins(0, 0, 0, 0)
        holder_box.setSpacing(14)
        self.groups_box = QVBoxLayout()
        self.groups_box.setContentsMargins(0, 0, 0, 0)
        holder_box.addLayout(self.groups_box)
        scroll.setWidget(holder)
        body.addWidget(scroll, 1)
        body = holder_box  # options sit right under the table and scroll with it
        self.opt_combine = QCheckBox("Combine the images in each folder into one PDF")
        self.opt_verify = QCheckBox("Verify tables")
        self.opt_images = QCheckBox("Save images from PDFs")
        hints = {self.opt_verify: "flags PDF tables that may be wrong", self.opt_images: "off keeps the Markdown small"}
        for box, key in [(self.opt_combine, "combine"), (self.opt_verify, "verify"), (self.opt_images, "images")]:
            box.setChecked(self.settings.value(f"opt/{key}", "false") == "true")
            box.toggled.connect(lambda on, k=key: self.settings.setValue(f"opt/{k}", "true" if on else "false"))
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(box)
            if box in hints:
                row.addWidget(_label("· " + hints[box], "small"))
            row.addStretch()
            body.addLayout(row)
        body.addStretch()
        self.convert_btn = _button("Convert", primary=True)
        self.convert_btn.clicked.connect(self.start)
        clear = _button("Clear")
        clear.clicked.connect(self.clear)
        self._foot(page, _label("Saved next to each file; folders go to <i>name</i>_converted", "muted", rich=True),
                   clear, self.convert_btn)

    def _build_progress(self) -> None:
        page, body = self._page("progress")
        body.addSpacing(10)
        self.count_label = _label("", "big", rich=True)
        body.addWidget(self.count_label)
        self.bar = QProgressBar(textVisible=False)
        body.addWidget(self.bar)
        self.now_label = _label("", "muted", rich=True)
        body.addWidget(self.now_label)
        self.load_box = QWidget()
        lb = QVBoxLayout(self.load_box)
        lb.setContentsMargins(0, 4, 0, 0)
        lb.setSpacing(4)
        self.load_label = _label("Loading Docling's reading models…", "muted")
        self.load_label.setToolTip("The first run also downloads them, which takes a few minutes.")
        self.load_bar = QProgressBar(textVisible=False, objectName="loadBar")
        self.load_bar.setRange(0, 1000)
        lb.addWidget(self.load_label)
        lb.addWidget(self.load_bar)
        self.load_box.hide()
        body.addWidget(self.load_box)
        self.log_box = QVBoxLayout()
        self.log_box.setSpacing(6)
        body.addSpacing(4)
        body.addLayout(self.log_box)
        body.addStretch()
        self.elapsed_label = _label("", "muted")
        self.cancel_btn = _button("Cancel")
        self.cancel_btn.clicked.connect(self.cancel)
        self._foot(page, self.elapsed_label, self.cancel_btn)
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self._refresh_progress)

    def _build_done(self) -> None:
        page, body = self._page("done")
        body.addSpacing(6)
        self.done_title = _label("", "big")
        body.addWidget(self.done_title)
        self.done_sub = _label("", "muted")
        body.addWidget(self.done_sub)
        card = QFrame(objectName="card")
        grid = QHBoxLayout(card)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        self.stat_nums = {}
        for i, key in enumerate(["Converted", "Failed", "To check", "Skipped"]):
            if i:
                grid.addWidget(QFrame(objectName="vsep"))
            cell = QFrame()
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(12, 9, 12, 9)
            cl.setSpacing(0)
            self.stat_nums[key] = _label("0", "statnum")
            cl.addWidget(self.stat_nums[key])
            cl.addWidget(_label(key, "small"))
            grid.addWidget(cell, 1)
        body.addWidget(card)
        scroll = QScrollArea(widgetResizable=True)
        holder = QWidget()
        self.issues_box = QVBoxLayout(holder)
        self.issues_box.setContentsMargins(0, 2, 0, 0)
        self.issues_box.setSpacing(8)
        scroll.setWidget(holder)
        body.addWidget(scroll, 1)
        self.done_note = _label("", "muted")
        again, self.open_btn = _button("Convert more"), _button("Open output folder", primary=True)
        again.clicked.connect(self.clear)
        self.open_btn.clicked.connect(self._open_output)
        self._foot(page, self.done_note, again, self.open_btn)

    def _show(self, name: str) -> None:
        self.stack.setCurrentWidget(self.pages[name])

    def page(self) -> str:
        return next(k for k, v in self.pages.items() if v is self.stack.currentWidget())

    # ---------- files ----------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and self.thread is None:
            e.acceptProposedAction()
            self.drop.setProperty("hover", True)
            _repolish(self.drop)

    def dragLeaveEvent(self, e):
        self.drop.setProperty("hover", False)
        _repolish(self.drop)

    def dropEvent(self, e):
        self.dragLeaveEvent(e)
        self.add_paths([Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()])

    def _pick_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Add files")
        self.add_paths([Path(f) for f in files])

    def _pick_folder(self):
        if folder := QFileDialog.getExistingDirectory(self, "Add folder"):
            self.add_paths([Path(folder)])

    def add_paths(self, paths: list[Path]) -> None:
        self.paths += [p for p in paths if p not in self.paths]
        self.found = scan(self.paths)
        self._rebuild_groups()
        self._show("dropped" if self.found else "empty")

    def clear(self) -> None:
        self.paths, self.found = [], {}
        self._rebuild_groups()
        self._show("empty")

    def group_exts(self) -> list[str]:
        return list(self.combos)

    def unconvertible_exts(self) -> list[str]:
        return [e for e in self.found if not targets_for(e)]

    def target_for(self, ext: str) -> str:
        return self.combos[ext].currentData()

    def set_target(self, ext: str, target: str) -> None:
        c = self.combos[ext]
        c.setCurrentIndex(c.findData(target))

    def combine_visible(self) -> bool:
        return not self.opt_combine.isHidden()

    def _rebuild_groups(self) -> None:
        while self.groups_box.count():
            item = self.groups_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.combos = {}
        found = getattr(self, "found", {})
        convertible = [e for e in found if targets_for(e)]
        if found:
            card = QFrame(objectName="card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(0)
            head = QFrame(objectName="gh")
            hl = QGridLayout(head)
            hl.setContentsMargins(12, 6, 12, 6)
            for col, text in enumerate(["Type", "Files", "Convert to"]):
                hl.addWidget(_label(text, "small"), 0, col)
            self._columns(hl)
            cl.addWidget(head)
            for i, ext in enumerate(sorted(convertible, key=lambda e: -len(found[e]))):
                row = QFrame(objectName="grow")
                row.setProperty("last", i == len(convertible) - 1 and len(convertible) == len(found))
                rl = QGridLayout(row)
                rl.setContentsMargins(12, 6, 12, 6)
                chip = QLabel(ext.upper(), objectName="ext")
                rl.addWidget(chip, 0, 0, Qt.AlignmentFlag.AlignLeft)
                n = len(found[ext])
                rl.addWidget(_label(f"{n} file" + ("s" if n != 1 else "")), 0, 1)
                combo = QComboBox()
                for t in targets_for(ext):
                    combo.addItem(target_label(ext, t), t)
                targets = targets_for(ext)
                remembered = (self.settings.value(f"target/{ext}") or DEFAULTS.get(ext)
                              or next((t for t in PREFERRED if t in targets), None))
                if remembered and combo.findData(remembered) >= 0:
                    combo.setCurrentIndex(combo.findData(remembered))
                combo.currentIndexChanged.connect(lambda _i, e=ext: self._target_changed(e))
                rl.addWidget(combo, 0, 2)
                self._columns(rl)
                self.combos[ext] = combo
                cl.addWidget(row)
            skipped = [e for e in found if e not in convertible]
            if skipped:
                row = QFrame(objectName="nogrow")
                rl = QGridLayout(row)
                rl.setContentsMargins(12, 7, 12, 7)
                n = sum(len(found[e]) for e in skipped)
                names = ", ".join(f".{e}" if e else "no extension" for e in skipped)
                rl.addWidget(_label(f"{n} file{'s' if n != 1 else ''} can't be converted and will be skipped ({names})",
                                    "muted"), 0, 0, 1, 3)
                cl.addWidget(row)
            self.groups_box.addWidget(card)
        if hasattr(self, "tokens"):
            self.apply_theme()
        self._refresh_footer()

    @staticmethod
    def _columns(grid: QGridLayout) -> None:
        grid.setColumnMinimumWidth(0, 70)
        grid.setColumnStretch(1, 1)
        grid.setColumnMinimumWidth(2, 150)

    def _target_changed(self, ext: str) -> None:
        self.settings.setValue(f"target/{ext}", self.target_for(ext))
        self._refresh_footer()

    def _refresh_footer(self) -> None:
        n = sum(len(self.found[e]) for e in self.combos) if self.combos else 0
        self.convert_btn.setText(f"Convert {n} file" + ("s" if n != 1 else ""))
        self.convert_btn.setEnabled(n > 0)
        self.opt_combine.setVisible(any(e in IMAGE_EXTS and self.target_for(e) == "pdf" for e in self.combos))

    # ---------- run ----------
    def _options(self) -> Options:
        return Options(save_images=self.opt_images.isChecked(), verify_tables=self.opt_verify.isChecked(),
                       combine_images=self.combine_visible() and self.opt_combine.isChecked())

    def start(self) -> None:
        opts = self._options()
        plan = plan_jobs(self.paths, {e: self.target_for(e) for e in self.combos}, opts)
        self.dropped: list[tuple[Path, str]] = []
        for need in tools.missing_tools(plan.jobs):
            if not self._provide(need):
                reason = ("needs Microsoft Office or LibreOffice" if need == "office"
                          else f"needs {TOOL_NAMES[need].split(' ')[0]}, which was not downloaded")
                keep = []
                for j in plan.jobs:
                    (self.dropped.append((j.sources[0], reason)) if need in j.route.needs else keep.append(j))
                plan.jobs = keep
        self.prepare_progress(plan.jobs)
        self.thread = QThread(self)
        self.worker = RunWorker(plan.jobs, opts, plan.skipped)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.event.connect(self._on_event)
        self.worker.done.connect(self._on_done)
        self.skipped = plan.skipped
        self.thread.start()

    def _provide(self, need: str) -> bool:
        """Ask before downloading a tool or installing LibreOffice. Returns True if it is available now."""
        if need == "office":
            ans = QMessageBox.question(self, "Office needed",
                                       "Some files need Microsoft Office or LibreOffice, and neither is installed.\n\n"
                                       "Install LibreOffice now with winget? Those files are skipped this time; "
                                       "convert them again once the install finishes.")
            if ans == QMessageBox.StandardButton.Yes:
                tools.install_libreoffice()
            return False
        mb = tools.PINNED[need].size / 1e6
        ans = QMessageBox.question(self, "Download needed",
                                   f"{TOOL_NAMES[need]} is needed for some of these files.\n\n"
                                   f"Download it now ({mb:.0f} MB, verified)? It is saved for next time.")
        if ans != QMessageBox.StandardButton.Yes:
            return False
        dlg = QProgressDialog(f"Downloading {TOOL_NAMES[need].split(' ')[0]}…", None, 0, 100, self)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)

        def progress(done: int, total: int):
            dlg.setValue(int(done * 100 / max(total, 1)))
            QApplication.processEvents()

        try:
            tools.download_tool(need, progress)
            return True
        except Exception as e:  # noqa: BLE001 — shown to the user, files skipped
            QMessageBox.warning(self, "Download failed", str(e))
            return False
        finally:
            dlg.close()

    def cancel(self) -> None:
        if self.worker is not None:
            self.worker.cancel.set()
            self.cancel_btn.setEnabled(False)
            self.cancel_btn.setText("Stopping after current files…")

    def prepare_progress(self, jobs) -> None:
        self.total, self.finished_count, self.t0 = len(jobs), 0, time.monotonic()
        self.running: dict[int, dict] = {}
        self.durations: list[float] = []
        self._clear_log()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self._update_count()
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("Cancel")
        self.now_label.setText("Starting…")
        self.timer.start()
        self._refresh_progress()
        self._show("progress")

    def eta_text(self) -> str:
        """Time left, from the real pace: seconds per page for paged files, files per second for the rest."""
        now = time.monotonic()
        left, partial = 0.0, False
        for r in self.running.values():
            if r["pages"] and r["first"] and r["pages"][0] > r["first"][1]:
                d, t = r["pages"]
                per_page = (now - r["first"][0]) / (d - r["first"][1])
                left += max((t - d) * per_page - (now - r["last"]), 0)
            elif r["n"]:  # no measured pace on this file yet: page count x remembered pace
                left += max(self._expected(r) - (now - r["start"]), 0)
            elif self.durations:
                left += max(sum(self.durations) / len(self.durations) - (now - r["start"]), 0)
            else:
                return "estimating time left…"
        waiting = self.total - self.finished_count - len(self.running)
        if waiting:
            if self.finished_count:
                left += waiting * (now - self.t0) / self.finished_count
            else:
                partial = True
        if left < 45:
            text = "less than a minute left"
        elif left < 90:
            text = "about 1 min left"
        else:
            text = f"about {round(left / 60)} min left"
        return text + (" on this file" if partial else "")

    def _pace(self) -> float:
        return float(self.settings.value("pace/page", PACE_S))

    def _load_s(self) -> float:
        return float(self.settings.value("pace/load", LOAD_S))

    def _expected(self, r: dict) -> float:
        """Seconds a paged file should take, model loading included while the models are not in memory."""
        return r["n"] * self._pace() + (0 if self.models_loaded else self._load_s())

    def _fraction(self, r: dict, now: float) -> float:
        """How far into the file: Docling's page count once it reports, a time-based guess until then.

        The guess keeps the bar moving from the first second; the bar never moves backwards."""
        if r["pages"]:
            f = r["pages"][0] / r["pages"][1]
        else:
            avg = self._expected(r) if r["n"] else (
                sum(self.durations) / len(self.durations) if self.durations else 20.0)
            f = min((now - r["start"]) / avg, 0.95)
        r["shown"] = max(r["shown"], f)
        return r["shown"]

    def _refresh_progress(self) -> None:
        now = time.monotonic()
        within = sum(self._fraction(r, now) for r in self.running.values())
        self.bar.setValue(int(1000 * (self.finished_count + within) / max(self.total, 1)))
        loading = [r for r in self.running.values() if r["docling"]] if not self.models_loaded else []
        self.load_box.setVisible(bool(loading))
        if loading:
            waited = now - min(r["start"] for r in loading)
            self.load_bar.setValue(int(1000 * min(waited / self._load_s(), 0.95)))
        elapsed = _elapsed(time.monotonic() - self.t0)
        self.elapsed_label.setText(elapsed if not self.running and not self.finished_count
                                   else f"{elapsed} · {self.eta_text()}")

    def _update_count(self) -> None:
        self.count_label.setText(f"{self.finished_count} <span style='font-size:13pt; font-weight:400; "
                                 f"color:{self.tokens['muted']}'>of {self.total}</span>")

    def _clear_log(self) -> None:
        while self.log_box.count():
            self.log_box.takeAt(0).widget().deleteLater()

    def _log(self, icon: str, text: str) -> None:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        color = {"ok": self.tokens["mark"], "warn": self.tokens["warn"], "bad": self.tokens["bad"]}[icon]
        ic = QLabel()
        ic.setPixmap(theme.icon_pixmap(icon, color, 16))
        rl.addWidget(ic)
        rl.addWidget(_label(text, "muted"), 1)
        self.log_box.insertWidget(0, row)
        while self.log_box.count() > 8:
            self.log_box.takeAt(self.log_box.count() - 1).widget().deleteLater()

    def _on_event(self, ev) -> None:
        name = ev.job.sources[0].name if len(ev.job.sources) == 1 else f"{len(ev.job.sources)} images"
        arrow = f"{name} → .{ev.job.route.dst}"
        now, bold = time.monotonic(), f"<b style='color:{self.tokens['ink']}'>{_html(name)}</b>"
        if ev.status == "started":
            self.running[id(ev.job)] = {"start": now, "pages": None, "first": None, "last": now, "shown": 0.0,
                                        "n": _page_count(ev.job), "docling": ev.job.route.lane == "docling"}
            self.now_label.setText(f"Now: {bold}")
        elif ev.status == "progress" and id(ev.job) in self.running:
            r = self.running[id(ev.job)]
            if not self.models_loaded:  # remember how long loading took, for the next first run
                self.models_loaded = True
                self.settings.setValue("pace/load", max(now - r["start"] - ev.progress[0] * self._pace(), 5.0))
            r["pages"], r["last"] = ev.progress, now
            r["first"] = r["first"] or (now, ev.progress[0])  # pace is measured from the first page on
            if ev.progress[0] > r["first"][1]:
                self.settings.setValue("pace/page", (now - r["first"][0]) / (ev.progress[0] - r["first"][1]))
            self.now_label.setText(f"Now: {bold} · page {ev.progress[0]} of {ev.progress[1]}")
        elif ev.status in ("done", "failed"):
            r = self.running.pop(id(ev.job), None)
            if r:
                self.durations.append(now - r["start"])
                self.models_loaded |= r["docling"] and ev.status == "done"
            self.finished_count += 1
            self._update_count()
        self._refresh_progress()
        if ev.status == "done":
            self._log("warn" if ev.detail else "ok", arrow + (f" · {ev.detail}" if ev.detail else ""))
        elif ev.status == "failed":
            self._log("bad", f"{arrow} · {ev.detail}")

    def _on_done(self, report, logs) -> None:
        self.timer.stop()
        self.thread.quit()
        self.thread.wait()
        self.thread, self.worker = None, None
        self.report, self.logs = report, logs
        n = len(report.done)
        self.done_title.setText(f"{n} file{'s' if n != 1 else ''} converted")
        extra = f" · {len(report.cancelled)} cancelled" if report.cancelled else ""
        self.done_sub.setText(f"in {_elapsed(time.monotonic() - self.t0)}{extra}")
        warned = {id(j) for j, _ in report.warnings}
        for key, val in [("Converted", n), ("Failed", len(report.failed)), ("To check", len(warned)),
                         ("Skipped", len(self.skipped) + len(self.dropped))]:
            self.stat_nums[key].setText(str(val))
        while self.issues_box.count():
            item = self.issues_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        issues = [("bad", j.sources[0].name, r) for j, r in report.failed]
        issues += [("warn", j.sources[0].name, w) for j, w in report.warnings]
        issues += [("warn", p.name, r) for p, r in self.dropped]
        for icon, name, text in issues[:200]:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(8)
            ic = QLabel(alignment=Qt.AlignmentFlag.AlignTop)
            ic.setPixmap(theme.icon_pixmap(icon, self.tokens["bad" if icon == "bad" else "warn"], 16))
            rl.addWidget(ic)
            msg = _label(f"<b style='color:{self.tokens['ink']}'>{_html(name)}</b> · {_html(text)}", "muted", rich=True)
            msg.setWordWrap(True)
            rl.addWidget(msg, 1)
            self.issues_box.addWidget(row)
        self.issues_box.addStretch()
        self.done_note.setText(f"Details in {logs[0].name}" if logs else "")
        self.open_btn.setEnabled(bool(report.done))
        self._show("done")
        QApplication.alert(self)  # flash the taskbar if the window is in the background
        self.finished.emit(report)
        if getattr(self, "close_when_done", False):
            QTimer.singleShot(0, self.close)

    def _open_output(self) -> None:
        if self.report.done:
            os.startfile(self.report.done[0].out_root)  # noqa: S606 — the user's own output folder

    def closeEvent(self, e):
        if self.worker is not None:  # finish the files already in progress, then close
            self.close_when_done = True
            self.cancel()
            e.ignore()
            return
        self.settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(e)
