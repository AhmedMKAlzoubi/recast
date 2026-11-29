import pytest

from recast.split import estimate_tokens, parse_pages, split_markdown, write_parts


def test_estimate_is_characters_over_four():
    assert estimate_tokens("x" * 4000) == 1000


def test_split_cuts_only_at_page_markers():
    md = "".join(f"<!-- page {n} -->\n\n{'x' * 400}\n\n" for n in range(1, 11))  # ~105 tokens a page, marker included
    parts = split_markdown(md, 320)  # 3 pages a part
    assert len(parts) == 4 and all(p.startswith("<!-- page ") for p in parts) and "".join(parts) == md


def test_split_never_inside_a_table():
    md = ("<!-- page 1 -->\n\n<table><tr><td>" + "y" * 1200 + "\n\n<!-- page 2 -->\n\n" + "z" * 100
          + "</td></tr></table>\n\n<!-- page 3 -->\n\nq")
    assert all(p.count("<table") == p.count("</table>") for p in split_markdown(md, 200))


def test_split_prefers_a_heading_page():
    # page 1 is ~189 tokens, past 80% of 230; pages 1 and 2 would still fit together (~225), so the cut is a choice
    md = ("<!-- page 1 -->\n\n" + "a" * 740 + "\n\n<!-- page 2 -->\n\n## 3 Functional overview\n\n" + "b" * 100
          + "\n\n<!-- page 3 -->\n\n" + "c" * 100)
    assert split_markdown(md, 230)[1].startswith("<!-- page 2 -->\n\n## 3")


def test_small_file_stays_whole():
    md = "<!-- page 1 -->\n\nshort\n"
    assert split_markdown(md, 150_000) == [md]


def test_write_parts_names_and_never_overwrites(tmp_path):
    (tmp_path / "ds (part 1 of 2).md").write_text("mine")
    paths = write_parts(tmp_path / "ds.md", ["a", "b"])
    assert (tmp_path / "ds (part 1 of 2).md").read_text() == "mine" and len(paths) == 2
    assert [p.read_text() for p in paths] == ["a", "b"]


@pytest.mark.parametrize("text, want", [("40-60", (40, 60)), (" 7 ", (7, 7)), ("all", None), ("", None), ("3–5", (3, 5))])
def test_parse_pages(text, want):
    assert parse_pages(text) == want


@pytest.mark.parametrize("text", ["abc", "60-40", "0-3", "1-2-3"])
def test_parse_pages_rejects(text):
    with pytest.raises(ValueError):
        parse_pages(text)


def test_markdown_files_looks_inside_output_folders(tmp_path):
    from recast.split import markdown_files

    (tmp_path / "DS").mkdir()
    (tmp_path / "DS" / "DS.md").write_text("x", "utf-8")
    (tmp_path / "DS" / "images").mkdir()
    (tmp_path / "plain.md").write_text("y", "utf-8")
    (tmp_path / "a.png").write_bytes(b"p")
    got = markdown_files([tmp_path / "DS", tmp_path / "plain.md", tmp_path / "a.png"])
    assert got == [tmp_path / "DS" / "DS.md", tmp_path / "plain.md"]
