"""Batch progress and time left, without Qt: the window only draws what this reports.

The bar moves from the first second: until Docling reports a page, a file's share is estimated from its page count
and the pace measured on earlier runs. Real page progress then takes over, and the total never moves backwards."""
from __future__ import annotations

import time
from typing import Callable

PACE_S, LOAD_S = 2.0, 30.0  # first-run guesses (s per PDF page, Docling model load); measured values replace them
UNKNOWN_S = 20.0  # a non-paged file with nothing to compare against
MIN_S = 0.1  # Windows' clock ticks every ~16 ms, so tiny files can measure 0 s
RECENT = 8


def page_count(job) -> int | None:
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


def job_name(job) -> str:
    return job.sources[0].name if len(job.sources) == 1 else f"{len(job.sources)} images"


class Progress:
    def __init__(self, settings, clock: Callable[[], float] = time.monotonic):
        self.settings, self.clock = settings, clock
        self.models_loaded = False  # Docling keeps its models in memory once loaded, across batches
        self.prepare([])

    def prepare(self, jobs) -> None:
        self.total, self.finished, self.t0 = len(jobs), 0, self.clock()
        self.running: dict[int, dict] = {}
        self.durations: list[float] = []
        self.recent: list[tuple[str, str]] = []
        self._shown = 0.0
        self._now = "Starting…"

    @property
    def counts(self) -> tuple[int, int]:
        return self.finished, self.total

    def elapsed(self) -> float:
        return self.clock() - self.t0

    def _pace(self) -> float:
        return float(self.settings.value("pace/page", PACE_S))

    def _load_s(self) -> float:
        return float(self.settings.value("pace/load", LOAD_S))

    def _expected(self, r: dict) -> float:
        """Seconds a paged file should take, model loading included while the models are not in memory."""
        return r["n"] * self._pace() + (0 if self.models_loaded else self._load_s())

    def _file_fraction(self, r: dict, now: float) -> float:
        if r["pages"]:
            f = r["pages"][0] / r["pages"][1]
        else:
            avg = self._expected(r) if r["n"] else (
                sum(self.durations) / len(self.durations) if self.durations else UNKNOWN_S)
            f = min((now - r["start"]) / max(avg, MIN_S), 0.95)
        r["shown"] = max(r["shown"], f)
        return r["shown"]

    def fraction(self) -> float:
        now = self.clock()
        within = sum(self._file_fraction(r, now) for r in self.running.values())
        self._shown = max(self._shown, (self.finished + within) / max(self.total, 1))
        return self._shown

    def loading_models(self) -> float | None:
        """Share of the expected model-loading time that has passed, while Docling is loading; else None."""
        loading = [r for r in self.running.values() if r["docling"]] if not self.models_loaded else []
        if not loading:
            return None
        return min((self.clock() - min(r["start"] for r in loading)) / self._load_s(), 0.95)

    def now_text(self) -> str:
        return "Loading Docling's reading models…" if self.loading_models() is not None else self._now

    def eta_text(self) -> str:
        """Time left, from the real pace: seconds per page for paged files, files per second for the rest."""
        now = self.clock()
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
        waiting = self.total - self.finished - len(self.running)
        if waiting:
            if self.finished:
                left += waiting * (now - self.t0) / self.finished
            else:
                partial = True
        if left < 45:
            text = "less than a minute left"
        elif left < 90:
            text = "about 1 min left"
        else:
            text = f"about {round(left / 60)} min left"
        return text + (" on this file" if partial else "")

    def on_event(self, ev) -> None:
        now, name = self.clock(), job_name(ev.job)
        if ev.status == "started":
            self.running[id(ev.job)] = {"start": now, "pages": None, "first": None, "last": now, "shown": 0.0,
                                        "n": page_count(ev.job), "docling": ev.job.route.lane == "docling"}
            self._now = name
        elif ev.status == "progress" and id(ev.job) in self.running:
            r = self.running[id(ev.job)]
            if not self.models_loaded:  # remember how long loading took, for the next first run
                self.models_loaded = True
                self.settings.setValue("pace/load", max(now - r["start"] - ev.progress[0] * self._pace(), 5.0))
            r["pages"], r["last"] = ev.progress, now
            r["first"] = r["first"] or (now, ev.progress[0])  # pace is measured from the first page on
            if ev.progress[0] > r["first"][1]:
                self.settings.setValue("pace/page", (now - r["first"][0]) / (ev.progress[0] - r["first"][1]))
            self._now = f"{name} · page {ev.progress[0]} of {ev.progress[1]}"
        elif ev.status in ("done", "failed"):
            r = self.running.pop(id(ev.job), None)
            if r:
                self.durations.append(now - r["start"])
                self.models_loaded |= r["docling"] and ev.status == "done"
            self.finished += 1
            arrow = f"{name} → .{ev.job.route.out or ev.job.route.dst}"
            if ev.status == "done":
                self.recent.insert(0, ("warn" if ev.detail else "ok", arrow + (f" · {ev.detail}" if ev.detail else "")))
            else:
                self.recent.insert(0, ("bad", f"{arrow} · {ev.detail}"))
            del self.recent[RECENT:]
