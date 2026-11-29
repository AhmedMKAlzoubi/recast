from pathlib import Path

import pytest
from PIL import Image


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    from recast.registry import load_all

    load_all()
    return QApplication.instance() or QApplication([])


@pytest.fixture
def settings(tmp_path, qapp):
    from PySide6.QtCore import QSettings

    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


def wait_for(signal, timeout_ms: int):
    from PySide6.QtCore import QEventLoop, QTimer

    loop, got = QEventLoop(), []
    signal.connect(lambda *a: (got.append(a), loop.quit()))
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    assert got, "timed out"
    return got[0]


def make_png(path: Path) -> Path:
    Image.new("RGB", (8, 8), "red").save(path)
    return path


def test_drop_groups_and_convert(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    src = tmp_path / "in"
    src.mkdir()
    make_png(src / "a.png")
    (src / "b.xyz").write_text("x")
    w = MainWindow(settings)
    w.add_paths([src])
    assert "png" in w.group_exts() and "xyz" in w.unconvertible_exts()
    assert w.page() == "dropped"
    w.set_target("png", "jpg")
    w.start()
    (report,) = wait_for(w.finished, 60000)
    assert (tmp_path / "in_converted" / "a.jpg").exists() and len(report.done) == 1
    assert w.page() == "done"


def test_target_choice_remembered(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    make_png(tmp_path / "a.png")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "a.png"])
    w.set_target("png", "webp")
    w2 = MainWindow(settings)
    w2.add_paths([tmp_path / "a.png"])
    assert w2.target_for("png") == "webp"


def test_default_targets(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    for name in ["d.pdf", "e.docx"]:
        (tmp_path / name).write_bytes(b"x")
    w = MainWindow(settings)
    w.add_paths([tmp_path])
    assert w.target_for("pdf") == "md" and w.target_for("docx") == "pdf"


def test_sensible_image_defaults(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    make_png(tmp_path / "a.png")
    Image.new("RGB", (8, 8)).save(tmp_path / "b.jpg")
    w = MainWindow(settings)
    w.add_paths([tmp_path])
    assert w.target_for("jpg") == "png" and w.target_for("png") == "jpg"


def test_combine_option_only_for_images_to_pdf(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    make_png(tmp_path / "a.png")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "a.png"])
    w.set_target("png", "jpg")
    assert not w.combine_visible()
    w.set_target("png", "pdf")
    assert w.combine_visible()


def test_theme_toggle_persists(settings):
    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    first = w.theme()
    w.toggle_theme()
    assert w.theme() != first and MainWindow(settings).theme() == w.theme()


def test_cancel_returns_to_done_page(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    for i in range(30):
        make_png(tmp_path / f"{i}.png")
    w = MainWindow(settings)
    w.add_paths([tmp_path])
    w.set_target("png", "bmp")
    w.start()
    w.cancel()
    (report,) = wait_for(w.finished, 60000)
    assert len(report.done) + len(report.cancelled) + len(report.failed) == 30 and w.page() == "done"


def test_closing_mid_run_waits_for_current_files(tmp_path, settings):
    from PySide6.QtWidgets import QApplication

    from recast.ui.main_window import MainWindow

    for i in range(30):
        make_png(tmp_path / f"{i}.png")
    w = MainWindow(settings)
    w.show()
    w.add_paths([tmp_path])
    w.set_target("png", "bmp")
    w.start()
    w.close()
    assert w.isVisible()  # close waits for the files already being converted
    wait_for(w.finished, 60000)
    QApplication.processEvents()
    assert not w.isVisible()
    out = tmp_path.parent / f"{tmp_path.name}_converted"
    assert not any(p.name.startswith("~recast-") for d in (tmp_path, out) for p in d.rglob("*"))


def test_pdf_offers_both_word_modes(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    (tmp_path / "ds.pdf").write_bytes(b"x")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "ds.pdf"])
    shown = dict(w.targets_shown())
    assert shown["docx"] == "Word · layout" and shown["docx-clean"] == "Word · clean"
    assert w.target_tip("pdf", "docx") == "Word, keep layout" and w.target_tip("pdf", "docx-clean") == "Word, clean structure"


def test_window_is_frameless_and_translucent(settings):
    from PySide6.QtCore import Qt

    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    assert w.windowFlags() & Qt.WindowType.FramelessWindowHint and w.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


def test_mixed_drop_switches_types_and_keeps_choices(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    make_png(tmp_path / "a.png")
    (tmp_path / "b.pdf").write_bytes(b"x")
    w = MainWindow(settings)
    w.add_paths([tmp_path])
    first = w.current_type()
    w.next_type()
    assert w.current_type() != first
    w.set_target("png", "webp")
    w.next_type()  # two types: back to the first
    assert w.target_for("png") == "webp" and w.current_type() == first


def test_clicking_a_petal_sets_the_target(tmp_path, settings):
    from math import cos, radians, sin

    from PySide6.QtCore import QPointF

    from recast.ui.flower import petal_angles
    from recast.ui.main_window import MainWindow

    make_png(tmp_path / "a.png")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "a.png"])
    keys = [k for k, _ in w.targets_shown()]
    a = petal_angles(len(keys))[keys.index("webp")]
    w.flower.click(QPointF(230 + 162 * cos(radians(a)), 230 + 162 * sin(radians(a))))
    assert w.target_for("png") == "webp"


