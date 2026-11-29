"""Links to posted videos (YouTube, Instagram, TikTok, ...): what a link is, and the pure helpers around yt-dlp."""
from __future__ import annotations

import html
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Sequence

if TYPE_CHECKING:
    from .paths import Job

LINK_TARGETS = ("mp3", "m4a", "opus", "mp4", "original", "md")
BROWSERS = ("firefox", "chrome", "edge", "brave")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SIGNIN = "This post needs you signed in: choose a browser in the gear card"
NO_MEDIA = "no video or audio in this post"


@dataclass(frozen=True)
class Link:
    url: str
    title: str = ""
    uploader: str = ""
    duration: float | None = None
    has_subs: bool = True  # unknown (playlist entries) counts as yes
    audio_only: bool = False
    playlist: str = ""
    language: str = ""

    @property
    def name(self) -> str:
        return self.title or self.url

    def __str__(self) -> str:
        return self.url


def links_in(text: str) -> list[str]:
    """The http(s) links in some text (a paste or a dropped text), each once, in order."""
    return list(dict.fromkeys(t for t in text.split() if t.lower().startswith(("http://", "https://"))))


def _seconds(text: str) -> float:
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3 or not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts):
        raise ValueError(f"not a time: {text.strip()!r}")
    total = 0.0
    for p in parts:
        total = total * 60 + float(p)
    return total


def parse_clip(text: str) -> tuple[float, float] | None:
    """'1:20-3:45' -> (80.0, 225.0); blank -> None (the whole video)."""
    if not text.strip():
        return None
    a, sep, b = text.partition("-")
    if not sep:
        raise ValueError("a clip looks like 1:20-3:45")
    start, end = _seconds(a), _seconds(b)
    if end <= start:
        raise ValueError("the end of the clip must come after its start")
    return start, end


_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_name(title: str) -> str:
    """A post title as a Windows file name."""
    name = re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)).strip(" .")
    if name.upper() in _RESERVED:
        name += "_"
    return name[:150].strip(" .") or "download"


def classify(stderr: str) -> Literal["signin", "cookies", "changed", "other"]:
    s = stderr.lower()
    if "dpapi" in s or ("cookie" in s and any(k in s for k in ("database", "decrypt", "could not"))):
        return "cookies"
    if any(k in s for k in ("sign in", "login required", "log in", "logged-in", "--cookies", "authentication")):
        return "signin"
    if any(k in s for k in ("unsupported url", "unable to extract", "nsig", "please report this issue")):
        return "changed"
    return "other"


def _track(tracks: dict, lang: str) -> str | None:
    keys = [k for k in tracks if k != "live_chat"]
    return next((k for k in keys if k == lang), None) or next((k for k in keys if k.startswith(lang + "-")), None)


def pick_track(info: dict) -> tuple[Literal["subs", "auto"], str] | None:
    """The uploader's subtitles in the video's language, then automatic captions in it, then the same in English."""
    subs, auto = info.get("subtitles") or {}, info.get("automatic_captions") or {}
    for lang in dict.fromkeys((info.get("language") or "en", "en")):
        for kind, tracks in (("subs", subs), ("auto", auto)):
            if key := _track(tracks, lang):
                return kind, key
    return None


_CUE = re.compile(r"((?:\d+:)?\d{1,2}:\d{2}\.\d{3})\s+-->\s+")


def _clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def vtt_to_markdown(vtt: str, info: dict, clip: tuple[float, float] | None) -> str:
    """Subtitles as readable Markdown: a header, then a paragraph about every minute, each starting with its time."""
    paragraphs: list[tuple[float, list[str]]] = []
    recent: list[str] = []  # rolling auto-captions repeat the previous line or two in the next cue
    for block in re.split(r"\n\s*\n", vtt.replace("\r\n", "\n")):
        lines = block.strip().split("\n")
        at = next((i for i, line in enumerate(lines) if _CUE.match(line)), None)
        if at is None:
            continue
        start = _seconds(_CUE.match(lines[at]).group(1))
        if clip and not clip[0] <= start < clip[1]:
            continue
        for raw in lines[at + 1:]:
            text = html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()
            if not text or text in recent:
                continue
            recent = (recent + [text])[-3:]
            if not paragraphs or start - paragraphs[-1][0] >= 60:
                paragraphs.append((start, []))
            paragraphs[-1][1].append(text)
    date = info.get("upload_date") or ""
    meta = [info.get("uploader") or info.get("channel") or "",
            f"{date[:4]}-{date[4:6]}-{date[6:]}" if len(date) == 8 else "", info.get("webpage_url") or ""]
    head = f"# {info.get('title') or 'Transcript'}\n\n" + (" · ".join(m for m in meta if m) + "\n\n" if any(meta) else "")
    return head + "\n\n".join(f"**[{_clock(t)}]** " + " ".join(words) for t, words in paragraphs) + "\n"


