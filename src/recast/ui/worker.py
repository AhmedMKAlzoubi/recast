"""Runs a batch off the UI thread; events and the final report come back as Qt signals."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal, Slot

from ..registry import Options
from ..runner import run


class RunWorker(QObject):
    event = Signal(object)  # runner.Event
    done = Signal(object)  # runner.Report

    def __init__(self, jobs, opts: Options, skipped):
        super().__init__()
        self.jobs, self.opts, self.skipped = jobs, opts, skipped
        self.cancel = threading.Event()

    @Slot()
    def run(self) -> None:
        report = run(self.jobs, self.opts, on_event=self.event.emit, cancel=self.cancel)
        self.done.emit(report)
