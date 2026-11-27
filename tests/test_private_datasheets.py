"""Accuracy run on the owner's real datasheets in tests/private/ (git-ignored).

Drop PDFs there; optionally add <name>.answers.json in the synthetic answers format.
Run: uv run pytest tests/test_private_datasheets.py -m slow -s
"""
import json
from pathlib import Path

import pytest

from convertr.registry import Options

from .test_pdf_md import assert_rows_present

PRIVATE = Path(__file__).parent / "private"
PDFS = sorted(PRIVATE.glob("*.pdf")) if PRIVATE.exists() else []


@pytest.mark.slow
@pytest.mark.skipif(not PDFS, reason="no private datasheets")
@pytest.mark.parametrize("pdf", PDFS, ids=[p.name for p in PDFS])
def test_private_datasheet(pdf):
    from convertr.converters.pdf_md import to_markdown

    out = PRIVATE / "out" / f"{pdf.stem}.md"
    out.parent.mkdir(exist_ok=True)
    warnings = to_markdown((pdf,), out, Options(verify_tables=True))
    print(f"\n{pdf.name}: {len(warnings)} warnings", *warnings, sep="\n  ")
    answers = pdf.with_suffix(".answers.json")
    if answers.exists():
        md = out.read_text("utf-8")
        for t in json.loads(answers.read_text("utf-8"))["tables"]:
            assert_rows_present(md, t["rows"])
