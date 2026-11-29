import pytest

from recast.links import (
    LINK_TARGETS, Link, classify, friendly, link_targets, links_in, lookup, parse_clip, pick_track, plan_links,
    safe_name, vtt_to_markdown,
)
from recast.registry import load_all


def test_links_in_dedupes_and_ignores_text():
    assert links_in("see https://youtu.be/a\nhttps://youtu.be/a  http://x.com/v?id=1 ftp://no") == \
        ["https://youtu.be/a", "http://x.com/v?id=1"]


def test_parse_clip():
    assert parse_clip("") is None
    assert parse_clip("1:20-3:45") == (80.0, 225.0)
    assert parse_clip("90 - 1:00:00") == (90.0, 3600.0)
    for bad in ("3:45-1:20", "abc", "1:2:3:4-5", "5-5"):
        with pytest.raises(ValueError):
            parse_clip(bad)


def test_safe_name_strips_forbidden_and_reserved():
    assert safe_name('AC/DC: "Live" <2024>?*|') == "AC DC Live 2024"
    assert safe_name("CON") == "CON_"
    assert safe_name("  dots... ") == "dots"
    assert safe_name("") == "download"
    assert safe_name("🎵 song") == "🎵 song"


def test_safe_name_caps_length():
    assert len(safe_name("x" * 300)) == 150


def test_classify():
    assert classify("ERROR: Sign in to confirm you're not a bot") == "signin"
    assert classify("ERROR: [instagram] abc: login required") == "signin"
    assert classify("ERROR: Could not copy Chrome cookie database") == "cookies"
    assert classify("ERROR: Failed to decrypt with DPAPI") == "cookies"
    assert classify("ERROR: Unsupported URL: https://x") == "changed"
    assert classify("ERROR: [youtube] x: Unable to extract nsig") == "changed"
    assert classify("ERROR: Private video") == "other"


def test_pick_track_prefers_uploader_subs_in_video_language():
    info = {"language": "de", "subtitles": {"en": [{}], "de": [{}]}, "automatic_captions": {"de": [{}]}}
    assert pick_track(info) == ("subs", "de")
    assert pick_track({"language": "de", "subtitles": {"en": [{}]}, "automatic_captions": {"de": [{}]}}) == ("auto", "de")
    assert pick_track({"language": "fr", "subtitles": {}, "automatic_captions": {"en": [{}]}}) == ("auto", "en")
    assert pick_track({"subtitles": {"live_chat": [{}]}, "automatic_captions": {}}) is None


VTT = """WEBVTT

00:00:01.000 --> 00:00:03.000
hello <c>there</c>

00:00:02.500 --> 00:00:05.000
hello there
general

00:01:05.000 --> 00:01:07.000
new minute
"""


def test_vtt_to_markdown_dedupes_and_paragraphs():
    info = {"title": "Talk", "uploader": "Chan", "webpage_url": "https://y/1", "upload_date": "20240102"}
    md = vtt_to_markdown(VTT, info, None)
    assert md.startswith("# Talk\n\nChan · 2024-01-02 · https://y/1\n\n")
    assert "**[0:01]** hello there general" in md
    assert "**[1:05]** new minute" in md
    assert md.count("hello there") == 1


def test_vtt_to_markdown_clip_keeps_lines_in_range():
    md = vtt_to_markdown(VTT, {"title": "T"}, (60.0, 120.0))
    assert "new minute" in md and "hello" not in md


def test_link_targets_hide_what_cannot_apply():
    assert link_targets([Link("u", has_subs=False)]) == ["mp3", "m4a", "opus", "mp4", "original"]
    assert link_targets([Link("u", audio_only=True)]) == ["mp3", "m4a", "opus", "original", "md"]
    assert link_targets([Link("a", has_subs=False), Link("b")]) == list(LINK_TARGETS)


def test_link_name_and_str():
    assert Link("https://y/1").name == "https://y/1" and Link("u", title="T").name == "T"
    assert str(Link("https://y/1", title="T")) == "https://y/1"


