"""The real thing: yt-dlp against YouTube's first video (19 s). Needs the network; run with -m slow."""
import pytest

from recast import links, tools
from recast.links import lookup, plan_links
from recast.registry import Options, load_all
from recast.runner import run

URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"  # "Me at the zoo"


@pytest.fixture
def real_ytdlp(tmp_path, monkeypatch):
    ffmpeg = tools.find_tool("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs FFmpeg (convert one video in the Recast window once)")
    exe = tools.find_tool("yt-dlp")
    if exe is None:  # fetch the pinned, checksum-checked yt-dlp into this test's own folder
        with monkeypatch.context() as m:
            m.setattr(tools, "BIN_DIR", tmp_path / "bin")
            exe = tools.download_tool("yt-dlp")
    monkeypatch.setattr(links, "ytdlp_cmd", lambda: [str(exe)])
    monkeypatch.setattr(tools, "find_tool", lambda n: {"ffmpeg": ffmpeg, "yt-dlp": exe}.get(n))
    monkeypatch.setattr(tools, "update_ytdlp", lambda *a, **k: False)
    load_all()


@pytest.mark.slow
def test_live_lookup_mp3_and_transcript(real_ytdlp, tmp_path):
    [lk] = lookup(URL)
    assert lk.title and lk.duration and not lk.audio_only
    out = tmp_path / "out"
    rep = run(plan_links([lk], "mp3", out, set()), Options())
    assert not rep.failed, rep.failed
    [mp3] = rep.outputs[next(iter(rep.outputs))]
    assert mp3.suffix == ".mp3" and mp3.stat().st_size > 50_000
    rep = run(plan_links([lk], "md", out, set()), Options())
    assert rep.done or "no subtitles or captions for this video" in rep.failed[0][1]
