# Recast: new name, petal screen, AI connection and datasheet extras

Date: 2026-11-28. Follows `2026-11-27-convertr-design.md`. Mockup: `docs/design/mockup-v2.html` (screenshot `mockup-v2.png`).

## Why

The app works. The owner wants it to look and feel like a finished product and to be usable by an AI assistant without them in the loop. Their main use is still turning datasheet PDFs into Markdown for Claude, so fewer tokens and the upload limit still drive the extras.

They left the calls to the builder ("I'll leave everything up to you"). Every choice below is the builder's call unless marked as theirs.

## Goals

1. **New name and logo:** "Recast" with a rosette logo, replacing "convertr" everywhere a user sees it.
2. **Petal screen:** a drop circle in the middle; after a drop, petals around it, one per target format. The circle's rim is the progress ring while converting.
3. **AI connection:** an MCP tool that runs locally, so Claude Desktop and Claude Code can convert files and read the results themselves.
4. **Datasheet extras:**
   - an estimated token count;
   - splitting long Markdown into parts under a token budget;
   - PDF page ranges;
   - "Convert with Recast" in File Explorer's right-click menu.

(The progress bar that moves from the first second shipped already: commit 86ec7b3.)

## Non-goals

- No network server and no remote access. The MCP connection is a local helper process over a pipe; no port is opened (the owner asked about this specifically).
- No new conversions in this round.
- No PyPI release. Install stays `install.ps1` from GitHub.

## Anti-goals (a failure even if it works)

- The petal screen hides a choice the old dropdowns gave. Every target stays reachable.
- It looks generated: glow, gradients for decoration, bouncy animation. It keeps the "Drafting table" palette and its calm.
- An AI can make Recast write somewhere the user didn't ask for, or overwrite files. The same rules as the window apply: output next to the source, never overwrite, originals untouched.

## Approaches

### Petal screen

- **A. Custom-painted Qt widget.** One `QWidget` with `QPainterPath` petals, hit testing and keyboard focus. Fits the existing PySide6 Widgets app and theme tokens, and adds no dependency. **Chosen.**
- B. Qt Quick/QML. Easier animation, but it is a second UI technology beside the Widgets app, and theming would be done twice.
- C. QGraphicsView scene. Works, but it is more machinery than one circle and twelve petals need.

### AI connection

- **A. A stdio MCP server in the same package (`recast-mcp`)**, built on the official `mcp` Python SDK. Claude Desktop and Claude Code start it and talk over stdin/stdout; it calls the same registry and runner as the window. **Chosen.**
- B. A command-line tool only. Claude Code could call it from a shell, but Claude Desktop cannot run shell commands, so half the audience is lost.
- C. A local HTTP server. Rejected: it opens a port, which is what the owner doesn't want.

## Design

### 1. Name and logo

