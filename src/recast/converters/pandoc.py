"""Pandoc: Markdown <-> DOCX/HTML/EPUB/ODT/RTF, and Markdown -> PDF via DOCX + Office."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from ..registry import Options, converter, ext_of
from ..tools import find_tool
from . import office

DOC_EXTS = ("docx", "html", "epub", "odt", "rtf")
_LUA = Path(__file__).with_name("figures.lua")
_FORMAT = {"md": "gfm"}


def _pandoc(args: list[str], cwd: Path) -> None:
    exe = find_tool("pandoc")
    if exe is None:
        raise RuntimeError("Pandoc is not installed")
    r = subprocess.run([str(exe), *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError("pandoc: " + " | ".join(r.stderr.strip().splitlines()[-5:]))


@converter(["md"], DOC_EXTS, lane="pandoc", needs=("pandoc",))
@converter(DOC_EXTS, ["md"], lane="pandoc", needs=("pandoc",))
def pandoc_convert(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    src = srcs[0].resolve()
    i, o = ext_of(src), ext_of(dst)
    out_dir = dst.parent
    if o == "md" and opts.save_images:  # one folder, <name>/<name>.md + images/, so the links survive moves
        out_dir = dst.parent / dst.stem
        out_dir.mkdir()
    args = [str(src), "-f", _FORMAT.get(i, i), "-t", _FORMAT.get(o, o), "-o", dst.name,
            f"--resource-path={src.parent}"]
    if o == "md":
        args.append("--wrap=none")
        args.append("--extract-media=images" if opts.save_images else f"--lua-filter={_LUA}")
    else:
        args.append("--standalone")  # RTF and HTML are fragments without it
        if o == "html":
            args.append(f"--metadata=pagetitle:{src.stem}")
    _pandoc(args, cwd=out_dir)
    return []


@converter(["md"], ["pdf"], lane="office", needs=("pandoc", "office"))
def md_to_pdf(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    src = srcs[0].resolve()
    with tempfile.TemporaryDirectory() as tmp:
        docx = Path(tmp) / f"{src.stem}.docx"
        _pandoc([str(src), "-f", "gfm", "-t", "docx", "-o", str(docx), f"--resource-path={src.parent}"], cwd=Path(tmp))
        office.to_pdf(docx, dst)
    return []
