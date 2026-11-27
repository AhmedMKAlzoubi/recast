"""Run jobs in per-engine lanes; one failure never stops the batch; never overwrite."""
from __future__ import annotations

import shutil
import threading
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal, Sequence
from uuid import uuid4

from .paths import Job, unique_path
from .registry import LANES, Options, finalizers, load_all


@dataclass(frozen=True)
class Event:
    job: Job
    status: Literal["started", "done", "failed", "cancelled"]
    detail: str = ""


@dataclass
class Report:
    done: list[Job] = field(default_factory=list)
    failed: list[tuple[Job, str]] = field(default_factory=list)
    warnings: list[tuple[Job, str]] = field(default_factory=list)
    cancelled: list[Job] = field(default_factory=list)


def _execute(job: Job, opts: Options) -> list[str]:
    """Convert into a private temp folder, then move results next to the real destination."""
    job.dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = job.dst.parent / f"~convertr-{uuid4().hex[:8]}"
    tmp_dir.mkdir()
    try:
        warnings = job.route.fn(job.sources, tmp_dir / job.dst.name, opts) or []
        if not (tmp_dir / job.dst.name).exists():
            raise RuntimeError("converter produced no output")
        # main file first so it claims its planned name; siblings (extra CSVs, _images folders) follow
        entries = sorted(tmp_dir.iterdir(), key=lambda p: p.name != job.dst.name)
        for entry in entries:
            # ponytail: a sibling that already exists gets " (n)"; links inside the main file still use the plain name
            target = unique_path(job.dst.parent / entry.name, set())
            entry.rename(target)
        return list(warnings)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def run(
    jobs: Sequence[Job],
    opts: Options,
    on_event: Callable[[Event], None] = lambda e: None,
    cancel: threading.Event | None = None,
) -> Report:
    report, lock = Report(), threading.Lock()
    cancel = cancel or threading.Event()
    by_lane: dict[str, list[Job]] = defaultdict(list)
    for j in jobs:
        by_lane[j.route.lane].append(j)

    def finish(job: Job, fut: Future) -> None:
        try:
            warnings = fut.result()
        except BaseException as e:  # noqa: BLE001 — any failure is that file's failure
            reason = f"{type(e).__name__}: {e}"
            with lock:
                report.failed.append((job, reason))
            on_event(Event(job, "failed", reason))
            return
        with lock:
            report.done.append(job)
            report.warnings.extend((job, w) for w in warnings)
        on_event(Event(job, "done", "; ".join(warnings)))

    def drive(lane: str, lane_jobs: list[Job]) -> None:
        n = max(1, min(LANES.get(lane, 1), len(lane_jobs)))
        ex = ProcessPoolExecutor(n, initializer=load_all) if lane == "cpu" else ThreadPoolExecutor(n)
        with ex:
            inflight: dict[Future, Job] = {}
            for job in lane_jobs:
                while len(inflight) >= n:
                    done, _ = wait(inflight, return_when=FIRST_COMPLETED)
                    for f in done:
                        finish(inflight.pop(f), f)
                if cancel.is_set():
                    with lock:
                        report.cancelled.append(job)
                    on_event(Event(job, "cancelled"))
                    continue
                on_event(Event(job, "started"))
                inflight[ex.submit(_execute, job, opts)] = job
            for f in wait(inflight).done:
                finish(inflight[f], f)
            for fin in finalizers(lane):
                try:
                    ex.submit(fin).result()
                except Exception:  # noqa: BLE001 — cleanup must not fail the batch
                    pass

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
        log = root / "convertr-log.txt"
        root.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(f"convertr — {datetime.now():%Y-%m-%d %H:%M}\n" + "\n".join(body) + "\n\n")
        written.append(log)
    return written
