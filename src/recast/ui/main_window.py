"""The flower is the window: no rectangle, no title bar. Empty -> files dropped -> converting -> done.

The window is a transparent square; only the flower (circle, petals, rim buttons, shadow) is painted, so the gaps
between petals pass clicks to whatever is behind. Docs: docs/design/mockup-v3.html."""
from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from math import cos, radians, sin
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QProgressDialog, QPushButton,
    QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from .. import links, tools
from ..links import Link, link_targets, links_in, plan_links
from ..paths import plan_jobs, scan
from ..registry import IMAGE_EXTS, Options, targets_for
from . import theme
from .cards import OptionsCard, ProblemsCard
from .flower import RC, SIZE, Flower
from .progress import Progress
from .settings import open_settings
from .worker import RunWorker

NAMES = {"md": "Markdown", "pdf": "PDF", "docx": "Word (DOCX)", "docx-clean": "Word, clean structure", "jpg": "JPG",
         "tar.gz": "TAR.GZ", "tar.xz": "TAR.XZ"}
SHORT = {"md": "Markdown", "docx": "Word", "docx-clean": "Word · clean", "tar.gz": "TAR.GZ", "tar.xz": "TAR.XZ"}
DEFAULTS = {"pdf": "md", "docx": "pdf", "doc": "pdf", "rtf": "pdf", "odt": "pdf", "xlsx": "pdf", "md": "docx",
            "mp4": "mkv", "link": "mp3"}
PREFERRED = ["png", "jpg", "mp4", "mp3", "wav", "zip", "pdf", "md", "docx"]  # first one a type can become
TOOL_NAMES = {"ffmpeg": "FFmpeg (video and audio)", "pandoc": "Pandoc (Markdown and documents)",
              "yt-dlp": "yt-dlp (downloads from video sites)"}
LINK_SHORT = {"mp3": "MP3", "m4a": "M4A", "opus": "Opus", "mp4": "MP4", "original": "Original", "md": "Transcript"}
LINK_NAMES = {"mp3": "MP3 audio", "m4a": "M4A audio (AAC)", "opus": "Opus audio", "mp4": "MP4 video (plays everywhere)",
              "original": "Original quality, as the site serves it", "md": "Transcript (Markdown)"}
