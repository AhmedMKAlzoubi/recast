from pathlib import Path

import pytest

from convertr.converters.verify import check_table, tokens

FIX = Path(__file__).parent / "fixtures"


def test_ok_table():
    assert check_table([["7", "VDD"], ["8", "GND"]], "Pin 7 VDD supply 8 GND ground")[0] == "ok"


def test_altered_value_flagged():
    status, reasons = check_table([["7", "VDD"], ["8", "3.6"]], "Pin 7 VDD supply 8 3.3 volts")
    assert status == "suspect" and "'3.6' not found on page" in reasons


def test_duplicated_value_flagged():
    assert check_table([["7"], ["7"]], "the pin 7 is VDD here")[0] == "suspect"


def test_shifted_rows_flagged():
    status, reasons = check_table([["GPIO2"], ["GPIO1"]], "GPIO1 first pin GPIO2 second pin")
    assert status == "suspect" and any("out of order" in r for r in reasons)


def test_unicode_minus_equivalent():
    assert check_table([["-0.3"]], "Input voltage VIN −0.3 V")[0] == "ok"


def test_micro_sign_equivalent():
    assert tokens("1.5 µA") == tokens("1.5 μA") == tokens("1.5 uA")


def test_scanned_page_unverified():
    assert check_table([["7"]], "   ") == ("unverified", ("no text layer",))


def test_words_without_digits_are_not_checked():
    assert check_table([["General-purpose I/O"]], "Some other words entirely, long enough")[0] == "ok"


@pytest.mark.slow
def test_no_false_alarms_on_synthetic():
    from convertr.converters.pdf_md import convert_document
    from convertr.converters.verify import verify_tables

    pdf = FIX / "synthetic_datasheet.pdf"
    checks = verify_tables(convert_document(pdf, False), pdf)
    assert len(checks) == 3 and [c.status for c in checks] == ["ok", "ok", "ok"], checks


@pytest.mark.slow
def test_warning_line_rendered(tmp_path):
    from convertr.converters.pdf_md import convert_document, render_markdown
    from convertr.converters.verify import verify_tables
    from convertr.registry import Options

    pdf = FIX / "synthetic_datasheet.pdf"
    doc = convert_document(pdf, False)
    table = doc.tables[0]
    cell = next(c for c in table.data.table_cells if c.text.strip() == "13")
    cell.text = "31"  # corrupt one pin number
    flagged = {c.ref: c.page for c in verify_tables(doc, pdf) if c.status == "suspect"}
    assert flagged == {table.self_ref: 2}
    md = render_markdown(doc, Options(verify_tables=True), flagged, None)
    warn = "> ⚠ convertr: this table may be wrong — check page 2"
    assert md.count(warn) == 1 and md.index(warn) < md.index("| SDA")


@pytest.mark.slow
def test_to_markdown_with_verify_is_clean_on_synthetic(tmp_path):
    from convertr.converters.pdf_md import to_markdown
    from convertr.registry import Options

    warnings = to_markdown((FIX / "synthetic_datasheet.pdf",), tmp_path / "ds.md", Options(verify_tables=True))
    assert warnings == [] and "convertr: this table may be wrong" not in (tmp_path / "ds.md").read_text("utf-8")


@pytest.mark.slow
def test_to_markdown_reports_suspect_tables(tmp_path, monkeypatch):
    from convertr.converters import pdf_md, verify
    from convertr.registry import Options

    real = verify.verify_tables
    monkeypatch.setattr(verify, "verify_tables", lambda doc, pdf: [
        verify.TableCheck(c.ref, c.page, "suspect" if c.page == 2 else c.status, ()) for c in real(doc, pdf)])
    warnings = pdf_md.to_markdown((FIX / "synthetic_datasheet.pdf",), tmp_path / "ds.md", Options(verify_tables=True))
    assert warnings == ["table on page 2 may be wrong"]
    assert "> ⚠ convertr: this table may be wrong — check page 2" in (tmp_path / "ds.md").read_text("utf-8")
