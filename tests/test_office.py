import time

import pytest

from convertr.registry import Options, route
from convertr.tools import office_backend

pytestmark = pytest.mark.skipif(office_backend() is None, reason="no Office or LibreOffice")

PHRASE = "Pin 7 VDD 3.3 V"


def make_docx(path):
    import docx

    d = docx.Document()
    d.add_heading("Pinout", 1)
    d.add_paragraph(PHRASE)
    d.save(path)
    return path


def pdf_text(path):
    import pypdfium2 as pdfium

    return "".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(path))


@pytest.fixture(scope="module")
def office():
    from convertr.converters import office

    yield office
    office.close_apps()


def test_routes_registered(office):
    r = route("docx", "pdf")
    assert r.fn is office.office_convert and r.lane == "office" and r.needs == ("office",)
    assert route("pdf", "docx") and route("pptx", "pdf") and route("xlsx", "pdf") and route("rtf", "docx")


def test_docx_to_pdf_text_survives(tmp_path, office):
    office.office_convert((make_docx(tmp_path / "a.docx"),), tmp_path / "a.pdf", Options())
    assert PHRASE in pdf_text(tmp_path / "a.pdf")


def test_pdf_to_docx_round_trip(tmp_path, office):
    import docx

    office.office_convert((make_docx(tmp_path / "a.docx"),), tmp_path / "a.pdf", Options())
    office.office_convert((tmp_path / "a.pdf",), tmp_path / "b.docx", Options())
    assert PHRASE in "\n".join(p.text for p in docx.Document(tmp_path / "b.docx").paragraphs)


def test_arabic_filename(tmp_path, office):
    src = make_docx(tmp_path / "تقرير المشروع 1.docx")
    office.office_convert((src,), tmp_path / "تقرير المشروع 1.pdf", Options())
    assert (tmp_path / "تقرير المشروع 1.pdf").stat().st_size > 0


def test_xlsx_to_pdf(tmp_path, office, monkeypatch):
    import openpyxl

    monkeypatch.setattr(office, "TIMEOUT_S", 45)
    wb = openpyxl.Workbook()
    wb.active.append(["Pin", "VDD"])
    wb.save(tmp_path / "s.xlsx")
    try:
        office.office_convert((tmp_path / "s.xlsx",), tmp_path / "s.pdf", Options())
    except TimeoutError as e:
        assert "default printer" in str(e)
        pytest.skip(f"Excel stalled on this machine: {e}")
    assert "VDD" in pdf_text(tmp_path / "s.pdf")


def test_stalled_office_call_is_stopped(tmp_path, office, monkeypatch):
    src = make_docx(tmp_path / "a.docx")
    office.office_convert((src,), tmp_path / "warm.pdf", Options())  # Word already running
    pid = office._local.apps["Word.Application"][1]
    monkeypatch.setattr(office, "TIMEOUT_S", 0.01)
    t = time.monotonic()
    with pytest.raises(TimeoutError, match="did not finish"):
        office.office_convert((src,), tmp_path / "a.pdf", Options())
    assert time.monotonic() - t < 30
    assert pid not in office._pids("WINWORD.EXE") and "Word.Application" not in office._local.apps


def test_corrupt_docx_fails_fast(tmp_path, office):
    (tmp_path / "bad.docx").write_bytes(b"PK\x03\x04 not really a docx")
    t = time.monotonic()
    with pytest.raises(Exception):
        office.office_convert((tmp_path / "bad.docx",), tmp_path / "bad.pdf", Options())
    assert time.monotonic() - t < 60


@pytest.mark.skipif(office_backend() != "msoffice", reason="needs Word")
def test_password_protected_fails_fast(tmp_path, office):
    import win32com.client

    src = make_docx(tmp_path / "p.docx")
    w = win32com.client.DispatchEx("Word.Application")
    try:
        d = w.Documents.Open(str(src))
        d.Password = "x"
        d.SaveAs2(str(tmp_path / "protected.docx"), FileFormat=16)
        d.Close(0)
    finally:
        w.Quit()
    t = time.monotonic()
    with pytest.raises(Exception):
        office.office_convert((tmp_path / "protected.docx",), tmp_path / "protected.pdf", Options())
    assert time.monotonic() - t < 60