def link_targets(links: Sequence[Link]) -> list[str]:
    """The petals that make sense for these links: no Transcript without subtitles, no MP4 for audio-only posts."""
    drop = set()
    if not any(lk.has_subs for lk in links):
        drop.add("md")
    if links and all(lk.audio_only for lk in links):
        drop.add("mp4")
    return [t for t in LINK_TARGETS if t not in drop]


def ytdlp_cmd() -> list[str]:
    """How to start yt-dlp. Tests replace this one function with a fake."""
    from .tools import find_tool

    exe = find_tool("yt-dlp")
    if exe is None:
        raise FileNotFoundError("yt-dlp")
    return [str(exe)]


def cookie_args(cookies: str) -> list[str]:
    """'' = no sign-in; a browser name = read its sign-in; anything else = a cookies.txt file. Recast stores none."""
    if not cookies:
        return []
    return ["--cookies-from-browser", cookies] if cookies in BROWSERS else ["--cookies", cookies]


def friendly(stderr: str, cookies: str) -> str:
    kind = classify(stderr)
    if kind == "signin":
        return SIGNIN
    if kind == "cookies":
        who = cookies.capitalize() if cookies in BROWSERS else "the cookies file"
        return f"Couldn't read {who}'s sign-in: try Firefox or a cookies.txt file"
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    err = [ln.split("ERROR:", 1)[1].strip() for ln in lines if "ERROR:" in ln]
    return err[-1] if err else (lines[-1] if lines else "yt-dlp failed")


def lookup(url: str, cookies: str = "") -> list[Link]:
    """What a link is: one Link, or one per playlist item. Raises LookupError with a message for people."""
    if not url.lower().startswith(("http://", "https://")):
        raise LookupError(f"not a web link: {url}")
    try:
        r = subprocess.run([*ytdlp_cmd(), "-J", "--flat-playlist", "--no-playlist", "--no-warnings",
                            *cookie_args(cookies), "--", url], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise LookupError("the site took too long to answer") from None
    if r.returncode != 0:
        raise LookupError(friendly(r.stderr, cookies))
    info = json.loads(r.stdout)
    if info.get("_type") == "playlist":
        return [Link(e.get("url") or e.get("webpage_url") or "", e.get("title") or "", duration=e.get("duration"),
                     playlist=info.get("title") or "") for e in info.get("entries") or [] if e]
    formats = info.get("formats")
    if formats is not None and not info.get("url") and             all(f.get("vcodec") == "none" and f.get("acodec") == "none" for f in formats):
        raise LookupError(NO_MEDIA)  # also true for an empty list: a photo post
    return [Link(info.get("webpage_url") or url, info.get("title") or "", info.get("uploader") or info.get("channel") or "",
                 info.get("duration"), has_subs=pick_track(info) is not None,
                 audio_only=bool(formats) and all(f.get("vcodec") == "none" for f in formats),
                 language=info.get("language") or "")]


def plan_links(links: Sequence[Link], target: str, folder: Path, taken: set[Path]) -> list["Job"]:
    """One job per link: <folder>/[<playlist>/]<title>.<target>, never overwriting."""
    from .paths import Job, unique_path
    from .registry import route

    r = route("link", target)
    jobs = []
    for lk in links:
        where = folder / safe_name(lk.playlist) if lk.playlist else folder
        jobs.append(Job((lk,), unique_path(where / f"{safe_name(lk.title or lk.url)}.{target}", taken), r, folder))
    return jobs


def default_folder() -> Path:
    from PySide6.QtCore import QStandardPaths

    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)) / "Recast"
