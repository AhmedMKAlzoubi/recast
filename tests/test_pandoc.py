import pytest

from recast.registry import Options, route
from recast.tools import find_tool, office_backend

pytestmark = pytest.mark.skipif(find_tool("pandoc") is None, reason="pandoc not available")


def make_docx(path, with_image=False):
    import docx
    from PIL import Image

    d = docx.Document()
    d.add_heading("Pinout", 1)
    t = d.add_table(rows=2, cols=2)
    for r, row in enumerate([("Pin", "Name"), ("7", "VDD")]):
        for c, text in enumerate(row):
            t.cell(r, c).text = text
    if with_image:
        Image.new("RGB", (40, 20), "red").save(path.parent / "img.png")
        pic = d.add_picture(str(path.parent / "img.png"))
        d.inline_shapes[0]._inline.docPr.set("descr", "Block diagram")
    d.save(path)
    return path


@pytest.fixture(scope="module")
def pandoc():
    from recast.converters import pandoc

    return pandoc


def test_routes_registered(pandoc):
    r = route("md", "docx")
    assert r.fn is pandoc.pandoc_convert and r.lane == "pandoc" and r.needs == ("pandoc",)
    assert route("docx", "md").fn is pandoc.pandoc_convert and route("html", "md")
    m = route("md", "pdf")
    assert m.fn is pandoc.md_to_pdf and m.lane == "office" and m.needs == ("pandoc", "office")


def test_docx_to_md_table_and_heading(tmp_path, pandoc):
    pandoc.pandoc_convert((make_docx(tmp_path / "a.docx"),), tmp_path / "a.md", Options())
    md = (tmp_path / "a.md").read_text("utf-8")
    assert "# Pinout" in md and "| 7" in md and "VDD" in md


def test_docx_image_placeholder(tmp_path, pandoc):
    pandoc.pandoc_convert((make_docx(tmp_path / "a.docx", True),), tmp_path / "a.md", Options())
    md = (tmp_path / "a.md").read_text("utf-8")
    assert "[figure: Block diagram]" in md and "media/" not in md


def test_docx_save_images(tmp_path, pandoc):
    pandoc.pandoc_convert((make_docx(tmp_path / "a.docx", True),), tmp_path / "a.md", Options(save_images=True))
    folder = tmp_path / "a"  # one folder: the Markdown and its images travel together
    md = (folder / "a.md").read_text("utf-8")
    assert not (tmp_path / "a.md").exists() and any((folder / "images").rglob("*.png"))
    assert "images/media/" in md and "a_images" not in md  # pandoc may write <img src=...> to keep the size


def test_md_to_docx_arabic(tmp_path, pandoc):
    import docx

    (tmp_path / "n.md").write_text("# عنوان\n\nمرحبا بالعالم\n", encoding="utf-8")
    pandoc.pandoc_convert((tmp_path / "n.md",), tmp_path / "n.docx", Options())
    assert "مرحبا بالعالم" in "\n".join(p.text for p in docx.Document(tmp_path / "n.docx").paragraphs)


@pytest.mark.skipif(office_backend() is None, reason="no Office or LibreOffice")
def test_md_to_pdf(tmp_path, pandoc):
    import pypdfium2 as pdfium

    (tmp_path / "n.md").write_text("# Pinout Heading\n\nText\n", encoding="utf-8")
    pandoc.md_to_pdf((tmp_path / "n.md",), tmp_path / "n.pdf", Options())
    text = "".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(tmp_path / "n.pdf"))
    assert "Pinout Heading" in text


def test_md_to_rtf_is_a_complete_document(tmp_path, pandoc):
    (tmp_path / "n.md").write_text("# Title\n\nBody\n", encoding="utf-8")
    pandoc.pandoc_convert((tmp_path / "n.md",), tmp_path / "n.rtf", Options())
    assert (tmp_path / "n.rtf").read_text("utf-8", errors="replace").startswith("{\\rtf1")
