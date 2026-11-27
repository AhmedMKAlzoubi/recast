# convertr — design

Date: 2026-11-27 · Status: approved by owner 2026-11-27
Name `convertr` is a placeholder (builder's call, rename freely).

## Why

The owner designs PCBs and works through datasheets with Claude. Uploading 100+ page
PDFs and Word files kept hitting the per-chat upload limit and burned tokens, forcing
jumps between chats. Converting datasheets to Markdown first fixes both: one compact
text file instead of a heavy PDF. Today this is done with Perplexity Comet, whose
student subscription ends in a couple of months, and a new PCB project is starting now.

ConvertX (the obvious open-source option) was rejected because it needs Docker and a
server setup. The owner wants their own tool, tuned to their needs, that installs
without Docker. It will live in a public GitHub repo; others are welcome to use it,
but it is built for the owner first.

## Priorities (owner's order)

1. **Accuracy** of the conversion (above all: datasheet tables must survive intact —
   pinouts, electrical characteristics, register maps).
2. Speed.
3. RAM use.
4. Everything else (install size, looks, etc.).

## Goals

- Convert single files **and** huge folders in one go.
- Core flows the owner uses most:
  - **PDF → Markdown** (datasheets, for feeding to AI) — the #1 flow.
  - **Word ↔ PDF**.
- Then everything else that can sensibly convert: documents, images, video, audio,
  archives, and image → PDF / Word (image placed directly inside the page).
- Install with no Docker; heavy external tools are fetched automatically on first use.

## Non-goals

- Not a server / web service, no multi-user, no accounts.
- No cloud APIs. Everything runs locally.
- No editing of documents (no merge, split, compress, sign) — conversion only.
- No mobile app.
- macOS/Linux are not targeted for v1 (Windows-first); code should avoid needless
  Windows-only calls so a later port is possible.

## Anti-goals (would be a failure even if it "works")

- Markdown from a datasheet where tables are scrambled, columns merged, or values
  shifted between rows. A wrong pin number is worse than no conversion.
- Silently overwriting or deleting the owner's original files.
- One bad file stopping a 2,000-file folder run.
- Needing Docker, WSL, or a manual multi-step setup to get started.

## Constraints

- Owner's machine: Windows 11, RTX 4070 Laptop GPU (8 GB VRAM, CUDA driver present),
  Python 3.14 system-wide, `uv` and `winget` installed. No Rust, Pandoc, LibreOffice,
  FFmpeg or ImageMagick installed.
- Owner has Microsoft Word installed and uses it today for Word ↔ PDF.
- Public repo: every bundled/auto-downloaded component must have a license that allows
  redistribution in an open-source project. (This is why Marker and pymupdf4llm were
  ruled out as defaults — see Approaches.)

## Approaches considered

**Language / architecture**

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | **Python app**: Docling for PDF→MD, Pillow for images, Word/LibreOffice for office docs, FFmpeg for media, Pandoc for other docs | One language. Best PDF→MD engine is Python-native. Startup ~1–2 s, UI baseline RAM ~100 MB. Heavy work is in native engines anyway | **Chosen** |
| B | Rust (Tauri) window + Python helper for Docling | Faster start, lighter window. Datasheet conversion no faster (still Python). Two languages, harder install for repo users | Rejected |
| C | Pure Rust | Fastest/lightest, but no Rust library converts datasheet tables accurately — fails priority #1 | Rejected |

Owner originally asked whether Rust would be better for speed. Answer given: speed
is dominated by the conversion engines (Docling, FFmpeg, Word), not the app code,
so Rust buys little here. Owner accepted A.

**PDF → Markdown engine**

| Engine | Notes | Verdict |
|---|---|---|
| **Docling** (IBM, MIT) | Best table structure on CPU in published benchmarks (TEDS ~0.93), ~0.5 s/page CPU, faster on GPU. ~1 GB RAM while converting, ~1–2 GB install | **Chosen by owner** |
| Marker (Datalab) | Very accurate on GPU. Code Apache-2.0 but model weights under modified OpenRAIL-M with a no-competing-product clause and share-alike on output — grey area for a public converter app | Rejected |
| pymupdf4llm | Fastest (~0.2 s/page), light, weaker tables, AGPL | Rejected |

## Decided by the owner

- Python app (approach A).
- Docling for PDF → Markdown.
- Usage: both single files and huge folders.
- Public GitHub repo, personal use first.
- Order of priorities above.
- **Table accuracy:** Docling output is used as-is by default. An optional
  "Verify tables" setting (off by default) runs the table check described below.
- **v1 is the full app with the window** — no CLI-first release. No deadline pressure
  from the current PCB project; the owner will cover that with temporary tools.
- Wants an all-in-one tool covering documents, images, video and "any type of files
  or folders that can change format and still work as intended".

## Design (builder's proposals — owner may correct)

### Shape

One Python package: a conversion core plus a **desktop window** — drag files/folders
onto it, pick target format, press Convert, watch progress. No CLI in v1 (owner
prefers the GUI); the core stays UI-free so tests call it directly and a CLI can be
added later if wanted.

**Build order (builder's call):** conversion core and engines first (tested without
UI) → window mockup for owner approval → window. All converters in the table below
are in v1.

Core = a **conversion table**: `(source extension, target extension) → converter
function`. The UI offers only targets that the table supports for the dropped files.
For mixed drops, the UI groups by type and lets the user pick a target per group.

### Converters

| Source → Target | Engine |
|---|---|
| PDF → MD | Docling (tables in accurate mode, OCR only on pages with no text layer, GPU if available) |
| DOCX / PPTX / HTML / images → MD | Docling (it reads these too; images via OCR) |
| DOCX ↔ PDF, DOC/RTF/ODT → DOCX/PDF, PPTX/XLSX → PDF | Microsoft Office via COM if installed (best fidelity); else LibreOffice headless |
| PDF → DOCX | Word via COM ("PDF reflow") if installed; else LibreOffice |
| MD ↔ DOCX / HTML / EPUB / ODT, etc. | Pandoc |
| MD → PDF | Pandoc → DOCX → Word/LibreOffice → PDF (avoids needing a LaTeX install) |
| Image ↔ image (JPG, PNG, WEBP, BMP, TIFF, GIF, ICO, AVIF, HEIC read) | Pillow (+ pillow-heif for HEIC) |
| Image(s) → PDF | Pillow / img2pdf — one image per page, page sized to image; folder of images can become one multi-page PDF |
| Image(s) → DOCX | python-docx — image inserted full-width, one per page |
| Video ↔ video (MP4, MKV, WEBM, AVI, MOV), video → GIF, video → audio | FFmpeg (NVENC hardware encoding when target codec supports it) |
| Audio ↔ audio (MP3, WAV, FLAC, OGG, M4A/AAC, OPUS) | FFmpeg |
| Archive ↔ archive (ZIP, TAR, TAR.GZ, TAR.XZ) | Python stdlib (zipfile/tarfile) |
| XLSX ↔ CSV | openpyxl / csv stdlib (one CSV per sheet) |

### Datasheet Markdown specifics (the #1 flow)

- Tables exported as Markdown pipe tables. Where a table has merged cells that pipe
  tables cannot express, fall back to an HTML `<table>` inside the Markdown rather than
  flattening it wrong (accuracy over prettiness).
- Images/diagrams: **default = a short placeholder line** (`[figure: <caption>]`) so the
  Markdown stays small for AI. Option: "save images" writes them to a sibling
  `<name>_images/` folder and links them.
- Page markers (`<!-- page 12 -->`) inserted so the owner can tell Claude "see page 12".
- Header/footer repetition (document number, copyright line on every page) stripped.
- **Verify tables (optional, off by default):** for each table, every number and
  identifier in its cells is checked against the PDF's own text layer on that page
  (cell text present, and row order consistent with the PDF's reading order). A table
  that fails gets a visible line above it in the Markdown
  (`> ⚠ convertr: this table may be wrong — check page 14`) and is listed in the
  end-of-run summary and log. Tables are never dropped or rewritten. Scanned pages
  (no text layer) are marked "unverified". Should add well under a second per page.

### Batches and speed

- Docling: one worker, model loaded once per run, files processed in sequence on the
  GPU (fits 8 GB). Falls back to CPU automatically if CUDA is unavailable.
- Pillow / archive / CSV jobs: process pool sized to CPU cores.
- FFmpeg: at most 2 concurrent jobs (FFmpeg already multithreads).
- Word/LibreOffice: one instance, sequential (COM is not thread-safe).
- One failing file never stops the run; failures listed at the end with reason, and
  written to a `convertr-log.txt` in the output folder.
- Cancel button stops after the current file.

### Output location and safety

- Single file → written next to the original, same name, new extension.
- Folder → written to a sibling folder `<folder>_converted/` mirroring the sub-folder
  structure; files that have no conversion for the chosen target are skipped (not copied).
- Never overwrite: if the target exists, append ` (1)`, ` (2)`, …
- Originals are never modified or deleted.

### External tools

- FFmpeg and Pandoc: downloaded on first use as portable zips into the app's data folder
  (`%LOCALAPPDATA%\convertr\bin`), with checksum verification. User is told what is being
  downloaded and its size before it happens.
- LibreOffice: only needed when Office is absent; app offers to install via
  `winget install TheDocumentFoundation.LibreOffice` (asks first).
- Docling models: downloaded by Docling on first PDF→MD run (~few hundred MB).

### Install

- `uv tool install git+https://github.com/<owner>/convertr` — uv fetches its own
  Python 3.12 (Docling/PyTorch wheels are safest there; system Python 3.14 untouched).
- GPU: documented extra (`convertr[gpu]`) pulling the CUDA build of PyTorch.
- **Builder's call:** v1 ships a one-line `install.ps1` (installs uv if missing, detects
  an NVIDIA GPU and picks the `[gpu]` extra automatically, then runs the uv install).
  No packaged .exe/installer in v1 — bundling PyTorch makes a multi-GB build. Revisit
  only if repo users ask.
- Start Menu shortcut for the window created on first run (optional, asks).

### Visual design

Not designed yet. The owner prefers to see a mockup before any UI is built and leans
toward calm, elegant palettes (e.g. paper white + rose gold, or black + silver).
**The builder must produce a mockup for owner approval before building the window.**
Toolkit proposal: PySide6 (Qt) — native drag-and-drop, fully styleable.

### Testing

- Small fixture set committed in `tests/fixtures/` (a DOCX with an image and a table,
  a few images, a 2 s video clip).
- **Builder's call — datasheet fixtures:** manufacturer datasheets are copyrighted, so
  the public repo gets a **synthetic datasheet** the builder generates (multi-column
  layout, pin table, electrical-characteristics table with merged cells, register map,
  repeated header/footer) plus its answer key. The owner's real datasheets go in a
  git-ignored `tests/private/` folder; the same accuracy test runs on them when present.
  The owner will drop 2–3 real datasheets from the current PCB project there.
- PDF→MD accuracy check: compare table cell values against a hand-written answer key
  for the fixture datasheet.
- Round-trip smoke tests for each row of the conversion table.

## Left to the builder

- Project layout, module names, exact library versions.
- Exact UI layout (after mockup approval).
- Default video/audio quality settings (sensible: same resolution, CRF ~23 H.264/H.265,
  AAC 192k / MP3 V2).
- How the conversion table is expressed in code.
