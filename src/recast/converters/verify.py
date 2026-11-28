"""Optional check: does every value in a Docling table appear on the PDF page, in a plausible row order?"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Literal

_TOKEN = re.compile(r"[A-Za-z_]*\d[\w.\-/+]*|\b[A-Z][A-Z0-9_]{1,}\b")
_SAME = str.maketrans({"−": "-", "–": "-", "—": "-", "µ": "u", "μ": "u", "Ω": "ohm"})


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).translate(_SAME).split())


def tokens(text: str) -> list[str]:
    """Values worth checking: anything containing a digit, and ALL-CAPS identifiers like VDD or SDA."""
    return _TOKEN.findall(normalize(text))


@dataclass(frozen=True)
class TableCheck:
    ref: str
    page: int
    status: Literal["ok", "suspect", "unverified"]
    reasons: tuple[str, ...]


def check_table(rows: list[list[str]], page_text: str) -> tuple[str, tuple[str, ...]]:
    if len(page_text.strip()) < 20:
        return "unverified", ("no text layer",)
    page = tokens(page_text)
    have = Counter(page)
    need = Counter(t for row in rows for cell in row for t in tokens(cell))
    reasons = [f"'{tok}' not found on page" for tok, n in need.items() if n > have[tok]]

    # rows must follow the page's reading order, judged by tokens that occur exactly once on both sides
    unique = {t for t, n in need.items() if n == 1 and have[t] == 1}
    where = {t: page.index(t) for t in unique}
    last = -1
    for i, row in enumerate(rows):
        positions = [where[t] for cell in row for t in tokens(cell) if t in where]
        if not positions:
            continue
        pos = min(positions)
        if pos < last:
            reasons.append(f"rows out of order near row {i + 1}")
        last = pos
    return ("suspect" if reasons else "ok"), tuple(reasons)


def page_text(pdf: Path, pages: Iterable[int]) -> str:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf)
    try:
        return "\n".join(doc[p - 1].get_textpage().get_text_range() for p in pages if 0 < p <= len(doc))
    finally:
        doc.close()


def table_rows(table) -> list[list[str]]:
    """One entry per real cell (merged cells once, not repeated across the span)."""
    rows: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for c in table.data.table_cells:
        rows[c.start_row_offset_idx].append((c.start_col_offset_idx, c.text))
    return [[text for _, text in sorted(cells)] for _, cells in sorted(rows.items())]


def verify_tables(doc, pdf: Path) -> list[TableCheck]:
    checks = []
    for t in doc.tables:
        pages = sorted({p.page_no for p in t.prov}) or [1]
        status, reasons = check_table(table_rows(t), page_text(pdf, pages))
        checks.append(TableCheck(t.self_ref, pages[0], status, reasons))
    return checks
