import json
import re
from pathlib import Path

import pytest

from recast.registry import Options, route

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
    from recast.converters import pdf_md

    for src in ["pdf", "pptx", "png", "jpg", "tiff", "bmp", "webp"]:
        r = route(src, "md")
        assert r.fn is pdf_md.to_markdown and r.lane == "docling" and r.needs == ()


@pytest.fixture(scope="module")
def md(tmp_path_factory):
    from recast.converters.pdf_md import to_markdown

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
    from recast.converters.pdf_md import to_markdown

    out = tmp_path / "XC-42 data sheet.md"  # spaces in the name, like most real datasheets
    to_markdown((FIX / "synthetic_datasheet.pdf",), out, Options(save_images=True))
    folder = tmp_path / "XC-42 data sheet"  # one folder: the Markdown and its images travel together
    assert not out.exists() and (folder / "images" / "fig-1.png").exists()
    md = (folder / "XC-42 data sheet.md").read_text("utf-8")
    assert f"![{ANSWERS['figure_caption']}](<images/fig-1.png>)" in md


@pytest.mark.slow
def test_page_progress_reported(tmp_path):
    from recast.converters.pdf_md import to_markdown
    from recast.registry import set_progress_hook

    seen = []
    set_progress_hook(lambda d, t: seen.append((d, t)))
    try:
        to_markdown((FIX / "synthetic_datasheet.pdf",), tmp_path / "ds.md", Options())
    finally:
        set_progress_hook(None)
    assert seen and seen[-1] == (4, 4) and [d for d, _ in seen] == sorted(d for d, _ in seen)


def small_doc():
    """A hand-built Docling document: datasheet-style text, a captioned diagram and a page-corner logo."""
    from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem, Size

    def prov(l, t, r, b):
        return ProvenanceItem(page_no=1, bbox=BoundingBox(l=l, t=t, r=r, b=b), charspan=(0, 0))

    doc = DoclingDocument(name="t")
    doc.add_page(page_no=1, size=Size(width=595, height=842))
    doc.add_text(label=DocItemLabel.TEXT, prov=prov(50, 100, 500, 120),
                 text="Hold PDR_ON high. SWD & JTAG. VDD < 3.6 V. Up to 3 I 2 C and 2 I 2 S interfaces.")
    doc.add_picture(prov=prov(520, 30, 550, 46))  # 30 x 16 pt logo, no caption
    cap = doc.add_text(label=DocItemLabel.CAPTION, text="Figure 5. Block diagram", prov=prov(50, 610, 300, 625))
    doc.add_picture(prov=prov(50, 200, 500, 600), caption=cap)
    return doc


def test_identifiers_and_symbols_stay_plain():
    from recast.converters.pdf_md import render_markdown

    md = render_markdown(small_doc(), Options(), {}, None)
    assert "PDR_ON" in md and r"\_" not in md
    assert "SWD & JTAG" in md and "VDD < 3.6 V" in md and "&amp;" not in md and "&lt;" not in md
    assert "3 I2C" in md and "2 I2S" in md and "I 2 C" not in md


def test_page_decorations_are_dropped():
    from recast.converters.pdf_md import render_markdown

    md = render_markdown(small_doc(), Options(), {}, None)
    assert md.count("[figure") == 1 and "[figure: Figure 5. Block diagram]" in md


def datasheet_doc():
    """Three pages with what real datasheets leave behind: a stray mark in the same corner of every page,
    numbered section headings, and a table of contents with dot leaders."""
    from docling_core.types.doc import (
        BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem, Size, TableCell, TableData,
    )

    def prov(page, l, t, r, b):
        return ProvenanceItem(page_no=page, bbox=BoundingBox(l=l, t=t, r=r, b=b), charspan=(0, 0))

    doc = DoclingDocument(name="t")
    for n in (1, 2, 3):
        doc.add_page(page_no=n, size=Size(width=595, height=842))
    cells = [TableCell(text=t, start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=c,
                       end_col_offset_idx=c + 1) for c, t in enumerate(
                 ["3.9 FSMC . . . . . . . . . . . . . .", ". . . . . . . 21", "Notes....7"])]
    doc.add_table(data=TableData(num_rows=1, num_cols=3, table_cells=cells), prov=prov(1, 50, 300, 500, 320))
    doc.add_heading("3 Functional overview", prov=prov(1, 50, 100, 300, 115))
    doc.add_heading("3.9.1 LCD parallel interface", prov=prov(2, 50, 100, 300, 115))
    doc.add_heading("Features", prov=prov(2, 50, 400, 300, 415))
    for n in (1, 2, 3):
        doc.add_text(label=DocItemLabel.TEXT, text="191", prov=prov(n, 551, 762, 553, 767))
        doc.add_text(label=DocItemLabel.TEXT, text="GI", prov=prov(n, 60 + n, 790, 90, 800))  # OCR of the logo
        doc.add_text(label=DocItemLabel.TEXT, text=f"Supply current 191 mA on page {n}.", prov=prov(n, 50, 600, 500, 615))
    doc.add_text(label=DocItemLabel.TEXT, text="191", prov=prov(2, 300, 500, 320, 510))  # elsewhere: content
    return doc


def test_tidy_drops_marks_repeated_in_the_same_spot():
    from recast.converters.pdf_md import render_markdown, tidy

    doc = datasheet_doc()
    tidy(doc)
    md = render_markdown(doc, Options(), {}, None)
    assert "GI" not in md and md.count("191") == 4  # 3 sentences + the one not in the corner


