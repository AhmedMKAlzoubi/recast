"""Links to posted videos, downloaded with yt-dlp: audio, video, or the transcript as Markdown."""
from __future__ import annotations

from pathlib import Path

from ..links import LINK_TARGETS
from ..registry import Options, converter


@converter(("link",), ("md",), lane="net", needs=("yt-dlp",))
@converter(("link",), [t for t in LINK_TARGETS if t != "md"], lane="net", needs=("yt-dlp", "ffmpeg"))
def download(sources: tuple, dst: Path, opts: Options) -> list[str]:
    raise NotImplementedError("downloading links")
