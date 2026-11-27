import datetime as dt

import openpyxl

from convertr.converters.sheets import csv_to_xlsx, xlsx_to_csv
from convertr.registry import Options, route


def make_book(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pins"
    ws.append(["Pin", "Name", "Date"])
    ws.append([7, "مصدر الطاقة", dt.date(2026, 11, 27)])
    wb.create_sheet("Sheet2").append(["a", 1.5])
    wb.save(path)
    return path


def test_routes_registered():
    assert route("xlsx", "csv").fn is xlsx_to_csv and route("csv", "xlsx").fn is csv_to_xlsx


def test_xlsx_two_sheets_to_csv(tmp_path):
    xlsx_to_csv((make_book(tmp_path / "b.xlsx"),), tmp_path / "b.csv", Options())
    first = (tmp_path / "b.csv").read_bytes()
    assert first.startswith(b"\xef\xbb\xbf")
    text = first.decode("utf-8-sig")
    assert "مصدر الطاقة" in text and "2026-11-27" in text
    assert (tmp_path / "b - Sheet2.csv").read_text("utf-8-sig").strip() == "a,1.5"


def test_csv_to_xlsx(tmp_path):
    (tmp_path / "c.csv").write_text("Pin,Name\n7,VDD\n", encoding="utf-8-sig")
    csv_to_xlsx((tmp_path / "c.csv",), tmp_path / "c.xlsx", Options())
    rows = list(openpyxl.load_workbook(tmp_path / "c.xlsx").active.values)
    assert rows == [("Pin", "Name"), ("7", "VDD")]


def test_cp1252_csv_fallback(tmp_path):
    (tmp_path / "w.csv").write_bytes("Temp,±5 °C\n".encode("cp1252"))
    csv_to_xlsx((tmp_path / "w.csv",), tmp_path / "w.xlsx", Options())
    assert list(openpyxl.load_workbook(tmp_path / "w.xlsx").active.values) == [("Temp", "±5 °C")]


def test_csv_formula_like_cells_stay_text(tmp_path):
    (tmp_path / "f.csv").write_text('note\n"=HYPERLINK(""http://x"")"\n', encoding="utf-8")
    csv_to_xlsx((tmp_path / "f.csv",), tmp_path / "f.xlsx", Options())
    cell = openpyxl.load_workbook(tmp_path / "f.xlsx").active["A2"]
    assert cell.data_type == "s" and cell.value.startswith("=HYPERLINK")
