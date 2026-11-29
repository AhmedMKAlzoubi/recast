"""Downloading links through the runner, with tests/fake_ytdlp.py standing in for yt-dlp."""
import threading
import time

import pytest

from recast import tools
from recast.links import Link, plan_links
from recast.registry import Options, load_all
from recast.runner import run

VIDEO = {"title": "x", "formats": [{"vcodec": "avc1", "acodec": "mp4a"}]}


@pytest.fixture(autouse=True)
def _routes(monkeypatch):
    load_all()
    monkeypatch.setattr(tools, "find_tool", lambda n: tools.Path("C:/fake") / f"{n}.exe")


def test_mp3_download_lands_with_args(fake_ytdlp, tmp_path):
    log = fake_ytdlp(info={**VIDEO, "title": "Song"})
    rep = run(plan_links([Link("https://y/1", title="Song")], "mp3", tmp_path, set()), Options())
    assert [p.name for p in rep.outputs[tmp_path / "Song.mp3"]] == ["Song.mp3"]
    args = log()[-1]
    assert args[args.index("--audio-format") + 1] == "mp3"
    assert "--embed-thumbnail" in args and "--no-playlist" in args
    assert args[args.index("--ffmpeg-location") + 1] == str(tools.Path("C:/fake"))


def test_original_keeps_real_extension(fake_ytdlp, tmp_path):
    fake_ytdlp(info={"title": "V", "formats": [{"vcodec": "vp9", "acodec": "opus"}]})
    rep = run(plan_links([Link("u", title="V")], "original", tmp_path, set()), Options())
    assert [p.name for p in rep.outputs[tmp_path / "V.original"]] == ["V.webm"]


def test_mp4_warns_without_h264(fake_ytdlp, tmp_path):
    fake_ytdlp(info={"title": "V", "formats": [{"vcodec": "vp9", "acodec": "opus"}]})
    rep = run(plan_links([Link("u", title="V")], "mp4", tmp_path, set()), Options())
    assert [p.name for p in rep.outputs[tmp_path / "V.mp4"]] == ["V.mp4"]
    assert rep.warnings[0][1] == "this site has no H.264 video: the MP4 may not play on every device"


def test_clip_and_cookies_args(fake_ytdlp, tmp_path):
    log = fake_ytdlp(info=VIDEO)
    run(plan_links([Link("u", title="S")], "mp3", tmp_path, set()), Options(clip=(80.0, 225.0), cookies="firefox"))
    a = log()[-1]
    assert a[a.index("--download-sections") + 1] == "*80.0-225.0" and "--force-keyframes-at-cuts" in a
    assert a[a.index("--cookies-from-browser") + 1] == "firefox"


def test_transcript_written_as_markdown(fake_ytdlp, tmp_path):
    fake_ytdlp(info={"title": "Talk", "language": "en", "subtitles": {"en": [{}]}, "automatic_captions": {}},
               vtt="WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nhi\n")
    rep = run(plan_links([Link("u", title="Talk")], "md", tmp_path, set()), Options())
    [md] = rep.outputs[tmp_path / "Talk.md"]
    assert "**[0:01]** hi" in md.read_text("utf-8") and not list(tmp_path.glob("*.vtt"))


def test_no_subtitles_fails_cleanly(fake_ytdlp, tmp_path):
    fake_ytdlp(info={"title": "T", "subtitles": {}, "automatic_captions": {}})
    rep = run(plan_links([Link("u", title="T")], "md", tmp_path, set()), Options())
    assert "no subtitles or captions for this video" in rep.failed[0][1]


def test_progress_reported(fake_ytdlp, tmp_path):
    fake_ytdlp(info=VIDEO)
    got = []
    run(plan_links([Link("u", title="x")], "mp3", tmp_path, set()), Options(),
        lambda ev: ev.progress and got.append(ev.progress))
    assert got == [(50, 100), (100, 100)]


def test_playlist_item_failure_isolated(fake_ytdlp, tmp_path):
    fake_ytdlp(info=VIDEO, fails={"u2": "ERROR: Private video"})
    rep = run(plan_links([Link("u1", title="a", playlist="P"), Link("u2", title="b", playlist="P")],
                         "mp3", tmp_path, set()), Options())
    assert len(rep.done) == 1 and "Private video" in rep.failed[0][1]


def test_site_change_updates_and_retries_once(fake_ytdlp, tmp_path, monkeypatch):
    fake_ytdlp(info=VIDEO, fail="ERROR: Unsupported URL: u", fail_times=1)
    updates = iter([False, True])  # before the first attempt: nothing new; after the failure: updated
    monkeypatch.setattr(tools, "update_ytdlp", lambda *a, **k: next(updates))
    rep = run(plan_links([Link("u", title="x")], "mp3", tmp_path, set()), Options())
    assert len(rep.done) == 1


def test_site_change_without_update_fails(fake_ytdlp, tmp_path):
    fake_ytdlp(info=VIDEO, fail="ERROR: Unsupported URL: u")
    rep = run(plan_links([Link("u", title="x")], "mp3", tmp_path, set()), Options())
    assert rep.failed[0][1].endswith("Unsupported URL: u")


def test_signin_failure_message(fake_ytdlp, tmp_path):
    fake_ytdlp(info={"title": "x"}, fail="ERROR: Sign in to confirm you're not a bot")
    rep = run(plan_links([Link("u", title="x")], "mp3", tmp_path, set()), Options())
    assert rep.failed[0][1].endswith("This post needs you signed in: choose a browser in the gear card")


def test_cancel_kills_download(fake_ytdlp, tmp_path):
    fake_ytdlp(info=VIDEO, sleep=30)
    cancel = threading.Event()

    def on_event(ev):
        if ev.status == "started":
            threading.Timer(0.5, cancel.set).start()

    t0 = time.monotonic()
    rep = run(plan_links([Link("u", title="x")], "mp3", tmp_path, set()), Options(), on_event, cancel)
    assert time.monotonic() - t0 < 5 and len(rep.cancelled) == 1 and not rep.failed
    assert list(tmp_path.iterdir()) == []


def test_urls_never_read_as_options(fake_ytdlp, tmp_path):
    # a hostile playlist could list "--exec=..." as an item's url
    log = fake_ytdlp(info={"title": "x", "formats": [{"vcodec": "vp9", "acodec": "opus"}],
                           "subtitles": {"en": [{}]}}, vtt="WEBVTT\n")
    for target in ("mp3", "mp4", "md"):
        run(plan_links([Link("--exec=calc", title=target)], target, tmp_path, set()), Options())
    assert log() and all(a[-2:] == ["--", "--exec=calc"] for a in log())
