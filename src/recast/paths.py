"""Turn dropped files/folders into jobs with safe, never-overwriting output paths."""
from __future__ import annotations

import os
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Mapping, Sequence

from .registry import IMAGE_EXTS, Options, Route, ext_of, route

_SKIP_PREFIXES = ("~$", "~recast-", ".")


@dataclass(frozen=True)
class Job:
    sources: tuple[Path, ...]
    dst: Path
    route: Route
    out_root: Path


@dataclass
class Plan:
    jobs: list[Job] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)


def natural_key(p: Path) -> list:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def _skip(name: str) -> bool:
    return name.startswith(_SKIP_PREFIXES)


def _walk(inputs: Sequence[Path], dest: Path | None = None) -> Iterator[tuple[Path, Path, Path]]:
    """Yield (file, output dir, output root) for every convertible-looking file.

    Output goes next to each input, or into `dest` when the user chose a folder."""
    for inp in inputs:
        inp = Path(inp)
        if inp.is_dir():
            out_root = (dest or inp.parent) / f"{inp.name}_converted"
            for dirpath, dirnames, filenames in os.walk(inp):
                dirnames[:] = sorted(d for d in dirnames if not _skip(d) and not d.endswith("_converted"))
                here = Path(dirpath)
                for name in sorted(filenames, key=lambda n: natural_key(Path(n))):
                    if not _skip(name):
                        yield here / name, out_root / here.relative_to(inp), out_root
        elif inp.is_file() and not _skip(inp.name):
            yield inp, dest or inp.parent, dest or inp.parent


def scan(inputs: Sequence[Path]) -> dict[str, list[Path]]:
    found: dict[str, list[Path]] = defaultdict(list)
    for f, _, _ in _walk(inputs):
        found[ext_of(f)].append(f)
    return dict(found)


def unique_path(p: Path, taken: set[Path]) -> Path:
    candidate, n = p, 0
    while candidate in taken or candidate.exists():
        n += 1
        suffix = "".join(p.suffixes[-2:]) if p.name.lower().endswith((".tar.gz", ".tar.xz")) else p.suffix
        candidate = p.with_name(f"{p.name[: len(p.name) - len(suffix)]} ({n}){suffix}")
    taken.add(candidate)
    return candidate


def plan_jobs(inputs: Sequence[Path], targets: Mapping[str, str], opts: Options, dest: Path | None = None) -> Plan:
    plan, taken = Plan(), set()
    combined: dict[tuple[Path, Path], list[Path]] = defaultdict(list)
    for f, out_dir, out_root in _walk(inputs, dest):
        src = ext_of(f)
        dst_ext = targets.get(src)
        r = route(src, dst_ext) if dst_ext else None
        if r is None:
            plan.skipped.append(f)
        elif opts.combine_images and dst_ext == "pdf" and src in IMAGE_EXTS:
            combined[(out_dir, out_root)].append(f)
        else:
            stem = f.name[: -len(src) - 1] if f.name.lower().endswith("." + src) else f.stem
            plan.jobs.append(Job((f,), unique_path(out_dir / f"{stem}.{r.out or dst_ext}", taken), r, out_root))
    for (out_dir, out_root), files in combined.items():
        files.sort(key=natural_key)
        name = files[0].parent.name
        r = route(ext_of(files[0]), "pdf")
        plan.jobs.append(Job(tuple(files), unique_path(out_dir / f"{name}.pdf", taken), r, out_root))
    return plan
