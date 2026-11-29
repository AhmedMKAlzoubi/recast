# Recast

A Windows desktop app that converts files and whole folders between formats: drop them on the window, pick what each type should become, press Convert. Everything runs locally. No Docker, no server, no uploads.

It was built for one job first: turning long datasheet PDFs into compact Markdown that an AI assistant can read, without scrambling the pin tables, electrical characteristics and register maps. Docling does that part, on an NVIDIA GPU when there is one.

![Recast: drop files on the circle, pick a petal](docs/design/recast.png)

## Install

In PowerShell:

```powershell
irm https://raw.githubusercontent.com/AhmedMKAlzoubi/recast/main/install.ps1 | iex
```

The installer sets up [uv](https://docs.astral.sh/uv/) if needed, installs Recast with its own Python 3.12, picks the CUDA build of PyTorch when it finds an NVIDIA GPU (CPU build otherwise), and offers a Start Menu shortcut. The first install downloads a few GB, mostly PyTorch.

From a local checkout: `.\install.ps1 -Source C:\path\to\convertr`

## What it converts

| From | To |
|---|---|
| PDF | Markdown, Word (two ways, see below) |
| Word (DOCX, RTF, ODT) | PDF, Markdown, DOCX |
| DOC | PDF, DOCX |
| PowerPoint (PPTX, PPT, ODP) | PDF; PPTX also to Markdown |
| Excel (XLSX, XLS, ODS) | PDF; XLSX also to CSV (one file per sheet) |
| CSV | XLSX |
| Markdown | DOCX, PDF, HTML, EPUB, ODT, RTF |
| HTML, EPUB | Markdown |
| Images (JPG, PNG, WEBP, BMP, TIFF, GIF, ICO, AVIF, HEIC) | any other image format, PDF, DOCX; scans to Markdown (OCR) |
| Video (MP4, MKV, WEBM, AVI, MOV) | other video formats, GIF, audio |
| Audio (MP3, WAV, FLAC, OGG, M4A, AAC, OPUS) | other audio formats |
| GIF | MP4, WEBM |
| Archives (ZIP, TAR, TAR.GZ, TAR.XZ) | each other |
| Links to posted videos (YouTube, Instagram, TikTok, ...) | MP3, M4A, Opus, MP4, the original video, a Markdown transcript |

## Datasheets to Markdown

- Tables become Markdown tables. Tables with merged cells become HTML tables inside the Markdown, so no value lands in the wrong column.
- Repeated page headers and footers are removed. Pictures become a one-line `[figure: caption]`, which keeps the file small. Tick **Save images** to keep them as files instead: the Markdown then comes as one folder, `<name>/<name>.md` with an `images` folder beside it, so the links keep working if you rename the file or move the folder.
- Every page starts with `<!-- page N -->`, so you can point the AI at a page.
- Section headings keep their depth (3.9.1 sits under 3.9). Table-of-contents dot leaders, the padding that lines table columns up, and marks repeated in the same spot on every page are left out, so fewer tokens go to layout.
- **Verify tables** (optional) checks every number and name in each table against the PDF's own text. A table that doesn't match gets a warning line above it and is listed in the summary.

## PDF to Word: two ways

- **Word, keep layout** uses Microsoft Word's own PDF conversion. The pages look like the original, but on dense two-column pages Word can scramble the reading order, and it rebuilds diagrams as shapes.
- **Word, clean structure** uses Docling (the same reading as the Markdown) and Pandoc. You get the right reading order, real Word tables with merged cells and grid lines, and figures placed inline next to their captions. It drops the original look (fonts, columns, page breaks), the repeated headers and footers, and the page-corner logos. With **Verify tables** on, doubtful tables get the same warning line as in the Markdown.

## Links to posted videos

Drag a link from your browser onto the circle, or copy it and press **Ctrl+V** while Recast is in front. Recast looks it up first and shows the title, or how many videos a playlist has. Then pick a petal:

- **MP3**, **M4A**, **Opus**: the audio, tagged with the title, the uploader and the thumbnail as cover art.
- **MP4**: video that plays everywhere (H.264 and AAC).
- **Original**: the best quality the site has, as it serves it (often WebM, up to 4K).
- **Transcript**: the video's subtitles as Markdown, a paragraph about every minute with its time. It only shows when the video has subtitles or captions.

The gear card has two options for links:

- **From – To**: download only part, like `1:20-3:45`. It applies to every video in a playlist, and to transcripts.
- **Sign in with**: only for posts that need you signed in (some Instagram and TikTok posts). Choose Firefox, Chrome, Edge, Brave, or a cookies.txt file. Recast never stores your sign-in. On Windows, Chrome and Edge often keep theirs locked; Firefox or a cookies.txt file works when they don't.

Downloads go to the **Save to** folder (see below), or to `Downloads\Recast` when files are saved next to their originals, since a link has none. A playlist gets its own folder.

Downloads use [yt-dlp](https://github.com/yt-dlp/yt-dlp). Recast asks once before downloading it (about 24 MB, checksum-checked), then lets it update itself at most once a day, because sites change often. If a site changed and a download fails, Recast updates yt-dlp and tries that link once more.

Copy-protected services (Netflix, Spotify and the like) and streams that are still live aren't supported. What you download is your responsibility; check each site's terms.

## Use it from Claude

Recast comes with `recast-mcp`, a small helper that lets Claude convert files on your PC and read the results. Claude starts it on its own when needed and talks to it through a pipe. It opens no network port, and your files stay on your PC (Claude only reads what it asks for, such as the Markdown text).

- **Claude Desktop:** the installer offers to set it up. Restart Claude Desktop afterwards.
- **Claude Code:** run `claude mcp add recast -- "%USERPROFILE%\.local\bin\recast-mcp.exe"` once.

Claude then has four tools:

- `list_targets`: what a file or folder can become.
- `convert`: convert files or folders. It follows the same rules as the window: output next to the originals, nothing overwritten. You can pass a page range, table checks, images, or a token budget to split long Markdown.
- `read_markdown`: read a converted Markdown file, or only some pages of it, so a long datasheet can be read a few pages at a time.
- `download`: save posted videos from links as MP3, M4A, Opus, MP4, the original, or a transcript. It uses the folder and sign-in chosen in the window.

If a conversion needs FFmpeg, Pandoc or yt-dlp and they aren't downloaded yet, convert one such file (or download one link) in the window first. Tool downloads are never started from Claude.

## Good to know

- Output goes next to the original file, or into one folder you choose with **Save to** in the gear card. A dropped folder is mirrored into `<folder>_converted`. Originals are never changed, and nothing is overwritten: a name that is taken gets ` (1)`.
- FFmpeg (video, audio) and Pandoc (Markdown and documents) are downloaded the first time they are needed, after asking, and checked against pinned checksums.
- Word, PowerPoint and Excel conversions use Microsoft Office when it is installed (best layout fidelity), otherwise LibreOffice. Word and Excel run as the app's own hidden copy and never touch documents you have open. PowerPoint only allows one copy, so slides are converted in your PowerPoint if it is open; the app never closes it or your decks.
- Excel can stall exporting to PDF when the default printer is an offline network printer. Recast stops it after 5 minutes, reports that file, and fails the batch's other Excel files straight away instead of waiting again. Setting **Microsoft Print to PDF** as the default printer avoids it.
- Long PDFs show progress page by page, with an estimate of the time left.
- One file failing never stops a batch. Problems are listed at the end, in the window.
- Light and dark themes follow Windows. The gear on the flower's edge has a theme choice.
- "Convert with Recast" in the right-click menu (the installer asks) sends files and folders to the open window. Selecting 20 files gives one window, not 20.

## Uninstall

```powershell
uv tool uninstall recast
Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Recast.lnk" -ErrorAction SilentlyContinue
Remove-Item "HKCU:\Software\Classes\*\shell\Recast", "HKCU:\Software\Classes\Directory\shell\Recast" -Recurse -ErrorAction SilentlyContinue
```

If you let Claude Desktop use Recast, also remove the `"recast"` entry under `mcpServers` in Claude Desktop's settings file (Settings → Developer → Edit Config).

## Development

```powershell
uv sync
uv run pytest                        # fast tests
uv run pytest -m "slow or not slow"  # everything: models, Office, real downloads
uv run recast
```

Put your own datasheets in `tests/private/` (git-ignored) and run `uv run pytest tests/test_private_datasheets.py -m slow -s` to check them.

## License

MIT. FFmpeg and Pandoc are downloaded separately and keep their own licenses (GPL).
