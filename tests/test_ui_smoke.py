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
    combo = w.combos["pdf"]
    labels = {combo.itemData(i): combo.itemText(i) for i in range(combo.count())}
    assert labels["docx"] == "Word, keep layout" and labels["docx-clean"] == "Word, clean structure"
