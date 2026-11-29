"""recast-mcp: lets Claude (Desktop or Code) convert files with Recast and read the results.

A local MCP server over stdio: Claude starts this program and talks to it through a pipe. It opens no port.
It follows the window's rules: output next to the sources, never overwrite, originals untouched, no downloads."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from mcp.server.mcpserver import Context

from . import links, tools
from .links import LINK_TARGETS, default_folder, parse_clip, plan_links
from .paths import Job, plan_jobs, scan
from .registry import Options, ext_of, load_all, targets_for
from .runner import Event, Report, run
from .split import estimate_tokens, parse_pages

READ_LIMIT_TOKENS = 25_000  # one read_markdown call; a whole datasheet is several times this
_MARKER = re.compile(r"^<!-- page (\d+) -->$", re.M)
_NEEDS = {"pandoc": "needs Pandoc", "ffmpeg": "needs FFmpeg", "office": "needs Microsoft Office or LibreOffice",
          "yt-dlp": "needs yt-dlp"}
NEEDS_YTDLP = "needs yt-dlp: download one link in the Recast window first"


def list_targets(path: str) -> dict[str, list[str]]:
    """What the file, or each file type in the folder, can become. Types Recast can't convert are left out."""
    load_all()
    return {ext: targets_for(ext) for ext in scan([Path(path)]) if targets_for(ext)}


def convert(paths: list[str], target: str, pages: str | None = None, verify_tables: bool = False,
            save_images: bool = False, split_tokens: int = 0,
            on_progress: Callable[[int, int], None] | None = None) -> dict:
    """Convert files or folders to `target` (e.g. "md", "pdf", "docx", "docx-clean", "jpg").

    Outputs go next to each source (a folder is mirrored into "<folder>_converted"); nothing is overwritten.
    Files whose type can't become `target` are listed under "skipped"."""
    load_all()
    result: dict = {"converted": [], "failed": [], "skipped": []}
    try:
        page_range = parse_pages(pages or "")
    except ValueError as e:
        result["failed"] = [{"source": p, "reason": str(e)} for p in paths]
        return result
    existing = []
    for p in paths:
        (existing.append(Path(p)) if Path(p).exists() else result["failed"].append(
            {"source": p, "reason": f"not found: {p}"}))
    if not existing:
        return result
    want = ext_of(f"x.{target.strip().lstrip('.')}")
    found = scan(existing)
    opts = Options(save_images=save_images, verify_tables=verify_tables, pages=page_range, split_tokens=split_tokens)
    plan = plan_jobs(existing, {e: want for e in found if want in targets_for(e)}, opts)
    result["skipped"] = [str(p) for p in plan.skipped]
    jobs = _without_missing_tools(plan.jobs, result)
    _collect(run(jobs, opts, on_event=_counter(on_progress, len(jobs))), result)
    return result


def _without_missing_tools(jobs: list[Job], result: dict) -> list[Job]:
    """Jobs whose tools are installed; the rest go under "failed". No silent downloads from here: the window asks."""
    missing = set(tools.missing_tools(jobs))
    keep = []
    for j in jobs:
        need = next((n for n in j.route.needs if n in missing), None)
        if need:
            result["failed"].append({"source": str(j.sources[0]), "reason": f"{_NEEDS.get(need, need)}: convert one "
                                     "file in the Recast window once so it can offer the download"})
        else:
            keep.append(j)
    return keep


def _counter(on_progress: Callable[[int, int], None] | None, total: int) -> Callable[[Event], None]:
    done = [0]

    def on_event(ev: Event) -> None:
        if on_progress and ev.status in ("done", "failed", "cancelled"):
            done[0] += 1
            on_progress(done[0], total)

    return on_event


def _collect(report: Report, result: dict) -> None:
    warnings: dict[Path, list[str]] = {}
    for j, w in report.warnings:
        warnings.setdefault(j.dst, []).append(w)
    for j in report.done:
        outs = report.outputs.get(j.dst, [])
        mds = [o for o in outs if o.suffix == ".md" and o.is_file()]
        result["converted"].append({
            "source": str(j.sources[0]) if len(j.sources) == 1 else [str(s) for s in j.sources],
            "outputs": [str(o) for o in outs],
            "warnings": warnings.get(j.dst, []),
            "tokens": sum(estimate_tokens(o.read_text("utf-8", errors="replace")) for o in mds) if mds else None,
        })
    result["failed"] += [{"source": str(j.sources[0]), "reason": r} for j, r in report.failed]


