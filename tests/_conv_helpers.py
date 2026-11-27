"""Top-level converters for runner tests (must be importable by worker processes)."""
import threading
from pathlib import Path

SEEN: dict = {}


def copy_upper(srcs, dst: Path, opts):
    data = srcs[0].read_bytes()
    if not data:
        raise ValueError("empty file")
    if data == b"bad":
        dst.write_bytes(b"partial")
        raise ValueError("bad file")
    dst.write_bytes(data.upper())
    return ["looked odd"] if data == b"warn" else []


def thread_job(srcs, dst: Path, opts):
    SEEN.setdefault("job", threading.get_ident())
    cancel = SEEN.get("cancel")
    if cancel is not None:
        cancel.set()
    dst.write_bytes(b"ok")
    return []


def thread_final():
    SEEN["final"] = threading.get_ident()


def crash_or_copy(srcs, dst: Path, opts):
    import os

    if srcs[0].read_bytes() == b"crash":
        os._exit(1)  # simulate a converter library crashing its worker process
    dst.write_bytes(b"ok")
    return []


def paged_job(srcs, dst: Path, opts):
    from convertr.registry import report_progress

    for page in (1, 2, 3):
        report_progress(page, 3)
    dst.write_bytes(b"ok")
    return []