def test_tidy_sets_heading_levels_from_section_numbers():
    from recast.converters.pdf_md import render_markdown, tidy

    doc = datasheet_doc()
    tidy(doc)
    md = render_markdown(doc, Options(), {}, None)
    assert "\n## 3 Functional overview" in md and "\n#### 3.9.1 LCD parallel interface" in md
    assert "\n## Features" in md


def test_tidy_removes_dot_leaders_and_tables_are_compact():
    from recast.converters.pdf_md import render_markdown, tidy

    doc = datasheet_doc()
    tidy(doc)
    md = render_markdown(doc, Options(), {}, None)
    assert "| 3.9 FSMC | 21 | Notes....7 |" in md and ". . ." not in md
    assert "|---|---|---|" in md.replace(" ", "") and "  " not in md


def test_clean_docx_route():
    from recast.converters import pdf_md

    r = route("pdf", "docx-clean")
    assert r.fn is pdf_md.to_clean_docx and r.out == "docx" and r.lane == "docling" and r.needs == ("pandoc",)


@pytest.mark.slow
def test_clean_docx_from_synthetic_datasheet(tmp_path):
    import zipfile

    import docx

    from recast.converters.pdf_md import to_clean_docx

    out = tmp_path / "ds.docx"
    to_clean_docx((FIX / "synthetic_datasheet.pdf",), out, Options())
    d = docx.Document(out)
    cells = [[same(c.text.strip()) for c in row.cells] for t in d.tables for row in t.rows]
    for row in TABLES["pins"]["rows"] + TABLES["registers"]["rows"]:
        assert [same(c) for c in row] in cells, row  # real Word tables, every value in place
    xml = zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")
    assert "w:gridSpan" in xml or "w:vMerge" in xml  # merged header cells stay merged
    text = "\n".join(p.text for p in d.paragraphs)
    assert "DS-0042 Rev C" not in text and ANSWERS["header"] not in text  # page header/footer dropped
    assert len(d.inline_shapes) == 1  # the block diagram, inline
    assert "synthetic_datasheet" not in text  # no file name injected as a title


@pytest.mark.slow
def test_clean_docx_marks_suspect_tables(tmp_path, monkeypatch):
    import docx

    from recast.converters import pdf_md, verify

    real = verify.verify_tables
    monkeypatch.setattr(verify, "verify_tables", lambda doc, pdf: [
        verify.TableCheck(c.ref, c.page, "suspect" if c.page == 2 else c.status, ()) for c in real(doc, pdf)])
    warnings = pdf_md.to_clean_docx((FIX / "synthetic_datasheet.pdf",), tmp_path / "ds.docx", Options(verify_tables=True))
    assert warnings == ["table on page 2 may be wrong"]
    text = "\n".join(p.text for p in docx.Document(tmp_path / "ds.docx").paragraphs)
    assert "⚠ Recast: this table may be wrong — check page 2" in text


@pytest.mark.slow
def test_clean_docx_tables_have_borders_and_figures_keep_their_size(tmp_path):
    import zipfile

    import docx
    from docx.shared import Mm

    from recast.converters.pdf_md import to_clean_docx

    out = tmp_path / "ds.docx"
    to_clean_docx((FIX / "synthetic_datasheet.pdf",), out, Options())
    z = zipfile.ZipFile(out)
    styles, body = z.read("word/styles.xml").decode("utf-8"), z.read("word/document.xml").decode("utf-8")
    style_id = re.search(r'<w:tblStyle w:val="([^"]+)"', body).group(1)
    table_style = styles[styles.index(f'w:styleId="{style_id}"'):]
    assert "<w:tblBorders>" in table_style[: table_style.index("</w:style>")]  # grid lines on every table
    width = docx.Document(out).inline_shapes[0].width  # the block diagram is 150 mm wide in the PDF
    assert abs(width - Mm(150)) < Mm(15)


def test_page_range_past_the_end_fails_clearly(tmp_path):
    from recast.converters.pdf_md import to_markdown

    with pytest.raises(ValueError, match="this PDF has 4 pages"):
        to_markdown((FIX / "synthetic_datasheet.pdf",), tmp_path / "ds.md", Options(pages=(300, 400)))


def test_estimate_pdf_tokens():
    from recast.converters.pdf_md import estimate_pdf_tokens

    assert 100 < estimate_pdf_tokens(FIX / "synthetic_datasheet.pdf") < 20_000


@pytest.mark.slow
def test_page_range_keeps_original_page_numbers(tmp_path):
    from recast.converters.pdf_md import to_markdown

    to_markdown((FIX / "synthetic_datasheet.pdf",), tmp_path / "ds.md", Options(pages=(2, 3)))
    assert re.findall(r"<!-- page (\d+) -->", (tmp_path / "ds.md").read_text("utf-8")) == ["2", "3"]


@pytest.mark.slow
def test_split_writes_parts_instead_of_one_file(tmp_path):
    from recast.converters.pdf_md import to_markdown

    to_markdown((FIX / "synthetic_datasheet.pdf",), tmp_path / "ds.md", Options(split_tokens=200))
    names = sorted(p.name for p in tmp_path.iterdir())
    assert not (tmp_path / "ds.md").exists() and len(names) >= 2 and all("(part " in n for n in names)