def test_drop_on_a_petal_is_accepted(tmp_path, settings):
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    from recast.ui.main_window import MainWindow

    make_png(tmp_path / "a.png")
    w = MainWindow(settings)
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(str(tmp_path / "a.png"))])
    ev = QDropEvent(QPointF(230, 40), Qt.DropAction.CopyAction, md, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    w.dropEvent(ev)
    assert w.page() == "dropped"


def test_options_card_shows_only_relevant_options(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    (tmp_path / "d.pdf").write_bytes(b"x")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "d.pdf"])
    names = w.options_card().visible_options()
    assert {"save_images", "verify_tables", "theme"} <= set(names) and "combine" not in names


def test_pages_field_checks_its_input(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    (tmp_path / "d.pdf").write_bytes(b"x")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "d.pdf"])
    card = w.options_card()
    assert {"pages", "split"} <= set(card.visible_options())
    card.pages.setText("abc")
    assert not w.convert_btn.isEnabled()
    card.pages.setText("2-3")
    assert w.convert_btn.isEnabled() and w._options().pages == (2, 3)
    card.boxes["split"].setChecked(True)
    card.split_k.setValue(120)
    assert w._options().split_tokens == 120_000


def test_pdf_token_estimate_shows_on_the_circle(tmp_path, settings):
    import shutil

    from recast.ui.main_window import MainWindow

    shutil.copy(Path(__file__).parent / "fixtures" / "synthetic_datasheet.pdf", tmp_path / "ds.pdf")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "ds.pdf"])
    wait_for(w.tokens_ready, 10000)
    assert "≈" in w.count_line.text() and "tokens" in w.count_line.text()