def download(urls: list[str], format: str = "mp3", clip: str | None = None, folder: str | None = None,
             on_progress: Callable[[int, int], None] | None = None) -> dict:
    """Download posted videos (YouTube, Instagram, TikTok, ...) as "mp3", "m4a", "opus", "mp4", "original", or
    "transcript" (Markdown from the video's subtitles). A playlist link downloads every item.

    `clip` keeps only part, like "1:20-3:45". Files go to `folder`, else the folder chosen in the Recast window
    (Downloads\\Recast by default). Uses the sign-in chosen in the window, if any."""
    load_all()
    result: dict = {"converted": [], "failed": [], "skipped": []}

    def fail_all(reason: str) -> dict:
        result["failed"] = [{"source": u, "reason": reason} for u in urls]
        return result

    want = format.strip().lower().lstrip(".")
    target = {"transcript": "md", "markdown": "md"}.get(want, want)
    if target not in LINK_TARGETS:
        return fail_all(f"unknown format: {format}; use mp3, m4a, opus, mp4, original or transcript")
    try:
        clip_range = parse_clip(clip or "")
    except ValueError as e:
        return fail_all(str(e))
    if tools.find_tool("yt-dlp") is None:
        return fail_all(NEEDS_YTDLP)
    from PySide6.QtCore import QSettings

    saved = QSettings("recast", "recast")  # the window's choices
    cookies = saved.value("links/signin", "") or ""
    out = Path(folder or saved.value("links/folder", "") or default_folder())
    found = []
    for u in dict.fromkeys(urls):
        try:
            found += links.lookup(u, cookies)
        except Exception as e:  # noqa: BLE001 — one bad link never stops the others
            result["failed"].append({"source": u, "reason": str(e) if isinstance(e, LookupError)
                                     else f"{type(e).__name__}: {e}"})
    jobs = _without_missing_tools(plan_links(found, target, out, set()), result)
    _collect(run(jobs, Options(cookies=cookies, clip=clip_range), on_event=_counter(on_progress, len(jobs))), result)
    return result


def read_markdown(path: str, pages: str | None = None) -> str:
    """A Markdown file Recast wrote, or only the given pages ("40-60"), using its <!-- page N --> markers.

    A file too large to read at once returns a short note with its page range instead: ask again with pages."""
    p = Path(path)
    if p.suffix.lower() != ".md":
        raise ValueError(f"read_markdown reads .md files; got {p.name}")
    text = p.read_text("utf-8")
    nums = [int(n) for n in _MARKER.findall(text)]
    rng = parse_pages(pages or "")
    if rng is None:
        if estimate_tokens(text) <= READ_LIMIT_TOKENS or not nums:
            return text
        return (f"{p.name} is about {estimate_tokens(text) // 1000}k tokens, too much to read at once. "
                f"Ask for pages, e.g. pages=\"{nums[0]}-{min(nums[0] + 19, nums[-1])}\". "
                f"It has pages {nums[0]}-{nums[-1]}.")
    starts = [(int(m.group(1)), m.start()) for m in _MARKER.finditer(text)] + [(None, len(text))]
    return "".join(text[a:b] for (n, a), (_, b) in zip(starts, starts[1:]) if rng[0] <= n <= rng[1])


def _server():
    import anyio
    import anyio.lowlevel
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("Recast", instructions=(
        "Recast converts files on this computer: documents, PDFs (datasheets to Markdown), images, video, audio, "
        "archives. Call list_targets first if unsure what a file can become. Converted files are saved next to the "
        "originals. For long Markdown, read it a few pages at a time with read_markdown(path, pages). "
        "download saves posted videos from links (YouTube, Instagram, TikTok, ...) as audio, video or a transcript."))
    server.tool(name="list_targets")(list_targets)
    server.tool(name="read_markdown")(read_markdown)

    def bridge(ctx: Context | None) -> Callable[[int, int], None]:
        loop = anyio.lowlevel.current_token()  # progress comes from the runner's own threads, not anyio's

        def progress(done: int, total: int) -> None:
            if ctx is None:
                return
            try:
                anyio.from_thread.run(ctx.report_progress, done, total, token=loop)
            except Exception:  # noqa: BLE001 — a lost progress note must never fail a conversion
                pass

        return progress

    @server.tool(name="convert", description=convert.__doc__)
    async def convert_tool(paths: list[str], target: str, pages: str | None = None, verify_tables: bool = False,
                           save_images: bool = False, split_tokens: int = 0, ctx: Context | None = None) -> dict:
        progress = bridge(ctx)
        return await anyio.to_thread.run_sync(
            lambda: convert(paths, target, pages, verify_tables, save_images, split_tokens, progress))

    @server.tool(name="download", description=download.__doc__)
    async def download_tool(urls: list[str], format: str = "mp3", clip: str | None = None, folder: str | None = None,
                            ctx: Context | None = None) -> dict:
        progress = bridge(ctx)
        return await anyio.to_thread.run_sync(lambda: download(urls, format, clip, folder, progress))

    return server


def main() -> None:
    _server().run("stdio")


if __name__ == "__main__":
    main()
