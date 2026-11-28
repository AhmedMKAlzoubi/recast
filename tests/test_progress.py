from pathlib import Path

import pytest

from recast.paths import Job
from recast.registry import Route
from recast.runner import Event

PDF4 = Path(__file__).parent / "fixtures" / "synthetic_datasheet.pdf"  # 4 pages


@pytest.fixture
def settings(tmp_path):
    from PySide6.QtCore import QSettings

    return QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)


def pdf_job(src: Path, tmp_path: Path) -> Job:
    return Job((src,), tmp_path / f"{src.stem}.md", Route("pdf", "md", print, "docling"), tmp_path)


def test_page_progress_and_eta(tmp_path, settings):
    from recast.ui.progress import Progress

    clock = [100.0]
    p = Progress(settings, clock=lambda: clock[0])
    jobs = [pdf_job(tmp_path / f"{n}.pdf", tmp_path) for n in ("big datasheet", "second")]
    p.prepare(jobs)
    p.on_event(Event(jobs[0], "started"))
    clock[0] = 110.0
    p.on_event(Event(jobs[0], "progress", progress=(1, 100)))  # first page: includes model loading
    clock[0] = 130.0
    p.on_event(Event(jobs[0], "progress", progress=(21, 100)))  # 20 pages in 20 s -> 1 s/page
    assert p.now_text() == "big datasheet.pdf · page 21 of 100"
    assert 0.09 < p.fraction() < 0.12  # 21% of 1 of 2 files
    assert "about 1 min" in p.eta_text()  # 79 pages at 1 s/page; second file unknown yet
    assert p.counts == (0, 2)


def test_progress_moves_while_models_load(tmp_path, settings):
    from recast.ui.progress import Progress

    clock = [100.0]
    p = Progress(settings, clock=lambda: clock[0])
    job = pdf_job(PDF4, tmp_path)
    p.prepare([job])
    p.on_event(Event(job, "started"))
    clock[0] = 110.0
    assert p.fraction() > 0 and "estimating" not in p.eta_text()  # moving before any page is reported
    assert p.loading_models() > 0 and p.now_text() == "Loading Docling's reading models…"
    before = p.fraction()
    clock[0] = 140.0
    p.on_event(Event(job, "progress", progress=(1, 4)))
    assert p.loading_models() is None and p.fraction() >= before  # never moves backwards
    clock[0] = 150.0
    p.on_event(Event(job, "progress", progress=(3, 4)))
    p.on_event(Event(job, "done"))
    assert p.counts == (1, 1) and p.recent[0] == ("ok", "synthetic_datasheet.pdf → .md")
    assert abs(Progress(settings)._pace() - 5.0) < 0.01  # the measured pace is remembered


def test_files_that_finish_within_one_clock_tick(tmp_path, settings):
    from recast.ui.progress import Progress

    p = Progress(settings, clock=lambda: 100.0)  # Windows' clock ticks every ~16 ms: tiny files take "0 s"
    jobs = [Job((tmp_path / f"{i}.png",), tmp_path / f"{i}.jpg", Route("png", "jpg", print, "cpu"), tmp_path)
            for i in range(3)]
    p.prepare(jobs)
    p.on_event(Event(jobs[0], "started"))
    p.on_event(Event(jobs[0], "done"))
    p.on_event(Event(jobs[1], "started"))
    assert 0 < p.fraction() < 1 and p.eta_text()