def test_lookup_single_video(fake_ytdlp):
    fake_ytdlp(info={"title": "Song", "uploader": "Band", "duration": 200, "language": "en",
                     "subtitles": {}, "automatic_captions": {"en": [{}]},
                     "formats": [{"vcodec": "avc1", "acodec": "mp4a"}]})
    [lk] = lookup("https://youtu.be/x")
    assert (lk.title, lk.uploader, lk.duration, lk.has_subs, lk.audio_only, lk.playlist) == \
        ("Song", "Band", 200, True, False, "")


def test_lookup_playlist_expands_flat(fake_ytdlp):
    fake_ytdlp(info={"_type": "playlist", "title": "Mix", "entries": [
        {"url": "https://youtu.be/a", "title": "A"}, {"url": "https://youtu.be/b", "title": "B"}]})
    got = lookup("https://youtube.com/playlist?list=1")
    assert [(lk.url, lk.playlist) for lk in got] == [("https://youtu.be/a", "Mix"), ("https://youtu.be/b", "Mix")]


def test_lookup_audio_only_and_no_media(fake_ytdlp):
    fake_ytdlp(info={"title": "t", "formats": [{"vcodec": "none", "acodec": "opus"}]})
    assert lookup("https://soundcloud.com/x")[0].audio_only
    fake_ytdlp(info={"title": "photo", "formats": []})
    with pytest.raises(LookupError, match="no video or audio in this post"):
        lookup("https://instagram.com/p/x")


def test_lookup_never_expands_watch_links(fake_ytdlp):
    log = fake_ytdlp(info={"title": "t", "formats": [{"vcodec": "avc1", "acodec": "mp4a"}]})
    lookup("https://www.youtube.com/watch?v=x&list=y")
    assert {"-J", "--flat-playlist", "--no-playlist"} <= set(log()[-1])


def test_lookup_signin_message(fake_ytdlp):
    fake_ytdlp(fail="ERROR: [instagram] x: login required")
    with pytest.raises(LookupError, match="This post needs you signed in: choose a browser in the gear card"):
        lookup("https://instagram.com/reel/x")


def test_lookup_passes_cookies(fake_ytdlp, tmp_path):
    log = fake_ytdlp(info={"title": "t"})
    lookup("https://x/1", "firefox")
    assert log()[-1][log()[-1].index("--cookies-from-browser") + 1] == "firefox"
    lookup("https://x/1", str(tmp_path / "cookies.txt"))
    assert log()[-1][log()[-1].index("--cookies") + 1] == str(tmp_path / "cookies.txt")


def test_friendly_messages():
    assert friendly("ERROR: Could not copy Chrome cookie database", "chrome") == \
        "Couldn't read Chrome's sign-in: try Firefox or a cookies.txt file"
    assert friendly("WARNING: x\nERROR: [youtube] abc: Video unavailable\n", "") == "[youtube] abc: Video unavailable"


def test_plan_links_names_and_playlist_folder(tmp_path):
    load_all()
    jobs = plan_links([Link("u1", title="A/B"), Link("u2", title="Song", playlist="Mix"),
                       Link("u3", title="Song", playlist="Mix")], "mp3", tmp_path, set())
    assert [j.dst for j in jobs] == [tmp_path / "A B.mp3", tmp_path / "Mix" / "Song.mp3",
                                     tmp_path / "Mix" / "Song (1).mp3"]
    assert all(j.out_root == tmp_path and j.route.lane == "net" for j in jobs)
    assert plan_links([Link("u", title="x")], "original", tmp_path, set())[0].dst.name == "x.original"
    assert plan_links([Link("u", title="x")], "md", tmp_path, set())[0].route.needs == ("yt-dlp",)


def test_lookup_rejects_non_web_links_and_ends_options(fake_ytdlp):
    log = fake_ytdlp(info={"_type": "playlist", "title": "P", "entries": [{"url": "https://y/a"}]})
    with pytest.raises(LookupError, match="not a web link"):
        lookup("--exec=calc")
    lookup("https://y/list")
    assert log()[-1][-2:] == ["--", "https://y/list"]  # whatever the url says, yt-dlp reads it as a url