- Name **Recast**: a file is cast again in another form. The wordmark is "Recast" in Segoe UI Variable Display, semibold.
- **Logo:**
  - A rosette of six petals around a small circle, drawn in Prussian ink #2D4A77 on paper #F3EFE7.
  - One petal is filled: the chosen format. It mirrors the main screen.
  - The source is one SVG. A multi-size `.ico` (16, 24, 32, 48, 256) is generated from it and used for the window, taskbar and Start Menu shortcut.
  - At 16 and 24 px the petals are filled, not outlined, so the mark stays readable (builder's call).
- **Rename scope:**
  - Python package `convertr` → `recast`.
  - Commands `convertr` → `recast` and new `recast-mcp`.
  - Window title, log file `recast-log.txt`, temp folders `~recast-<token>`, README.
  - QSettings "convertr" → "recast": on first start, the old settings (theme, remembered targets, options, measured pace) are copied over.
  - The installer removes the old `convertr` tool and shortcut.
- **Theirs:** renaming the GitHub repo `AhmedMKAlzoubi/convertr` → `recast`. GitHub redirects the old URL. It is an outward-facing change, so it is asked for at the time, not assumed.

### 2. Petal screen

What the user sees is in the mockup. Behaviour:

- **Empty:**
  - A dashed circle with "Drop files / or folders / Browse…" and faint dashed petal outlines.
  - The whole window accepts drops. During a drag over the window the circle turns accent-soft.
- **After a drop:**
  - One chip per source type above the circle, e.g. "PDF 12 → md". Unconvertible types get a dashed "skipped" chip.
  - The selected chip's type fills the circle (type, file count, and token estimate for PDFs).
  - Its targets become petals, evenly spaced from the top, clockwise in the registry's order. The filled petal is the current choice.
- **Petals:**
  - Short labels: Markdown, Word · clean, Word · layout, JPG…
  - The tooltip gives the full name and a one-line hint, e.g. "Word, clean structure: right reading order, real tables".
  - Clicking a petal chooses it and remembers it per type, as today.
  - Up to 12 petals. If a type ever has more, the 12th petal is "More…" and opens a list (no type has more today; images have 11).
- **Keyboard and accessibility:**
  - Tab moves between the chips, the petal ring and the buttons.
  - Arrow keys move the choice around the ring, and Enter converts.
  - Every petal has an accessible name.
- **Options** sit under the circle and only show when they apply, as today: save images, verify tables, page range, combine images into one PDF.
- **Converting:**
  - The circle's rim is the progress ring, driven by the same numbers as today's bar, estimate-first included.
  - The center shows "3 of 12" and the time left.
  - The "Loading Docling's reading models…" line and the log of the last files sit under the circle.
- **Done:**
  - A check mark with the counts.
  - The Markdown token total, and split parts if any.
  - Problems listed as today; Open folder; Convert more.
- **Motion:** petals open over 160 ms, staggered by 15 ms each. They are drawn growing from the circle, without bounce. With Windows animations turned off, they appear without motion.
- **Window:**
  - Default size about 560 × 640.
  - The flower scales with the window and never goes below a diameter where 11 labels still fit (builder's call: about 380 px).

### 3. AI connection (MCP)

- Entry point **`recast-mcp`**: a stdio MCP server. It loads nothing heavy until a tool is called.
- **Tools:**
  - `list_targets(path)`: what a file or folder can become.
  - `convert(paths, target, pages?, verify_tables?, save_images?, split_tokens?)`: runs the same planner and runner as the window. Output goes next to the sources and never overwrites. It returns, per file, the output path(s), warnings, and an estimated token count for Markdown.
  - `read_markdown(path, pages?)`: returns a Markdown output, or only the given pages, using the `<!-- page N -->` markers. This lets Claude Desktop, which can't read local files, read a datasheet a few pages at a time instead of all at once.
- **Progress:** sent as MCP progress notifications, so a client that shows them can.
- **Safety:**
  - Paths must exist. The tools only read the given sources and write next to them.
  - No delete, no overwrite, no arbitrary output folder.
  - The first-time FFmpeg/Pandoc download never happens silently: if a tool is missing, the call fails with a message telling the user to run the conversion once in the window, or to allow the download there.
- **Setup:**
  - The installer offers to add Recast to Claude Desktop's config (`claude_desktop_config.json`, merged, not replaced). It asks first, because this changes another app's settings.
  - It prints the one-line `claude mcp add` command for Claude Code.
  - The README documents both.

### 4. Extras

- **Token estimate:**
  - Characters ÷ 4, shown as "≈ 410k tokens" on the PDF circle (estimated from the PDF text layer before converting) and on the done screen (from the real Markdown).
  - The "≈" marks it as approximate. There is no tokenizer download.
- **Split Markdown:**
  - Off by default. The option is "Split into parts under N k tokens", default N = 150.
  - Splits only at page markers, preferring a page that starts with a heading, and never inside a table.
  - Parts are named `name (part 1 of 3).md`; images stay in one shared folder.
- **Page range:**
  - "Pages: all ⌄" with a text field like `40-60`. It applies to every PDF in the drop, using Docling's `page_range`. One range only.
  - Page markers keep the original page numbers.
- **Explorer menu:**
  - The installer asks before adding "Convert with Recast" to the right-click menu, via `HKCU\Software\Classes\*\shell` and `Directory\shell` (no admin rights).
  - Recast is single-instance: a second launch passes its paths to the open window through a `QLocalServer` and exits, so selecting 20 files gives one window.
  - The uninstall line in the README removes the menu entry.

## Constraints

- Windows 11, Python 3.12, PySide6-Essentials, uv tool install. The existing tests keep passing.
- New dependency: only `mcp` (the official SDK).
- The light and dark themes use the existing tokens only. The new colours are none.

## Left to the builder

- Petal geometry, label sizing and exact animation curves, within the mockup's look.
- Icon rendering pipeline: SVG → PNG sizes → `.ico` with Pillow, which is already installed.
- How progress events reach the MCP client.
- Ordering the work: rename first (it touches every file), then the petal screen, the MCP server and the extras. Each lands as its own commit with tests.