DOCLING_SOURCES = {"pdf", "pptx", "png", "jpg", "tiff", "bmp", "webp"}
RIM = [("gear", "Options", -58), ("minimize", "Minimize", -42), ("close", "Close", -26)]  # degrees on the rim
CENTER = QRect(SIZE // 2 - 84, SIZE // 2 - 78, 168, 156)  # the controls inside the circle


def target_label(src: str, target: str) -> str:
    """Full name, for tooltips and the accessible name."""
    if src == "link":
        return LINK_NAMES[target]
    if src == "pdf" and target == "docx":
        return "Word, keep layout"  # Microsoft Word's own PDF reflow; "clean structure" is the Docling route
    return NAMES.get(target, target.upper())


def short_label(src: str, target: str) -> str:
    """Petal label."""
    if src == "link":
        return LINK_SHORT[target]
    if src == "pdf" and target == "docx":
        return "Word · layout"
    return SHORT.get(target, target.upper())


def _label(text: str = "", role: str | None = None, rich: bool = False) -> QLabel:
    lab = QLabel(text, alignment=Qt.AlignmentFlag.AlignCenter)
    if role:
        lab.setProperty("role", role)
    lab.setTextFormat(Qt.TextFormat.RichText if rich else Qt.TextFormat.PlainText)
    return lab


def _button(text: str, primary: bool = False, link: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        b.setProperty("primary", True)
    if link:
        b.setProperty("link", True)
    return b


def _elapsed(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def _k(tokens: int) -> str:
    return f"{tokens / 1000:.0f}k" if tokens >= 1000 else str(tokens)


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class MainWindow(QWidget):
    finished = Signal(object)  # runner.Report
    tokens_ready = Signal()  # PDF token estimates computed in the background
    links_ready = Signal()  # a lookup of dropped or pasted links finished
    _links_found = Signal(object, object, object)  # urls, [Link], [(url, reason)] — from the lookup thread

    def __init__(self, settings: QSettings | None = None):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.settings = settings or open_settings()
        self.progress = Progress(self.settings)
        self.paths: list[Path] = []
        self.links: list[Link] = []
        self.link_problems: list[tuple[Link, str]] = []
        self._looking_up: set[str] = set()
        self.found: dict[str, list[Path]] = {}
        self.choice: dict[str, str] = {}
        self.types: list[str] = []
        self.type_i = 0
        self.thread: QThread | None = None
        self.worker: RunWorker | None = None
        self.report = None
        self.setWindowTitle("Recast")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        self.setFixedSize(SIZE, SIZE)
        self._restore_position()

        self.flower = Flower(self)
        self.flower.setGeometry(0, 0, SIZE, SIZE)
        self.flower.petal_clicked.connect(self._petal_clicked)
        self.flower.more_clicked.connect(self._more_clicked)
        self.stack = QStackedWidget(self)
        self.stack.setGeometry(CENTER)
        self.pages: dict[str, QWidget] = {}
        self._build_empty()
        self._build_dropped()
        self._build_progress()
        self._build_done()
        self.rim: dict[str, QToolButton] = {}
        for name, tip, deg in RIM:
            b = QToolButton(self, objectName="rim")
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedSize(22, 22)
            b.move(int(SIZE / 2 + (RC - 1) * cos(radians(deg)) - 11), int(SIZE / 2 + (RC - 1) * sin(radians(deg)) - 11))
            self.rim[name] = b
        self.rim["gear"].clicked.connect(self._show_options)
        self.rim["minimize"].clicked.connect(self.showMinimized)
        self.rim["close"].clicked.connect(self.close)
        self.options = OptionsCard(self, self.settings)
        self.options.theme_combo.currentIndexChanged.connect(self._theme_chosen)
        self.options.changed.connect(lambda: self._refresh_dropped(petals=False))
        self.token_cache: dict[Path, int] = {}
        self.tokens_ready.connect(lambda: self._refresh_dropped(petals=False))
        self.problems = ProblemsCard(self)
        self._links_found.connect(self._on_links_found)
        QShortcut(QKeySequence.StandardKey.Paste, self, activated=self.paste)
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self._refresh_progress)
        self._show("empty")
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.apply_theme())
        self.apply_theme()

    def _restore_position(self) -> None:
        """Back where it was, unless that spot is off every screen now (no title bar to drag it back with)."""
        pos = self.settings.value("pos")
        if pos is not None and any(s.availableGeometry().intersects(QRect(pos, self.size()).adjusted(60, 60, -60, -60))
                                   for s in QGuiApplication.screens()):
            self.move(pos)
        elif screen := QGuiApplication.primaryScreen():
            self.move(screen.availableGeometry().center() - self.rect().center())

    # ---------- theme ----------
    def theme(self) -> str:
        chosen = self.settings.value("theme", "system")
        if chosen in ("light", "dark"):
            return chosen
        return "dark" if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"

    def toggle_theme(self) -> None:
        self.settings.setValue("theme", "light" if self.theme() == "dark" else "dark")
        self.apply_theme()

    def _theme_chosen(self) -> None:
        self.settings.setValue("theme", self.options.theme_combo.currentData())
        self.apply_theme()

    def apply_theme(self) -> None:
        self.tokens = theme.DARK if self.theme() == "dark" else theme.LIGHT
        qss = theme.qss(self.tokens)
        self.setStyleSheet(qss)
        self.options.setStyleSheet(qss)
        self.problems.setStyleSheet(qss)
        self.flower.set_tokens(self.tokens)
        for name, b in self.rim.items():
            b.setIcon(theme.icon_pixmap(name, self.tokens["muted"], 14))
        self.drop_icon.setPixmap(theme.icon_pixmap("drop", self.tokens["muted"], 26))
        self.done_icon.setPixmap(theme.icon_pixmap("ok", self.tokens["mark"], 34))

    # ---------- moving the window ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.flower.in_shape(e.position()) and self.windowHandle():
            self.windowHandle().startSystemMove()
            e.accept()
            return
        super().mousePressEvent(e)

    def moveEvent(self, e):
        self.settings.setValue("pos", self.pos())
        super().moveEvent(e)

    # ---------- pages ----------
    def _page(self, name: str) -> QVBoxLayout:
        page = QWidget(objectName="page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addStretch()
        self.pages[name] = page
        self.stack.addWidget(page)
        return lay

    @staticmethod
    def _end(lay: QVBoxLayout) -> None:
        lay.addStretch()

    @staticmethod
    def _centered(lay: QVBoxLayout, w: QWidget) -> None:
        lay.addWidget(w, 0, Qt.AlignmentFlag.AlignHCenter)

    def _build_empty(self) -> None:
        lay = self._page("empty")
        self.drop_icon = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.drop_icon)
        lay.addWidget(_label("Drop files", "title"))
        lay.addWidget(_label("or folders", "muted"))
        browse = _button("Browse…", link=True)
        browse.clicked.connect(self._pick_files)
        lay.addSpacing(4)
        self._centered(lay, browse)
        self._end(lay)

    def _build_dropped(self) -> None:
        lay = self._page("dropped")
        row = QHBoxLayout()
        row.setSpacing(0)
        self.prev_btn, self.next_btn = QToolButton(objectName="arrow"), QToolButton(objectName="arrow")
        self.prev_btn.setText("‹")
        self.next_btn.setText("›")
        self.prev_btn.setAccessibleName("Previous file type")
        self.next_btn.setAccessibleName("Next file type")
        self.prev_btn.clicked.connect(self.prev_type)
        self.next_btn.clicked.connect(self.next_type)
        self.type_label = _label("", "type")
        row.addWidget(self.prev_btn)
        row.addWidget(self.type_label, 1)
        row.addWidget(self.next_btn)
        lay.addLayout(row)
        self.dots = _label("", "dots", rich=True)
        lay.addWidget(self.dots)
        self.count_line = _label("", "small")
        lay.addWidget(self.count_line)
        lay.addSpacing(4)
        self.convert_btn = _button("Convert", primary=True)
        self.convert_btn.setFixedWidth(124)
        self.convert_btn.clicked.connect(self.start)
        self._centered(lay, self.convert_btn)
        clear = _button("Clear", link=True)
        clear.clicked.connect(self.clear)
        self._centered(lay, clear)
        self._end(lay)

    def _build_progress(self) -> None:
        lay = self._page("progress")
        self.count_label = _label("", "big", rich=True)
        lay.addWidget(self.count_label)
        self.eta_label = _label("", "small")
        lay.addWidget(self.eta_label)
        self.now_label = _label("", "small")
        self.now_label.setFixedWidth(150)
        lay.addWidget(self.now_label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.load_bar = QProgressBar(textVisible=False, objectName="loadBar")
        self.load_bar.setRange(0, 1000)
        self.load_bar.setFixedWidth(96)
        self.load_bar.setToolTip("The first run also downloads Docling's models, which takes a few minutes.")
        self._centered(lay, self.load_bar)
        self.cancel_btn = _button("Cancel", link=True)
        self.cancel_btn.clicked.connect(self.cancel)
        lay.addSpacing(2)
        self._centered(lay, self.cancel_btn)
        self._end(lay)

    def _build_done(self) -> None:
        lay = self._page("done")
        self.done_icon = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.done_icon)
        self.done_title = _label("", "title")
        lay.addWidget(self.done_title)
        self.token_line = _label("", "small")
        lay.addWidget(self.token_line)
        self.problems_btn = _button("", link=True)
        self.problems_btn.setProperty("tone", "warn")
        self.problems_btn.clicked.connect(lambda: self.problems.show_beside(self))
        self._centered(lay, self.problems_btn)
        self.open_btn = _button("Open folder")
        self.open_btn.clicked.connect(self._open_output)
        lay.addSpacing(2)
        self._centered(lay, self.open_btn)
        lay.addWidget(_label("or drop more files", "small"))
        self._end(lay)

    def _show(self, name: str) -> None:
        self.stack.setCurrentWidget(self.pages[name])
        mode = {"empty": "buds", "dropped": "petals", "progress": "single", "done": "none"}[name]
        self.flower.set_mode(mode)
        self.flower.set_progress(None if name != "progress" else self.progress.fraction())
        self.rim["gear"].setVisible(name in ("empty", "dropped"))

    def page(self) -> str:
        return next(k for k, v in self.pages.items() if v is self.stack.currentWidget())

    # ---------- files ----------
    def dragEnterEvent(self, e):
        if (e.mimeData().hasUrls() or e.mimeData().hasText()) and self.thread is None:
            e.acceptProposedAction()
            self.flower.set_drag_hover(True)

    def dragLeaveEvent(self, e):
        self.flower.set_drag_hover(False)

    def dropEvent(self, e):
        self.flower.set_drag_hover(False)
        if self.thread is None:
            self._take(e.mimeData())

    def paste(self) -> None:
        """Ctrl+V: links (or files copied in Explorer) from the clipboard. Read only now, never watched."""
        if self.thread is None:
            self._take(QApplication.clipboard().mimeData())

    def _take(self, mime) -> None:
        files = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]
        web = [u.toString() for u in mime.urls() if not u.isLocalFile()]
        urls = links_in(" ".join(web) or (mime.text() if not files else ""))
        if files or not urls:
            self.add_paths(files)
        if urls:
            self.add_links(urls)

    def receive(self, paths: list[Path]) -> None:
        """Paths from a second launch (Explorer's "Convert with Recast"): shown now, or after the current run."""
        if self.thread is not None:
            self.pending = getattr(self, "pending", []) + list(paths)
        elif paths:
            self.add_paths(paths)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _pick_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Add files")
        self.add_paths([Path(f) for f in files])

    def add_paths(self, paths: list[Path]) -> None:
        if self.page() == "done":
            self._forget()
        self.paths += [p for p in paths if p not in self.paths]
        self.found = scan(self.paths)
        self._regroup()
        self._estimate_tokens(self.found.get("pdf", []))

    def _forget(self) -> None:
        self.paths, self.links, self.link_problems, self._looking_up = [], [], [], set()

    def _regroup(self, show: str | None = None) -> None:
        """Recompute the types from the files and links, then show them (`show`: the type to switch to)."""
        self.found = {e: v for e, v in self.found.items() if e != "link"}
        if self.links or self.link_problems or self._looking_up:
            self.found["link"] = list(self.links)
        convertible = [e for e in self.found if self._targets(e)]
        self.types = sorted(convertible, key=lambda e: -len(self.found[e]))
        for ext in self.types:
            self.choice.setdefault(ext, self._remembered(ext))
            if self.choice[ext] not in self._targets(ext):  # e.g. MP4 picked, then every link is audio-only
                self.choice[ext] = self._remembered(ext)
        self.type_i = self.types.index(show) if show in self.types else min(self.type_i, max(len(self.types) - 1, 0))
        self._show("dropped" if self.types else "empty")
        self._refresh_dropped()

    # ---------- links ----------
    def add_links(self, urls: list[str]) -> None:
        """Look the links up off the UI thread; links_ready fires when they are on the circle."""
        if self.thread is not None:
            return
        if self.page() == "done":
            self._forget()
        known = {lk.url for lk in self.links} | self._looking_up
        new = [u for u in dict.fromkeys(urls) if u not in known]
        if not new:
            return
        if tools.find_tool("yt-dlp") is None and not self._provide("yt-dlp"):
            return
        self._looking_up |= set(new)
        cookies = self.settings.value("links/signin", "") or ""

        def one(url: str):
            try:
                return links.lookup(url, cookies)
            except LookupError as e:
                return str(e)
            except Exception as e:  # noqa: BLE001 — shown with the link, never lost
                return f"{type(e).__name__}: {e}"

        def work():
            with ThreadPoolExecutor(4) as ex:
                results = list(ex.map(one, new))
            found = [lk for r in results if isinstance(r, list) for lk in r]
            problems = [(u, r) for u, r in zip(new, results) if isinstance(r, str)]
            try:
                self._links_found.emit(new, found, problems)
            except RuntimeError:  # the window was closed meanwhile
                pass

        threading.Thread(target=work, daemon=True).start()
        self._regroup(show="link")

    def _on_links_found(self, urls, found, problems) -> None:
        asked = {u for u in urls if u in self._looking_up}  # Clear during the lookup drops its results
        self._looking_up -= asked
        if asked:
            have = {lk.url for lk in self.links}
            for lk in found:
                if lk.url not in have:
                    self.links.append(lk)
                    have.add(lk.url)
            self.link_problems += [(Link(u), r) for u, r in problems if u in asked]
            self._regroup(show="link")
        self.links_ready.emit()

    def _targets(self, ext: str) -> list[str]:
        return link_targets(self.links) if ext == "link" else targets_for(ext)

    def _link_line(self) -> str:
        def cut(s: str) -> str:
            return s if len(s) <= 28 else s[:27] + "…"

        n, bad = len(self.links), len(self.link_problems)
        if self._looking_up:
            k = len(self._looking_up)
            line = f"Looking up {k} link{'s' if k != 1 else ''}…"
        elif n == 1:
            line = cut(self.links[0].name)
        elif n:
            line = f"{n} videos"
        else:
            return cut(self.link_problems[0][1]) if bad == 1 else f"{bad} links failed"
        return line + (f" · {bad} failed" if bad else "")

    def _estimate_tokens(self, pdfs: list[Path]) -> None:
        """Token estimates from the PDFs' text layer, off the UI thread so a big drop doesn't freeze the window."""
        todo = [p for p in pdfs if p not in self.token_cache]
        if not todo:
            return
        import threading

        from ..converters.pdf_md import estimate_pdf_tokens

        def work():
            for p in todo:
                try:
                    self.token_cache[p] = estimate_pdf_tokens(p)
                except Exception:  # noqa: BLE001 — an unreadable PDF just has no estimate
                    self.token_cache[p] = 0
            self.tokens_ready.emit()

        threading.Thread(target=work, daemon=True).start()

    def clear(self) -> None:
        self._forget()
        self.found, self.types, self.type_i = {}, [], 0
        self._show("empty")

    def _remembered(self, ext: str) -> str:
        targets = self._targets(ext)
        for t in (self.settings.value(f"target/{ext}"), DEFAULTS.get(ext), *PREFERRED):
            if t in targets:
                return t
        return targets[0]

    def group_exts(self) -> list[str]:
        return list(self.types)

    def unconvertible_exts(self) -> list[str]:
        return [e for e in self.found if not targets_for(e)]

    def current_type(self) -> str:
        return self.types[self.type_i] if self.types else ""

    def next_type(self) -> None:
        if self.types:
            self.type_i = (self.type_i + 1) % len(self.types)
            self._refresh_dropped()

    def prev_type(self) -> None:
        if self.types:
            self.type_i = (self.type_i - 1) % len(self.types)
            self._refresh_dropped()

    def target_for(self, ext: str) -> str:
        return self.choice[ext]

    def target_tip(self, ext: str, target: str) -> str:
        return target_label(ext, target)

    def set_target(self, ext: str, target: str) -> None:
        self.choice[ext] = target
        self.settings.setValue(f"target/{ext}", target)
        if ext == self.current_type():
            self.flower.set_chosen(target)
        self._refresh_dropped(petals=False)

    def petal_order(self, ext: str) -> list[str]:
        """The type's default on top, then the rest in registry order; picking a petal never moves it."""
        targets = self._targets(ext)
        first = next((t for t in (DEFAULTS.get(ext), *PREFERRED) if t in targets), targets[0])
        return [first] + [t for t in targets if t != first]

    def targets_shown(self) -> list[tuple[str, str]]:
        ext = self.current_type()
        return [(t, short_label(ext, t)) for t in self.petal_order(ext)] if ext else []

    def combine_visible(self) -> bool:
        return any(e in IMAGE_EXTS and self.choice.get(e) == "pdf" for e in self.types)

    def _petal_clicked(self, key: str) -> None:
        self.set_target(self.current_type(), key)

    def _more_clicked(self) -> None:
        from PySide6.QtWidgets import QMenu

        ext, menu = self.current_type(), QMenu(self)
        for t in self.petal_order(ext)[11:]:
            menu.addAction(target_label(ext, t), lambda t=t: self.set_target(ext, t))
        menu.exec(self.cursor().pos())

    def _refresh_dropped(self, petals: bool = True) -> None:
        ext = self.current_type()
        if not ext:
            return
        if petals:
            tips = {t: target_label(ext, t) for t in self._targets(ext)}
            self.flower.set_petals(self.targets_shown(), self.choice[ext], tips)
        many = len(self.types) > 1
        self.type_label.setText("LINKS" if ext == "link" else ext.upper())
        self.prev_btn.setVisible(many)
        self.next_btn.setVisible(many)
        self.dots.setVisible(many)
        self.dots.setText(" ".join(
            f"<span style='color:{self.tokens['accent' if i == self.type_i else 'line_strong']}'>●</span>"
            for i in range(len(self.types))))
        n_type, n_all = len(self.found[ext]), sum(len(self.found[e]) for e in self.types)
        skipped = sum(len(v) for e, v in self.found.items() if e not in self.types)
        files = f"{n_type} file{'s' if n_type != 1 else ''}"
        line = f"{n_type} of {n_all} files" if many else files
        if ext == "pdf" and (tok := sum(self.token_cache.get(p, 0) for p in self.found[ext])):
            line += f" · ≈ {_k(tok)} tokens"
        self.count_line.setText(line + (f" · {skipped} skipped" if skipped else ""))
        self.count_line.setToolTip("Can't be converted: " + ", ".join(
            f".{e}" if e else "no extension" for e in self.unconvertible_exts()) if skipped else "")
        if ext == "link":
            self.count_line.setText(self._link_line())
            self.count_line.setToolTip("\n".join(f"{lk.url} · {r}" for lk, r in self.link_problems))
        if self.types == ["link"]:
            self.convert_btn.setText(f"Download {n_all} videos" if n_all > 1 else "Download")
        else:
            self.convert_btn.setText(f"Convert {n_all}" if many else "Convert")
        self._options_for_current()
        self.convert_btn.setEnabled(self._pages_valid() and self._clip_valid() and n_all > 0 and not self._looking_up)

    # ---------- options ----------
    def _applies(self) -> dict[str, bool]:
        ext = self.current_type()
        target = self.choice.get(ext, "")
        to_md = target == "md" and ext in DOCLING_SOURCES
        return {"save_images": to_md, "verify_tables": to_md and ext == "pdf",
                "combine": ext in IMAGE_EXTS and target == "pdf", "theme": True,
                "pages": ext == "pdf" and target in ("md", "docx-clean"), "split": to_md,
                "clip": ext == "link", "signin": ext == "link", "folder": ext == "link"}

    def _options_for_current(self) -> None:
        ext = self.current_type()
        self.options.show_for("links" if ext == "link" else ext, short_label(ext, self.choice[ext]) if ext else "", self._applies())

    def _pages_apply(self) -> bool:
        return "pdf" in self.types and self.choice.get("pdf") in ("md", "docx-clean")

    def _pages_valid(self) -> bool:
        """The pages field must parse whenever a PDF in the drop uses it, whichever type is on screen."""
        from ..split import parse_pages

        try:
            parse_pages(self.options.pages.text()) if self._pages_apply() else None
            return True
        except ValueError:
            return False

    def _clip_valid(self) -> bool:
        """The clip field must parse whenever links are in the drop, whichever type is on screen."""
        return "link" not in self.types or self.options.clip_ok()

    def options_card(self) -> OptionsCard:
        self._options_for_current()
        return self.options

    def _show_options(self) -> None:
        self.options_card().show_beside(self)

    def _options(self) -> Options:
        box = self.options.boxes
        pages = None
        if self._pages_apply():
            from ..split import parse_pages

            pages = parse_pages(self.options.pages.text())
        return Options(save_images=box["save_images"].isChecked(), verify_tables=box["verify_tables"].isChecked(),
                       combine_images=self.combine_visible() and box["combine"].isChecked(), pages=pages,
                       split_tokens=self.options.split_k.value() * 1000 if box["split"].isChecked() else 0,
                       cookies=self.options.signin.currentData() or "",
                       clip=self.options.clip_range() if "link" in self.types else None)

    # ---------- run ----------
    def start(self) -> None:
        opts = self._options()
        plan = plan_jobs(self.paths, {e: self.choice[e] for e in self.types if e != "link"}, opts)
        if self.links:
            plan.jobs += plan_links(self.links, self.choice["link"], self.options.links_folder(),
                                    {j.dst for j in plan.jobs})
        self.dropped: list[tuple[Path | Link, str]] = list(self.link_problems)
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
            self.cancel_btn.setText("Stopping…")

    def prepare_progress(self, jobs) -> None:
        self.progress.prepare(jobs)
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("Cancel")
        self._show("progress")
        self.timer.start()
        self._refresh_progress()

    def eta_text(self) -> str:
        return self.progress.eta_text()

    def _refresh_progress(self) -> None:
        p = self.progress
        self.flower.set_progress(p.fraction())
        done, total = p.counts
        self.count_label.setText(f"{done}<span style='font-size:11pt; font-weight:400; "
                                 f"color:{self.tokens['muted']}'> of {total}</span>")
        loading = p.loading_models()
        self.load_bar.setVisible(loading is not None)
        if loading is not None:
            self.load_bar.setValue(int(1000 * loading))
        started = bool(p.running or p.finished)
        self.eta_label.setText(p.eta_text() if started else _elapsed(p.elapsed()))
        now = p.now_text()
        name, _, page = now.rpartition(" · ") if " · page " in now else (now, "", "")
        fm = self.now_label.fontMetrics()
        self.now_label.setText(fm.elidedText(name, Qt.TextElideMode.ElideMiddle, 150) + (f"\n{page}" if page else ""))
        self.now_label.setToolTip("\n".join(text for _, text in p.recent) or now)

    def _on_event(self, ev) -> None:
        self.progress.on_event(ev)
        self._refresh_progress()

    def _on_done(self, report, logs) -> None:
        self.timer.stop()
        self.thread.quit()
        self.thread.wait()
        self.thread, self.worker = None, None
        self.report, self.logs = report, logs
        n = len(report.done)
        self.done_title.setText(f"{n} converted" + (f" · {len(report.cancelled)} cancelled" if report.cancelled else ""))
        mds = [p for outs in report.outputs.values() for p in outs if p.suffix == ".md" and p.is_file()]
        tok = sum(p.stat().st_size for p in mds) // 4  # bytes ~ characters: the same rough estimate as before
        parts = sum(1 for p in mds if " (part " in p.name)
        self.token_line.setText(f"Markdown ≈ {_k(tok)} tokens" + (f" · {parts} parts" if parts else ""))
        self.token_line.setVisible(bool(mds))
        warned = {id(j) for j, _ in report.warnings}
        issues = [(f"<b>{_html(j.sources[0].name)}</b> · {_html(r)}", "bad") for j, r in report.failed]
        issues += [(f"<b>{_html(j.sources[0].name)}</b> · {_html(w)}", "warn") for j, w in report.warnings]
        issues += [(f"<b>{_html(p.name)}</b> · {_html(r)}", "warn") for p, r in self.dropped]
        parts = []
        if report.failed:
            parts.append(f"{len(report.failed)} failed")
        if warned:
            parts.append(f"{len(warned)} to check")
        if self.dropped or self.skipped:
            parts.append(f"{len(self.dropped) + len(self.skipped)} skipped")
        self.problems_btn.setText(" · ".join(parts) + " ›" if parts else "")
        self.problems_btn.setVisible(bool(parts))
        self.problems.fill(issues, f"Details in {logs[0].name}" if logs else "")
        self.open_btn.setEnabled(bool(report.done))
        self._forget()
        self._show("done")
        QApplication.alert(self)  # flash the taskbar if the window is in the background
        self.finished.emit(report)
        if getattr(self, "close_when_done", False):
            QTimer.singleShot(0, self.close)
        elif pending := getattr(self, "pending", []):
            self.pending = []
            self.add_paths(pending)

    def _open_output(self) -> None:
        if self.report and self.report.done:
            os.startfile(self.report.done[0].out_root)  # noqa: S606 — the user's own output folder

    def closeEvent(self, e):
        if self.worker is not None:  # finish the files already in progress, then close
            self.close_when_done = True
            self.cancel()
            e.ignore()
            return
        self.settings.setValue("pos", self.pos())
        super().closeEvent(e)
