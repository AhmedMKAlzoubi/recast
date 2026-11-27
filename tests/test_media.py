import subprocess
from pathlib import Path

import pytest

from convertr.converters import media
from convertr.registry import Options, route


def test_routes_registered():
    r = route("mkv", "mp4")
    assert r.fn is media.convert_media and r.lane == "ffmpeg" and r.needs == ("ffmpeg",)
    assert route("mp4", "mp3") and route("wav", "flac") and route("mp4", "gif") and route("gif", "mp4")
    assert route("mp3", "mp4") is None


def test_args_remux_mkv_to_mp4():
    a = media.ffmpeg_args(Path("a b.mkv"), Path("x.mp4"), "h264", "aac", nvenc=False)
    assert a[:6] == ["-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i"]
    assert "a b.mkv" in a and a[a.index("-c") + 1] == "copy" and a[-1] == "x.mp4"
    assert "+faststart" in a


def test_args_remux_webm_needs_vp9():
    a = media.ffmpeg_args(Path("a.mkv"), Path("x.webm"), "h264", "aac", nvenc=True)
    assert "libvpx-vp9" in a and "libopus" in a and "copy" not in a


def test_args_encode_avi_to_mp4_nvenc():
    a = media.ffmpeg_args(Path("a.avi"), Path("x.mp4"), "mpeg4", "mp3", nvenc=True)
    assert "h264_nvenc" in a and a[a.index("-cq") + 1] == "23" and "192k" in a and "+faststart" in a


def test_args_encode_x264_defaults():
    a = media.ffmpeg_args(Path("a.avi"), Path("x.mkv"), "mpeg4", "mp3", nvenc=False)
    assert "libx264" in a and a[a.index("-crf") + 1] == "23" and "yuv420p" in a


def test_args_avi_target_uses_mp3_audio():
    a = media.ffmpeg_args(Path("a.mov"), Path("x.avi"), "prores", "pcm_s16le", nvenc=False)
    assert "libmp3lame" in a


def test_args_video_to_mp3():
    a = media.ffmpeg_args(Path("a.mp4"), Path("x.mp3"), "h264", "aac", nvenc=False)
    assert "-vn" in a and "libmp3lame" in a and a[a.index("-q:a") + 1] == "2"


def test_args_aac_uses_adts():
    a = media.ffmpeg_args(Path("a.wav"), Path("x.aac"), None, "pcm_s16le", nvenc=False)
    assert a[a.index("-f") + 1] == "adts"


def test_args_gif_uses_palette():
    a = media.ffmpeg_args(Path("a.mp4"), Path("x.gif"), "h264", "aac", nvenc=False)
    assert any("palettegen" in x for x in a) and "-an" in a


def make_clip(path: Path):
    from convertr.tools import find_tool

    ff = find_tool("ffmpeg")
    if not ff:
        pytest.skip("ffmpeg not available")
    subprocess.run(
        [str(ff), "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x240:d=2",
         "-f", "lavfi", "-i", "sine=d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        check=True,
    )
    return path


@pytest.mark.slow
def test_real_mp4_to_webm_and_mp3(tmp_path):
    clip = make_clip(tmp_path / "clip.mp4")
    media.convert_media((clip,), tmp_path / "c.webm", Options())
    media.convert_media((clip,), tmp_path / "c.mp3", Options())
    assert media.probe(tmp_path / "c.webm") == ("vp9", "opus")
    assert media.probe(tmp_path / "c.mp3") == (None, "mp3")


@pytest.mark.slow
def test_real_unicode_path(tmp_path):
    clip = make_clip(tmp_path / "مقطع تجريبي.mp4")
    media.convert_media((clip,), tmp_path / "مقطع تجريبي.mkv", Options())
    assert media.probe(tmp_path / "مقطع تجريبي.mkv") == ("h264", "aac")


@pytest.mark.slow
def test_corrupt_input_raises_with_stderr(tmp_path):
    make_clip(tmp_path / "ok.mp4")  # ensures ffmpeg exists
    (tmp_path / "bad.mp4").write_bytes(b"garbage")
    with pytest.raises(RuntimeError):
        media.convert_media((tmp_path / "bad.mp4",), tmp_path / "bad.mkv", Options())
