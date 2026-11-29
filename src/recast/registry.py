"""Conversion table: (source ext, target ext) -> converter, plus the lanes they run in."""
from __future__ import annotations

import importlib
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable


@dataclass(frozen=True)
class Options:
    save_images: bool = False
    verify_tables: bool = False
    combine_images: bool = False
    pages: tuple[int, int] | None = None  # PDFs: first and last page, 1-based; None = all
    split_tokens: int = 0  # Markdown: split into parts under this many (estimated) tokens; 0 = never
    cookies: str = ""  # links: "" = no sign-in, a browser name, or a cookies.txt path (see links.cookie_args)
    clip: tuple[float, float] | None = None  # links: only this part, in seconds


Converter = Callable[[tuple[Path, ...], Path, Options], list[str]]


@dataclass(frozen=True)
class Route:
    src: str
    dst: str
    fn: Converter
    lane: str
    needs: tuple[str, ...] = ()
    out: str = ""  # file extension written, when the target is a variant like "docx-clean"


LANES: dict[str, int] = {
    "cpu": os.cpu_count() or 4,
    "pandoc": os.cpu_count() or 4,
    "ffmpeg": 2,
    "office": 1,
    "docling": 1,
    "net": 3,  # links: downloads at once
}

IMAGE_EXTS = ("jpg", "png", "webp", "bmp", "tiff", "gif", "ico", "avif", "heic")

CONVERTER_MODULES: tuple[str, ...] = ("images", "archives", "sheets", "media", "office", "pandoc", "pdf_md", "web")

_ALIASES = {"jpeg": "jpg", "tif": "tiff", "htm": "html", "tgz": "tar.gz", "markdown": "md"}
_COMPOUND = ("tar.gz", "tar.xz")
_ROUTES: dict[tuple[str, str], Route] = {}
_FINALIZERS: dict[str, list[Callable[[], None]]] = {}


def ext_of(path: Path | str) -> str:
    name = Path(path).name.lower()
    for c in _COMPOUND:
        if name.endswith("." + c):
            return c
    ext = name.rpartition(".")[2] if "." in name else ""
    return _ALIASES.get(ext, ext)


def converter(srcs: Iterable[str], dsts: Iterable[str], lane: str, needs: tuple[str, ...] = (), out: str = ""):
    srcs, dsts = list(srcs), list(dsts)

    def register(fn: Converter) -> Converter:
        for s in srcs:
            for d in dsts:
                if s == d:
                    continue
                if (s, d) in _ROUTES:
                    raise ValueError(f"duplicate route {s} -> {d}")
                _ROUTES[(s, d)] = Route(s, d, fn, lane, needs, out)
        return fn

    return register


def route(src: str, dst: str) -> Route | None:
    return _ROUTES.get((src, dst))


def targets_for(src: str) -> list[str]:
    return sorted(d for s, d in _ROUTES if s == src)


def register_finalizer(lane: str, fn: Callable[[], None]) -> None:
    _FINALIZERS.setdefault(lane, []).append(fn)


def finalizers(lane: str) -> list[Callable[[], None]]:
    return list(_FINALIZERS.get(lane, []))


def load_all() -> None:
    for name in CONVERTER_MODULES:
        importlib.import_module(f"recast.converters.{name}")


_progress = threading.local()


def set_progress_hook(hook: Callable[[int, int], None] | None) -> None:
    """The runner sets this around each job on thread lanes; converters call report_progress."""
    _progress.hook = hook


def set_cancel_event(event: threading.Event | None) -> None:
    """The runner sets this around each job on thread lanes, so long converters (downloads) can stop early."""
    _progress.cancel = event


def cancel_event() -> threading.Event | None:
    """This job's Cancel, or None. Read it on the job's own thread (it is thread-local) and pass it on."""
    return getattr(_progress, "cancel", None)


def report_progress(done: int, total: int) -> None:
    hook = getattr(_progress, "hook", None)
    if hook is not None:
        hook(done, total)
