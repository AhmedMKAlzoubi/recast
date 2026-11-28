from pathlib import Path

import pytest
from PIL import Image


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    from convertr.registry import load_all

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
    from convertr.ui.main_window import MainWindow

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
    from convertr.ui.main_window import MainWindow

    make_png(tmp_path / "a.png")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "a.png"])
    w.set_target("png", "webp")
    w2 = MainWindow(settings)
    w2.add_paths([tmp_path / "a.png"])
    assert w2.target_for("png") == "webp"


def test_default_targets(tmp_path, settings):
    from convertr.ui.main_window import MainWindow

    for name in ["d.pdf", "e.docx"]:
        (tmp_path / name).write_bytes(b"x")
    w = MainWindow(settings)
    w.add_paths([tmp_path])
    assert w.target_for("pdf") == "md" and w.target_for("docx") == "pdf"


def test_sensible_image_defaults(tmp_path, settings):
    from convertr.ui.main_window import MainWindow

    make_png(tmp_path / "a.png")
    Image.new("RGB", (8, 8)).save(tmp_path / "b.jpg")
    w = MainWindow(settings)
    w.add_paths([tmp_path])
    assert w.target_for("jpg") == "png" and w.target_for("png") == "jpg"


def test_combine_option_only_for_images_to_pdf(tmp_path, settings):
    from convertr.ui.main_window import MainWindow

    make_png(tmp_path / "a.png")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "a.png"])
    w.set_target("png", "jpg")
    assert not w.combine_visible()
    w.set_target("png", "pdf")
    assert w.combine_visible()


def test_theme_toggle_persists(settings):
    from convertr.ui.main_window import MainWindow

    w = MainWindow(settings)
    first = w.theme()
    w.toggle_theme()
    assert w.theme() != first and MainWindow(settings).theme() == w.theme()


def test_cancel_returns_to_done_page(tmp_path, settings):
    from convertr.ui.main_window import MainWindow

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

    from convertr.ui.main_window import MainWindow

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
    assert not any(p.name.startswith("~convertr-") for d in (tmp_path, out) for p in d.rglob("*"))


def test_page_progress_and_eta(tmp_path, settings, monkeypatch):
    from convertr.paths import Job
    from convertr.registry import Route
    from convertr.runner import Event
    from convertr.ui import main_window as mw

    clock = [100.0]
    monkeypatch.setattr(mw.time, "monotonic", lambda: clock[0])
    w = mw.MainWindow(settings)
    jobs = [Job((tmp_path / f"{n}.pdf",), tmp_path / f"{n}.md", Route("pdf", "md", print, "docling"), tmp_path)
            for n in ("big datasheet", "second")]
    w.prepare_progress(jobs)
    w._on_event(Event(jobs[0], "started"))
    clock[0] = 110.0
    w._on_event(Event(jobs[0], "progress", progress=(1, 100)))  # first page: includes model loading
    clock[0] = 130.0
    w._on_event(Event(jobs[0], "progress", progress=(21, 100)))  # 20 pages in 20 s -> 1 s/page
    assert "page 21 of 100" in w.now_label.text()
    assert 0.09 < w.bar.value() / w.bar.maximum() < 0.12  # 21% of 1 of 2 files
    assert "about 1 min" in w.eta_text()  # 79 pages at 1 s/page; second file unknown yet


def test_progress_moves_while_models_load(tmp_path, settings, monkeypatch):
    from convertr.paths import Job
    from convertr.registry import Route
    from convertr.runner import Event
    from convertr.ui import main_window as mw

    clock = [100.0]
    monkeypatch.setattr(mw.time, "monotonic", lambda: clock[0])
    pdf = Path(__file__).parent / "fixtures" / "synthetic_datasheet.pdf"  # 4 pages
    w = mw.MainWindow(settings)
    job = Job((pdf,), tmp_path / "ds.md", Route("pdf", "md", print, "docling"), tmp_path)
    w.prepare_progress([job])
    w._on_event(Event(job, "started"))
    clock[0] = 110.0
    w._refresh_progress()
    assert w.bar.value() > 0 and "estimating" not in w.eta_text()  # moving before any page is reported
    assert not w.load_box.isHidden() and "Loading" in w.load_label.text() and w.load_bar.value() > 0
    before = w.bar.value()
    clock[0] = 140.0
    w._on_event(Event(job, "progress", progress=(1, 4)))
    assert w.load_box.isHidden() and w.bar.value() >= before  # never moves backwards
    clock[0] = 150.0
    w._on_event(Event(job, "progress", progress=(3, 4)))
    w._on_event(Event(job, "done"))
    w2 = mw.MainWindow(settings)  # the measured pace is remembered for the next estimate
    assert abs(w2._pace() - 5.0) < 0.01


def test_pdf_offers_both_word_modes(tmp_path, settings):
    from convertr.ui.main_window import MainWindow

    (tmp_path / "ds.pdf").write_bytes(b"x")
    w = MainWindow(settings)
    w.add_paths([tmp_path / "ds.pdf"])
    combo = w.combos["pdf"]
    labels = {combo.itemData(i): combo.itemText(i) for i in range(combo.count())}
    assert labels["docx"] == "Word, keep layout" and labels["docx-clean"] == "Word, clean structure"
