import json
import re
from pathlib import Path

import pytest

from convertr.registry import Options, route

FIX = Path(__file__).parent / "fixtures"
ANSWERS = json.loads((FIX / "synthetic_datasheet.answers.json").read_text("utf-8"))
TABLES = {t["id"]: t for t in ANSWERS["tables"]}


def same(text: str) -> str:
    """Docling writes the long dash and the Unicode minus as '-'; the value is unchanged."""
    return text.replace("—", "-").replace("−", "-").replace("–", "-")


def pipe_rows(md: str) -> list[list[str]]:
    return [[c.strip() for c in line.strip().strip("|").split("|")] for line in md.splitlines() if line.startswith("|")]


def assert_rows_present(md: str, rows: list[list[str]]):
    got = pipe_rows(same(md))
    missing = [[same(c) for c in r] for r in rows if [same(c) for c in r] not in got]
    assert not missing, f"{len(missing)} rows wrong, e.g. {missing[:3]}"


def test_routes_registered():
    from convertr.converters import pdf_md

    for src in ["pdf", "pptx", "png", "jpg", "tiff", "bmp", "webp"]:
        r = route(src, "md")
        assert r.fn is pdf_md.to_markdown and r.lane == "docling" and r.needs == ()


@pytest.fixture(scope="module")
def md(tmp_path_factory):
    from convertr.converters.pdf_md import to_markdown

    out = tmp_path_factory.mktemp("md") / "synthetic_datasheet.md"
    to_markdown((FIX / "synthetic_datasheet.pdf",), out, Options())
    return out.read_text("utf-8")


@pytest.mark.slow
def test_pin_table_exact(md):
    assert_rows_present(md, TABLES["pins"]["rows"])


@pytest.mark.slow
def test_register_map_exact(md):
    assert_rows_present(md, TABLES["registers"]["rows"])


@pytest.mark.slow
def test_merged_table_is_html_with_all_values(md):
    start = md.index("<table")
    html = md[start: md.index("</table>", start)]
    for row in TABLES["electrical"]["rows"]:
        for cell in row:
            assert same(cell) in same(html), cell


@pytest.mark.slow
def test_page_markers_in_order(md):
    assert re.findall(r"<!-- page (\d+) -->", md) == ["1", "2", "3", "4"]


@pytest.mark.slow
def test_each_item_on_its_own_page_only(md):
    pages = re.split(r"<!-- page \d+ -->", md)[1:]
    assert pages[0].count("[figure:") == 1 and all("[figure:" not in p for p in pages[1:])
    assert ["<table" in p for p in pages] == [False, False, True, False]


@pytest.mark.slow
def test_footer_and_header_stripped(md):
    assert "DS-0042 Rev C" not in md and ANSWERS["header"] not in md


@pytest.mark.slow
def test_figure_placeholder(md):
    assert f"[figure: {ANSWERS['figure_caption']}]" in md


@pytest.mark.slow
def test_save_images(tmp_path):
    from convertr.converters.pdf_md import to_markdown

    out = tmp_path / "XC-42 data sheet.md"  # spaces in the name, like most real datasheets
    to_markdown((FIX / "synthetic_datasheet.pdf",), out, Options(save_images=True))
    assert (tmp_path / "XC-42 data sheet_images" / "fig-1.png").exists()
    assert f"![{ANSWERS['figure_caption']}](<XC-42 data sheet_images/fig-1.png>)" in out.read_text("utf-8")


@pytest.mark.slow
def test_page_progress_reported(tmp_path):
    from convertr.converters.pdf_md import to_markdown
    from convertr.registry import set_progress_hook

    seen = []
    set_progress_hook(lambda d, t: seen.append((d, t)))
    try:
        to_markdown((FIX / "synthetic_datasheet.pdf",), tmp_path / "ds.md", Options())
    finally:
        set_progress_hook(None)
    assert seen and seen[-1] == (4, 4) and [d for d, _ in seen] == sorted(d for d, _ in seen)
