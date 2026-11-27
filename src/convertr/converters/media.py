"""Video and audio through FFmpeg: remux when codecs already fit, else encode (NVENC when it works)."""
from __future__ import annotations

import functools
import json
import subprocess
from pathlib import Path

from ..registry import Options, converter, ext_of
from ..tools import find_tool

VIDEO_EXTS = ("mp4", "mkv", "webm", "avi", "mov")
AUDIO_EXTS = ("mp3", "wav", "flac", "ogg", "m4a", "aac", "opus")

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_GIF_VF = "fps=12,scale='min(720,iw)':-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse"
_EVEN = "scale=trunc(iw/2)*2:trunc(ih/2)*2"  # yuv420p needs even dimensions
_AUDIO_ARGS = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    "m4a": ["-c:a", "aac", "-b:a", "192k"],
    "aac": ["-c:a", "aac", "-b:a", "192k", "-f", "adts"],
    "flac": ["-c:a", "flac"],
    "wav": ["-c:a", "pcm_s16le"],
    "ogg": ["-c:a", "libvorbis", "-q:a", "5"],
    "opus": ["-c:a", "libopus", "-b:a", "128k"],
}


def _can_remux(out: str, v: str | None, a: str | None) -> bool:
    if out in ("mp4", "mov", "mkv"):
        audio_ok = {"aac", "mp3", None} | ({"opus", "flac", "vorbis"} if out == "mkv" else set())
        return v in ("h264", "hevc", "av1") and a in audio_ok
    if out == "webm":
        return v in ("vp8", "vp9", "av1") and a in ("opus", "vorbis", None)
    return False


def ffmpeg_args(src: Path, dst: Path, vcodec: str | None, acodec: str | None, nvenc: bool) -> list[str]:
    out = ext_of(dst)
    a = ["-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src)]
    if out == "gif":
        a += ["-vf", _GIF_VF, "-an"]
    elif out in AUDIO_EXTS:
        a += ["-vn", *_AUDIO_ARGS[out]]
    elif _can_remux(out, vcodec, acodec):
        a += ["-c", "copy"]
    elif out == "webm":
        a += ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-c:a", "libopus", "-b:a", "128k"]
    else:
        v = ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "23"] if nvenc else ["-c:v", "libx264", "-preset", "medium", "-crf", "23"]
        a += [*v, "-vf", _EVEN, "-pix_fmt", "yuv420p"]
        a += ["-c:a", "libmp3lame", "-q:a", "2"] if out == "avi" else ["-c:a", "aac", "-b:a", "192k"]
    if out in VIDEO_EXTS and out != "mkv":
        a += ["-sn"]  # subtitle formats rarely survive container changes; mkv keeps them
    if out in ("mp4", "mov"):
        a += ["-movflags", "+faststart"]
    return a + [str(dst)]


def _ffprobe() -> Path:
    ff = find_tool("ffmpeg")
    if ff is None:
        raise RuntimeError("FFmpeg is not installed")
    return ff.with_name("ffprobe.exe") if ff.with_name("ffprobe.exe").exists() else Path("ffprobe")


def probe(src: Path) -> tuple[str | None, str | None]:
    r = subprocess.run(
        [str(_ffprobe()), "-v", "error", "-show_entries", "stream=codec_type,codec_name:stream_disposition=attached_pic",
         "-of", "json", str(src)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW,
    )
    streams = json.loads(r.stdout or "{}").get("streams", [])
    v = next((s["codec_name"] for s in streams if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s["codec_name"] for s in streams if s.get("codec_type") == "audio"), None)
    return v, a


@functools.cache
def nvenc_available() -> bool:
    ff = find_tool("ffmpeg")
    if ff is None:
        return False
    r = subprocess.run([str(ff), "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                        "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True, creationflags=_NO_WINDOW)
    return r.returncode == 0


def _run(ff: Path, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([str(ff), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=_NO_WINDOW)


@converter(VIDEO_EXTS, (*VIDEO_EXTS, "gif", *AUDIO_EXTS), lane="ffmpeg", needs=("ffmpeg",))
@converter(AUDIO_EXTS, AUDIO_EXTS, lane="ffmpeg", needs=("ffmpeg",))
@converter(["gif"], ["mp4", "webm"], lane="ffmpeg", needs=("ffmpeg",))
def convert_media(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    ff = find_tool("ffmpeg")
    if ff is None:
        raise RuntimeError("FFmpeg is not installed")
    v, a = probe(srcs[0])
    if v is None and a is None:
        raise RuntimeError("no audio or video streams found (corrupt or unsupported file)")
    nvenc = nvenc_available()
    r = _run(ff, ffmpeg_args(srcs[0], dst, v, a, nvenc))
    if r.returncode != 0 and nvenc:  # GPU encoder can refuse some inputs; retry on CPU
        r = _run(ff, ffmpeg_args(srcs[0], dst, v, a, False))
    if r.returncode != 0:
        raise RuntimeError("ffmpeg: " + " | ".join(r.stderr.strip().splitlines()[-5:]))
    return []
