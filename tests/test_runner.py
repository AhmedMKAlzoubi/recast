import threading

import pytest

from recast.paths import Job
from recast.registry import Options, Route, register_finalizer
from recast.runner import run

from . import _conv_helpers as h


def job(tmp_path, name, data, fn=h.copy_upper, lane="cpu"):
    src = tmp_path / f"{name}.in"
    src.write_bytes(data)
    return Job((src,), tmp_path / "out" / f"{name}.out", Route("in", "out", fn, lane), tmp_path / "out")


def no_temp_left(tmp_path):
    return not any("~recast-" in p.name for p in tmp_path.rglob("*"))


def test_success_writes_dst_and_no_temp_left(tmp_path):
    r = run([job(tmp_path, "a", b"hello")], Options())
    assert (tmp_path / "out" / "a.out").read_bytes() == b"HELLO"
    assert len(r.done) == 1 and no_temp_left(tmp_path)


def test_failure_isolated_and_cleaned(tmp_path):
    jobs = [job(tmp_path, "a", b"one"), job(tmp_path, "b", b"bad"), job(tmp_path, "c", b"three")]
    r = run(jobs, Options())
    assert len(r.done) == 2 and r.failed[0][1] == "ValueError: bad file"
    assert not (tmp_path / "out" / "b.out").exists() and no_temp_left(tmp_path)


def test_zero_byte_input_fails_cleanly(tmp_path):
    r = run([job(tmp_path, "z", b"")], Options())
    assert r.failed[0][1] == "ValueError: empty file (0 bytes): z.in" and not (tmp_path / "out" / "z.out").exists()


def test_existing_dst_appearing_mid_run_is_not_overwritten(tmp_path):
    j = job(tmp_path, "a", b"new")
    j.dst.parent.mkdir(parents=True)
    j.dst.write_bytes(b"theirs")
    run([j], Options())
    assert j.dst.read_bytes() == b"theirs" and (tmp_path / "out" / "a (1).out").read_bytes() == b"NEW"


def test_cancel_marks_pending_cancelled(tmp_path):
    cancel = threading.Event()
    h.SEEN.clear()
    h.SEEN["cancel"] = cancel
    jobs = [job(tmp_path, n, b"x", fn=h.thread_job, lane="office") for n in "abc"]
    r = run(jobs, Options(), cancel=cancel)
    assert len(r.done) == 1 and len(r.cancelled) == 2


def test_events_reported(tmp_path):
    events = []
    run([job(tmp_path, "a", b"x")], Options(), on_event=events.append)
    assert [e.status for e in events] == ["started", "done"]


def test_finalizer_runs_on_lane_thread(tmp_path, clean_registry):
    h.SEEN.clear()
    register_finalizer("office", h.thread_final)
    run([job(tmp_path, "a", b"x", fn=h.thread_job, lane="office")], Options())
    assert h.SEEN["final"] == h.SEEN["job"]


def test_worker_crash_does_not_lose_jobs(tmp_path):
    import os

    total = 2 * (os.cpu_count() or 4) + 1
    jobs = [job(tmp_path, "crash", b"crash", fn=h.crash_or_copy)]
    jobs += [job(tmp_path, f"f{i}", b"x", fn=h.crash_or_copy) for i in range(total - 1)]
    r = run(jobs, Options())
    assert len(r.done) + len(r.failed) == total
    assert any("crashed" in reason for _, reason in r.failed) and len(r.done) >= 1
    assert no_temp_left(tmp_path)  # the crashed worker's temp folder is cleaned up too


def test_zero_byte_source_fails_without_converting(tmp_path):
    r = run([job(tmp_path, "e", b"", fn=h.thread_job, lane="office")], Options())
    assert r.failed and "empty" in r.failed[0][1] and not (tmp_path / "out" / "e.out").exists()


def test_page_progress_reaches_on_event(tmp_path):
    events = []
    run([job(tmp_path, "p", b"x", fn=h.paged_job, lane="docling")], Options(), on_event=events.append)
    assert [e.progress for e in events if e.status == "progress"] == [(1, 3), (2, 3), (3, 3)]


def test_report_progress_outside_a_run_is_harmless():
    from recast.registry import report_progress

    report_progress(1, 2)  # no hook set: nothing happens


def test_outputs_recorded_when_a_converter_writes_several_files(tmp_path):
    from recast.paths import Job
    from recast.registry import Options, Route
    from recast.runner import run

    def two_parts(srcs, dst, opts):
        for i in (1, 2):
            (dst.parent / f"{dst.stem} (part {i} of 2).md").write_text(str(i))
        return []

    src = tmp_path / "a.pdf"
    src.write_bytes(b"x")
    job = Job((src,), tmp_path / "a.md", Route("pdf", "md", two_parts, "docling"), tmp_path)
    report = run([job], Options())
    assert report.done == [job] and sorted(p.name for p in report.outputs[job.dst]) == [
        "a (part 1 of 2).md", "a (part 2 of 2).md"]


def test_a_failing_event_callback_never_fails_jobs(tmp_path):
    def boom(ev):
        raise RuntimeError("listener broke")

    jobs = [job(tmp_path, f"f{i}", b"x", fn=h.thread_job, lane="office") for i in range(3)]
    r = run(jobs, Options(), on_event=boom)
    assert len(r.done) == 3 and r.failed == []


def _write_dst(sources, dst, opts):
    dst.write_text("ok", "utf-8")
    return []


def test_link_sources_skip_the_empty_file_check(tmp_path):
    from recast.links import Link

    j = Job((Link("https://y/1"),), tmp_path / "out" / "x.out", Route("link", "out", _write_dst, "net"), tmp_path / "out")
    r = run([j], Options())
    assert len(r.done) == 1 and (tmp_path / "out" / "x.out").read_text("utf-8") == "ok"


def test_warnings_collected(tmp_path):
    r = run([job(tmp_path, "w", b"warn")], Options())
    assert r.warnings[0][1] == "looked odd" and not list(tmp_path.rglob("recast-log.txt"))


def _md_in_folder(sources, dst, opts):
    folder = dst.parent / dst.stem
    (folder / "images").mkdir(parents=True)
    (folder / dst.name).write_text("![x](<images/fig-1.png>)", "utf-8")
    (folder / "images" / "fig-1.png").write_bytes(b"png")
    return []


def test_output_folder_lands_whole_and_never_overwrites(tmp_path):
    (tmp_path / "out" / "a").mkdir(parents=True)  # a folder from an earlier run
    r = run([job(tmp_path, "a", b"x", fn=_md_in_folder, lane="io")], Options())
    [folder] = r.outputs[tmp_path / "out" / "a.out"]
    assert folder == tmp_path / "out" / "a (1)" and (folder / "images" / "fig-1.png").exists()
    assert (folder / "a.out").read_text("utf-8") == "![x](<images/fig-1.png>)"
