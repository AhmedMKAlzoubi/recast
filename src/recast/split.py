"""Token estimates, PDF page ranges, and splitting long Markdown into parts that fit an upload limit."""
from __future__ import annotations

import re
from pathlib import Path

CHARS_PER_TOKEN = 4  # ponytail: rough English/datasheet average, no tokenizer download; shown with "≈"
HEADING_ZONE = 0.8  # past this share of a part's budget, cut early at a page that starts with a heading
_MARKER = re.compile(r"^<!-- page \d+ -->$", re.M)


def markdown_files(paths) -> list[Path]:
    """The Markdown among a job's outputs, including inside an output folder (Markdown saved with its images)."""
    found: list[Path] = []
    for p in paths:
        if p.is_dir():
            found += sorted(p.rglob("*.md"))
        elif p.suffix.lower() == ".md" and p.is_file():
            found.append(p)
    return found


def estimate_tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


def parse_pages(text: str) -> tuple[int, int] | None:
    """'40-60' -> (40, 60); '7' -> (7, 7); 'all' or blank -> None. Anything else raises ValueError."""
    text = text.strip().lower().replace("–", "-").replace("—", "-")
    if text in ("", "all"):
        return None
    m = re.fullmatch(r"(\d+)\s*(?:-\s*(\d+))?", text)
    if not m:
        raise ValueError(f"pages: '{text}' is not like 40-60")
    first, last = int(m.group(1)), int(m.group(2) or m.group(1))
    if first < 1 or last < first:
        raise ValueError(f"pages: '{text}' is not a range from low to high, starting at 1")
    return first, last


def _pages(md: str) -> list[str]:
    starts = [m.start() for m in _MARKER.finditer(md)]
    if not starts:
        return [md]
    bounds = ([0] if starts[0] else []) + starts + [len(md)]
    return [md[a:b] for a, b in zip(bounds, bounds[1:]) if b > a]


def _opens_with_heading(page: str) -> bool:
    body = _MARKER.sub("", page, count=1).lstrip()
    return body.startswith("#")


def split_markdown(md: str, budget_tokens: int) -> list[str]:
    """Parts under the budget, cut only before a page marker and never inside an open HTML table.

    A page alone over the budget becomes its own part."""
    parts, cur, depth = [], "", 0
    for page in _pages(md):
        size, cur_size = estimate_tokens(page), estimate_tokens(cur)
        safe = depth == 0  # the previous page closed every table it opened
        over = cur_size + size > budget_tokens
        early = cur_size >= budget_tokens * HEADING_ZONE and _opens_with_heading(page)
        if cur and safe and (over or early):
            parts.append(cur)
            cur = ""
        cur += page
        depth += page.count("<table") - page.count("</table>")
    if cur:
        parts.append(cur)
    return parts


def write_parts(dst: Path, parts: list[str]) -> list[Path]:
    """`name (part 1 of 3).md` next to `dst`, never overwriting: a taken name gets ' (1)'."""
    from .paths import unique_path

    out = []
    for i, text in enumerate(parts, 1):
        p = unique_path(dst.with_name(f"{dst.stem} (part {i} of {len(parts)}){dst.suffix}"), set())
        p.write_text(text, encoding="utf-8")
        out.append(p)
    return out
