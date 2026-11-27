"""Spreadsheets: xlsx -> csv (one file per sheet) and csv -> xlsx."""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
from pathlib import Path

from ..paths import unique_path
from ..registry import Options, converter


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat()
    if isinstance(v, (dt.date, dt.time)):
        return v.isoformat()
    return str(v)


@converter(["xlsx"], ["csv"], lane="cpu")
def xlsx_to_csv(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    import openpyxl

    wb = openpyxl.load_workbook(srcs[0], read_only=True, data_only=True)  # values as Excel last showed them
    try:
        for i, ws in enumerate(wb.worksheets):
            safe = re.sub(r'[<>:"/\\|?*]', "_", ws.title)
            path = dst if i == 0 else unique_path(dst.with_name(f"{dst.stem} - {safe}.csv"), set())
            with path.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                for row in ws.iter_rows(values_only=True):
                    w.writerow([_cell(v) for v in row])
    finally:
        wb.close()
    return []


@converter(["csv"], ["xlsx"], lane="cpu")
def csv_to_xlsx(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    import openpyxl

    raw = srcs[0].read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    wb = openpyxl.Workbook()
    ws = wb.active
    for r, row in enumerate(csv.reader(io.StringIO(text, newline="")), start=1):
        for c, value in enumerate(row, start=1):
            cell = ws.cell(r, c, value)  # kept as text: no guessing that would drop leading zeros like "007"
            cell.data_type = "s"  # and "=..." stays text, never a live formula
    wb.save(dst)
    return []
