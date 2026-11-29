"""Links to posted videos, downloaded with yt-dlp: audio, video, or the transcript as Markdown."""
from __future__ import annotations

import glob
import json
import subprocess
import threading
import time
from pathlib import Path

from .. import links, tools
from ..links import LINK_TARGETS, NO_WINDOW, cookie_args, pick_track, vtt_to_markdown
from ..registry import Options, cancel_event, converter, report_progress

_TAGS = ["--embed-metadata", "--embed-thumbnail", "--convert-thumbnails", "jpg"]  # title, artist, cover art
ARGS: dict[str, list[str]] = {
    "mp3": ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", "2", *_TAGS],  # VBR ~190 kbps
    "m4a": ["-f", "ba[acodec^=mp4a]/ba/b", "-x", "--audio-format", "m4a", *_TAGS],  # AAC kept as-is
    "opus": ["-f", "ba[acodec=opus]/ba/b", "-x", "--audio-format", "opus", *_TAGS],  # Opus kept as-is
    "mp4": ["-f", "bv*[vcodec^=avc1]+ba[acodec^=mp4a]/b[vcodec^=avc1]/bv*+ba/b", "--merge-output-format", "mp4",
            "--embed-metadata"],  # H.264 + AAC plays everywhere
    "original": ["-f", "bv*+ba/b", "--embed-metadata"],  # best quality as served (often WebM / AV1)
}
NO_H264 = "this site has no H.264 video: the MP4 may not play on every device"
NO_SUBS = "no subtitles or captions for this video"


class _Failed(Exception):
    def __init__(self, stderr: str):
        super().__init__(stderr)
        self.stderr = stderr


def _run(cmd: list[str]) -> str:
    """Run yt-dlp; feed its progress lines to the ring; kill it on Cancel. Returns stdout, raises _Failed."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace", creationflags=NO_WINDOW)
    err: list[str] = []
    stop = cancel_event() or threading.Event()  # read here: the watcher thread can't see this thread's job

    def watch():
        while proc.poll() is None:
            if stop.is_set():
                proc.kill()
                return
            time.sleep(0.2)

    helpers = [threading.Thread(target=lambda: err.extend(proc.stderr), daemon=True),
               threading.Thread(target=watch, daemon=True)]
    for t in helpers:
        t.start()
    out = []
    for line in proc.stdout:
        out.append(line)
        parts = line.split()
        if len(parts) == 3 and parts[0] == "recast":
            try:
                report_progress(int(float(parts[1])), int(float(parts[2])))
            except ValueError:  # "NA" while the size is unknown
                pass
    proc.wait()
    for t in helpers:
        t.join()
    if stop.is_set():
        raise RuntimeError("cancelled")
    if proc.returncode != 0:
        raise _Failed("".join(err))
    return "".join(out)


def _base(dst: Path, opts: Options, ffmpeg: bool = True) -> list[str]:
    stem = str(dst.with_suffix("")).replace("%", "%%")  # % starts a yt-dlp template field
    cmd = [*links.ytdlp_cmd(), "--no-playlist", "--newline", "--no-colors", "--no-warnings"]
    if ffmpeg and (exe := tools.find_tool("ffmpeg")):
        cmd += ["--ffmpeg-location", str(exe.parent)]
    return cmd + ["--progress-template",
                  "download:recast %(progress.downloaded_bytes)s %(progress.total_bytes,progress.total_bytes_estimate)s",
                  "-o", stem + ".%(ext)s", *cookie_args(opts.cookies)]


def _info(url: str, opts: Options) -> dict:
    return json.loads(_run([*links.ytdlp_cmd(), "-J", "--no-playlist", "--no-warnings", *cookie_args(opts.cookies), "--", url]))


def _media(url: str, target: str, dst: Path, opts: Options) -> list[str]:
    warnings = []
    if target == "mp4" and not any(str(f.get("vcodec", "")).startswith("avc1")
                                   for f in _info(url, opts).get("formats") or []):
        warnings.append(NO_H264)
    clip = ["--download-sections", f"*{opts.clip[0]}-{opts.clip[1]}", "--force-keyframes-at-cuts"] if opts.clip else []
    _run([*_base(dst, opts), *ARGS[target], *clip, "--", url])  # "--": a url is never read as an option
    return warnings


def _transcript(url: str, dst: Path, opts: Options) -> list[str]:
    info = _info(url, opts)
    track = pick_track(info)
    if track is None:
        raise RuntimeError(NO_SUBS)
    kind, lang = track
    _run([*_base(dst, opts, ffmpeg=False), "--skip-download", "--write-subs" if kind == "subs" else "--write-auto-subs",
          "--sub-langs", lang, "--sub-format", "vtt", "--", url])
    vtt = next(iter(dst.parent.glob(glob.escape(dst.stem) + "*.vtt")), None)
    if vtt is None:
        raise RuntimeError(NO_SUBS)
    dst.write_text(vtt_to_markdown(vtt.read_text("utf-8", errors="replace"), info, opts.clip), "utf-8", newline="\n")
    vtt.unlink()
    return []


@converter(("link",), ("md",), lane="net", needs=("yt-dlp",))
@converter(("link",), [t for t in LINK_TARGETS if t != "md"], lane="net", needs=("yt-dlp", "ffmpeg"))
def download(sources: tuple, dst: Path, opts: Options) -> list[str]:
    url, target = str(sources[0]), dst.suffix[1:]
    tools.update_ytdlp()  # at most once a day; sites change often
    for attempt in (1, 2):
        try:
            return _transcript(url, dst, opts) if target == "md" else _media(url, target, dst, opts)
        except _Failed as e:
            # a site change: a newer yt-dlp usually fixes it, so update and try once more
            if attempt == 1 and links.classify(e.stderr) == "changed" and tools.update_ytdlp():
                continue
            raise RuntimeError(links.friendly(e.stderr, opts.cookies)) from None
    raise AssertionError("unreachable")
