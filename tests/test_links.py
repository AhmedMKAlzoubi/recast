import pytest

from recast.links import (
    LINK_TARGETS, Link, classify, link_targets, links_in, parse_clip, pick_track, safe_name, vtt_to_markdown,
)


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
