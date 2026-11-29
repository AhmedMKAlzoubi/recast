"""Run jobs in per-engine lanes; one failure never stops the batch; never overwrite."""
from __future__ import annotations

import shutil
import threading
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, ThreadPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal, Sequence
from uuid import uuid4

from .paths import Job, unique_path
from .registry import LANES, Options, finalizers, load_all, set_cancel_event, set_progress_hook


@dataclass(frozen=True)
class Event:
    job: Job
    status: Literal["started", "progress", "done", "failed", "cancelled"]
    detail: str = ""
    progress: tuple[int, int] | None = None  # (done, total) units within this job, e.g. pages


@dataclass
class Report:
    done: list[Job] = field(default_factory=list)
    failed: list[tuple[Job, str]] = field(default_factory=list)
    warnings: list[tuple[Job, str]] = field(default_factory=list)
    cancelled: list[Job] = field(default_factory=list)
    outputs: dict[Path, list[Path]] = field(default_factory=dict)  # job.dst -> every file or folder it produced


def _temp_dir(job: Job, token: str) -> Path:
    return job.dst.parent / f"~recast-{token}"


def _execute(job: Job, opts: Options, hook=None, token: str | None = None,
             cancel: threading.Event | None = None) -> tuple[list[str], list[Path]]:
    """Convert into a private temp folder, then move results next to the real destination."""
    set_progress_hook(hook)
    set_cancel_event(cancel)
    empty = [s.name for s in job.sources if isinstance(s, Path) and s.stat().st_size == 0]  # a Link isn't a file
    if empty:
        raise ValueError(f"empty file (0 bytes): {', '.join(empty)}")
    job.dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = _temp_dir(job, token or uuid4().hex[:8])  # the runner picks the name so it can clean up after a crash
    tmp_dir.mkdir()
    try:
        warnings = job.route.fn(job.sources, tmp_dir / job.dst.name, opts) or []
        if not any(tmp_dir.iterdir()):
            raise RuntimeError("converter produced no output")
        # main file first so it claims its planned name; siblings (split parts, extra CSVs, _images folders) follow
        entries = sorted(tmp_dir.iterdir(), key=lambda p: (p.name != job.dst.name, p.name))
        outputs = []
        for entry in entries:
            # ponytail: a sibling that already exists gets " (n)"; links inside the main file still use the plain name
            target = unique_path(job.dst.parent / entry.name, set())
            entry.rename(target)
            outputs.append(target)
        return list(warnings), outputs
    finally:
        set_progress_hook(None)
        set_cancel_event(None)
        shutil.rmtree(tmp_dir, ignore_errors=True)


def run(
    jobs: Sequence[Job],
    opts: Options,
    on_event: Callable[[Event], None] = lambda e: None,
    cancel: threading.Event | None = None,
) -> Report:
    report, lock = Report(), threading.Lock()
    cancel = cancel or threading.Event()
    listener = on_event

    def on_event(ev: Event) -> None:  # noqa: F811 — a broken listener must never fail the batch
        try:
            listener(ev)
        except Exception:  # noqa: BLE001
            pass
    by_lane: dict[str, list[Job]] = defaultdict(list)
    for j in jobs:
        by_lane[j.route.lane].append(j)

    tokens: dict[int, str] = {}

    def fail(job: Job, reason: str) -> None:
        with lock:
            report.failed.append((job, reason))
        on_event(Event(job, "failed", reason))

    def finish(job: Job, fut: Future) -> bool:
        """Record a finished job; returns True if its worker process pool broke."""
        try:
            warnings, outputs = fut.result()
        except BrokenProcessPool:
            fail(job, "worker process crashed (this file or one converted alongside it)")
            shutil.rmtree(_temp_dir(job, tokens.pop(id(job), "")), ignore_errors=True)
            return True
        except BaseException as e:  # noqa: BLE001 — any failure is that file's failure
            if cancel.is_set():  # stopped by Cancel (a download that was killed), not broken
                with lock:
                    report.cancelled.append(job)
                on_event(Event(job, "cancelled"))
            else:
                fail(job, f"{type(e).__name__}: {e}")
            return False
        with lock:
            report.done.append(job)
            report.outputs[job.dst] = outputs
            report.warnings.extend((job, w) for w in warnings)
        on_event(Event(job, "done", "; ".join(warnings)))
        return False

    def drive(lane: str, lane_jobs: list[Job]) -> None:
        n = max(1, min(LANES.get(lane, 1), len(lane_jobs)))

        def new_pool():
            return ProcessPoolExecutor(n, initializer=load_all) if lane == "cpu" else ThreadPoolExecutor(n)

        ex, inflight, pending = new_pool(), {}, list(lane_jobs)

        def settle(futures) -> None:
            nonlocal ex
            if any([finish(inflight.pop(f), f) for f in futures]):
                # a crashed worker poisons the whole pool: settle the rest, then carry on with a fresh one
                for f in wait(inflight).done:
                    finish(inflight.pop(f), f)
                ex.shutdown(wait=False, cancel_futures=True)
                ex = new_pool()

        try:
            while pending:
                while len(inflight) >= n:
                    settle(wait(inflight, return_when=FIRST_COMPLETED).done)
                job = pending.pop(0)
                if cancel.is_set():
                    with lock:
                        report.cancelled.append(job)
                    on_event(Event(job, "cancelled"))
                    continue
                on_event(Event(job, "started"))
                # page-level progress only from thread lanes (a callback can't cross into a worker process)
                hook = None if lane == "cpu" else (lambda d, t, j=job: on_event(Event(j, "progress", progress=(d, t))))
                token = tokens[id(job)] = uuid4().hex[:8]
                stop = None if lane == "cpu" else cancel  # an Event can't cross into a worker process either
                try:
                    inflight[ex.submit(_execute, job, opts, hook, token, stop)] = job
                except BrokenProcessPool:
                    ex = new_pool()
                    inflight[ex.submit(_execute, job, opts, hook, token, stop)] = job
            while inflight:
                settle(wait(inflight, return_when=FIRST_COMPLETED).done)
            for fin in finalizers(lane):
                try:
                    ex.submit(fin).result()
                except Exception:  # noqa: BLE001 — cleanup must not fail the batch
                    pass
        except Exception as e:  # noqa: BLE001 — never lose jobs from the report
            for job in [*inflight.values(), *pending]:
                fail(job, f"internal error: {type(e).__name__}: {e}")
        finally:
            ex.shutdown(wait=True)

    threads = [threading.Thread(target=drive, args=item, daemon=True) for item in by_lane.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return report


def write_logs(report: Report, skipped: Sequence[Path]) -> list[Path]:
    lines: dict[Path, list[str]] = defaultdict(list)
    for job, reason in report.failed:
        lines[job.out_root].append(f"FAILED   {job.sources[0]} — {reason}")
    for job, msg in report.warnings:
        lines[job.out_root].append(f"WARNING  {job.sources[0]} — {msg}")
    for root in lines:
        source_dir = root.parent / root.name.removesuffix("_converted") if root.name.endswith("_converted") else root
        lines[root] += [f"SKIPPED  {p}" for p in skipped if p.is_relative_to(source_dir)]
    written = []
    for root, body in lines.items():
        log = root / "recast-log.txt"
        root.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(f"Recast — {datetime.now():%Y-%m-%d %H:%M}\n" + "\n".join(body) + "\n\n")
        written.append(log)
    return written