def test_bad_pages_block_convert_from_any_type(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    (tmp_path / "d.pdf").write_bytes(b"x")
    make_png(tmp_path / "a.png")
    w = MainWindow(settings)
    w.add_paths([tmp_path])
    while w.current_type() != "pdf":
        w.next_type()
    w.options_card().pages.setText("abc")
    w.next_type()  # now on PNG, where the pages row is hidden
    assert w.current_type() == "png" and not w.convert_btn.isEnabled()


def test_forwarded_paths_wait_while_converting(tmp_path, settings):
    from recast.ui.main_window import MainWindow

    for i in range(30):
        make_png(tmp_path / f"{i}.png")
    later = make_png(tmp_path.parent / f"{tmp_path.name}-later.png")
    w = MainWindow(settings)
    w.add_paths([tmp_path])
    w.set_target("png", "bmp")
    w.start()
    w.receive([later])  # a second launch while converting: kept, not lost
    wait_for(w.finished, 60000)
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    assert w.page() == "dropped" and w.paths == [later]


def test_saved_position_off_screen_comes_back(settings):
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QGuiApplication

    from recast.ui.main_window import MainWindow

    settings.setValue("pos", QPoint(-20000, -20000))  # e.g. a second monitor that was unplugged
    w = MainWindow(settings)
    visible = any(s.availableGeometry().intersects(QRect(w.pos(), w.size())) for s in QGuiApplication.screens())
    assert visible


# ---------- links ----------
@pytest.fixture
def fake_lookup(monkeypatch):
    """Links look themselves up instantly: the title is the url's last character; urls ending in 'bad' fail."""
    from recast import links, tools
    from recast.links import Link

    def lookup(url, cookies=""):
        if url.endswith("bad"):
            raise LookupError("offline")
        return [Link(url, title=url[-1])]

    monkeypatch.setattr(links, "lookup", lookup)
    real = tools.find_tool
    monkeypatch.setattr(tools, "find_tool", lambda n: Path("C:/fake/yt-dlp.exe") if n == "yt-dlp" else real(n))


def test_drop_links_shows_link_petals(settings, fake_lookup):
    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    w.add_links(["https://y/a", "https://y/b"])
    wait_for(w.links_ready, 5000)
    assert w.current_type() == "link" and w.target_for("link") == "mp3" and w.type_label.text() == "LINKS"
    assert [k for k, _ in w.targets_shown()][:1] == ["mp3"] and w.convert_btn.text() == "Download 2 videos"
    assert dict(w.targets_shown())["md"] == "Transcript" and w.convert_btn.isEnabled()


def test_failed_lookup_listed_others_kept(settings, fake_lookup):
    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    w.add_links(["https://y/a", "https://y/bad"])
    wait_for(w.links_ready, 5000)
    assert [lk.url for lk in w.links] == ["https://y/a"] and "1 failed" in w.count_line.text()
    assert "offline" in w.count_line.toolTip()


def test_only_failed_links_show_the_reason(settings, fake_lookup):
    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    w.add_links(["https://y/bad"])
    wait_for(w.links_ready, 5000)
    assert w.page() == "dropped" and "offline" in w.count_line.text() and not w.convert_btn.isEnabled()


def test_paste_adds_links(settings, fake_lookup, qapp):
    from PySide6.QtWidgets import QApplication

    from recast.ui.main_window import MainWindow

    QApplication.clipboard().setText("https://y/a https://y/a")
    w = MainWindow(settings)
    w.paste()
    wait_for(w.links_ready, 5000)
    assert len(w.links) == 1


def test_transcript_petal_only_with_subs(settings, monkeypatch, fake_lookup):
    from recast import links
    from recast.links import Link
    from recast.ui.main_window import MainWindow

    monkeypatch.setattr(links, "lookup", lambda u, c="": [Link(u, title="t", has_subs=False)])
    w = MainWindow(settings)
    w.add_links(["https://y/a"])
    wait_for(w.links_ready, 5000)
    assert "md" not in [k for k, _ in w.targets_shown()] and w.convert_btn.text() == "Download"


def test_link_options_rows_and_bad_clip(settings, fake_lookup):
    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    w.add_links(["https://y/a"])
    wait_for(w.links_ready, 5000)
    assert {"clip", "signin", "save_to"} <= set(w.options_card().visible_options())
    w.options.clip.setText("3:00-1:00")
    assert not w.convert_btn.isEnabled()
    w.options.clip.setText("1:00-3:00")
    assert w.convert_btn.isEnabled() and w._options().clip == (60.0, 180.0)


def test_signin_choice_reaches_options(settings, fake_lookup):
    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    w.add_links(["https://y/a"])
    wait_for(w.links_ready, 5000)
    w.options.signin.setCurrentIndex(w.options.signin.findData("firefox"))
    assert w._options().cookies == "firefox" and settings.value("links/signin") == "firefox"


def test_mixed_drop_keeps_links_after_adding_files(settings, fake_lookup, tmp_path):
    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    w.add_links(["https://y/a"])
    wait_for(w.links_ready, 5000)
    w.add_paths([make_png(tmp_path / "a.png")])
    assert set(w.group_exts()) == {"link", "png"}
    w.clear()
    assert w.links == [] and w.page() == "empty"


# ---------- after the first real use ----------
def _finish_with_problem(w, tmp_path, warnings=1):
    from PySide6.QtCore import QThread

    from recast.paths import Job
    from recast.registry import Route
    from recast.runner import Report

    md = tmp_path / "DS.md"
    md.write_text("x" * 400000, "utf-8")
    j = Job((tmp_path / "DS.pdf",), md, Route("pdf", "md", None, "docling"), tmp_path)
    w.thread, w.skipped, w.dropped = QThread(w), [], []
    w._on_done(Report(done=[j], warnings=[(j, f"table on page {i} may be wrong") for i in range(warnings)],
                      outputs={md: [md]}))


def test_done_page_fits_tokens_and_problems(settings, tmp_path, qapp):
    from PySide6.QtWidgets import QApplication

    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    w.show()
    _finish_with_problem(w, tmp_path)
    QApplication.processEvents()
    lay = w.pages["done"].layout()
    for i in range(lay.count()):
        wd = lay.itemAt(i).widget()
        if wd is not None and wd.isVisible():
            assert wd.height() >= wd.sizeHint().height(), (wd.text() if hasattr(wd, "text") else wd)


def test_no_log_file_and_long_problem_lists_say_how_many_more(settings, tmp_path):
    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    _finish_with_problem(w, tmp_path, warnings=205)
    assert not list(tmp_path.rglob("recast-log.txt"))
    assert w.problems.note.text() == "and 5 more"


def test_one_progress_bar_only(settings):
    from PySide6.QtWidgets import QProgressBar

    from recast.ui.main_window import MainWindow

    assert MainWindow(settings).findChildren(QProgressBar) == []


def test_empty_circle_offers_links(settings, fake_lookup, qapp):
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton

    from recast.ui.main_window import MainWindow

    w = MainWindow(settings)
    page = w.pages["empty"]
    assert {"Drop files", "folders or links too"} <= {lab.text() for lab in page.findChildren(QLabel)}
    [paste] = [b for b in page.findChildren(QPushButton) if b.text() == "Paste a link"]
    QApplication.clipboard().setText("https://y/a")
    paste.click()
    wait_for(w.links_ready, 5000)
    assert [lk.url for lk in w.links] == ["https://y/a"]


def test_save_to_chosen_folder(settings, tmp_path):
    from recast.links import default_folder
    from recast.ui.main_window import MainWindow

    dest = tmp_path / "dest"
    w = MainWindow(settings)
    assert w.options.save_to() is None and w.options.links_folder() == default_folder()
    assert "save_to" in w.options_card().visible_options()  # an app setting: shown for every type
    settings.setValue("out/folder", str(dest))
    w = MainWindow(settings)
    assert w.options.save_to_combo.currentData() == str(dest) and w.options.links_folder() == dest
    (tmp_path / "in").mkdir()
    w.add_paths([make_png(tmp_path / "in" / "a.png")])
    w.set_target("png", "jpg")
    w.start()
    wait_for(w.finished, 60000)
    assert (dest / "a.jpg").exists() and not (tmp_path / "in" / "a.jpg").exists()


def test_save_to_back_next_to_original(settings, tmp_path):
    from recast.ui.main_window import MainWindow

    settings.setValue("out/folder", str(tmp_path / "dest"))
    w = MainWindow(settings)
    w.options.save_to_combo.setCurrentIndex(w.options.save_to_combo.findData(""))
    assert w.options.save_to() is None and settings.value("out/folder") == ""
