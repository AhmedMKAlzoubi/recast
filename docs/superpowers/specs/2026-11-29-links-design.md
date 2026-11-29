# Recast: links to posted videos — design

Status: draft for approval · 2026-11-29 · rollback point: tag `v1.0.0`

## Intent

Ahmed wants Recast to take a link to a posted video (YouTube, Instagram, TikTok, and online videos in general)
and turn it into a file: mostly the audio, sometimes the whole video. It should feel like the rest of
Recast: drop it on the flower, pick a petal, done, and Claude can do the same through `recast-mcp`.
Converting local video and audio files already exists (FFmpeg: video→video/GIF/audio, audio→audio) and is
unchanged.

He accepts the sites' rules and the sign-in step as his own call. Tag `v1.0.0` is the version to go back to if
needed.

## Goals

- A link goes in the same way files do: dropped from the browser onto the circle, pasted with Ctrl+V
  while Recast has focus, or sent by Claude.
- The petals for links: **MP3**, **M4A**, **Opus**, **MP4**, **Original**, **Transcript** (Markdown). MP3 is
  the default the first time; after that Recast remembers the last pick, like every other type.
- Before you convert, the circle shows what the link is: the title, or "24 videos" for a playlist. Without a
  network connection, or for a private or removed post, it shows the reason instead.
- Songs come out tagged: the title, the uploader as artist, and the thumbnail as cover art (MP3, M4A, Opus).
- Clip: a "From – To" field in the gear card (for example `1:20-3:45`) downloads only that part. The cuts land
  exactly on the times given, which is slower but accurate.
- Playlists: each item is its own job. One failed item never stops the rest, the same as files today.
- Claude: a `download` tool in `recast-mcp`.

## Non-goals

- Copy-protected services (Netflix, Spotify, Disney+ and the like). yt-dlp can't get past their protection,
  and Recast won't try.
- Live streams that are still running.
- Searching for videos inside Recast, browser extensions, schedules or watch folders.
- Links from the Explorer right-click menu or `recast <url>` on the command line. Files only, as today.
- A quality picker. Each petal has one fixed, sensible quality (below).

## Anti-goals (a failure even if it "works")

- Downloading yt-dlp without asking. It works like FFmpeg: asked once, verified, kept for next time.
- Recast copying or storing browser cookies. yt-dlp reads them when a download needs them, and Recast never
  saves them.
- Overwriting anything, or leaving partial files behind after a failure or Cancel.
- Freezing the window while a link is being looked up.

## Constraints

- Accuracy first, then speed, then RAM. Local only: the only network traffic is yt-dlp talking to the site,
  plus yt-dlp's own updates.
- Windows, Python 3.12, PySide6; the drafting-table look; the flower window as it is now.
- The default test run never touches the network. Tests use a fake yt-dlp, and real-network tests are marked
  `slow`.

## Approaches (decided: A)

- **A. Managed download — chosen.** Recast downloads `yt-dlp.exe` into `%LOCALAPPDATA%\Recast\bin` (asking
  first, checksum pinned, like FFmpeg), and keeps it current with yt-dlp's own `-U` updater, which checks the
  checksums of its own releases. Sites change often, and fixes reach you within days without reinstalling
  Recast.
- **B. Python dependency.** Simpler, but every site fix waits for a Recast reinstall. Ahmed picked A.

## How it works

### yt-dlp as a managed tool
- It goes in the tools table next to FFmpeg and Pandoc: one pinned release of `yt-dlp.exe`, with its URL,
  sha256 and size. It is a single exe, not a zip, so `download_tool` gains a plain-file case.
- Updates:
  - Before a link run, if yt-dlp hasn't been updated in the last 24 hours, Recast runs `yt-dlp -U` quietly.
    A failure is ignored.
  - If a download then fails with what looks like a site change ("Unsupported URL" or an extractor error) and
    no update ran today, Recast updates once and retries that item once.
- It needs FFmpeg for merging, clipping, tagging and MP3. Recast passes the path of the FFmpeg it manages. A
  link run whose petal needs FFmpeg asks for it the same way files do.

### Links as a source type
- A link is a new kind of source next to paths, shown as the type **Links** in the ‹ › switcher of a mixed
  drop.
- Anything `http(s)://` counts, and yt-dlp decides what it supports.
- Duplicate links in one drop count once.
- Looking up a link runs `yt-dlp -J --flat-playlist` off the UI thread and fills in:
  - the title, the uploader and the duration;
  - the number of playlist items;
  - whether subtitles or automatic captions exist.

  The Transcript petal only appears if at least one link has them.
- A link that fails its lookup is listed under the problems button with yt-dlp's reason and is skipped. The
  rest still run.
- Jobs run in a new runner lane, `net`, with 3 at a time.
  - Each job keeps today's temp-folder-then-move rule, so a failed or cancelled job leaves nothing behind.
  - Cancel stops the yt-dlp process.
  - Progress comes from yt-dlp's percentage output and feeds the same ring and ETA.

### Where files go
- The default is `Downloads\Recast`. The gear card has a "Save links to…" folder picker, and Recast remembers
  the choice.
- File names come from the post's title, cleaned for Windows.
- A playlist gets a subfolder named after the playlist.
- Nothing is overwritten: an existing name gets " (1)", the same rule as files.

### What each petal makes
| Petal | Result |
|---|---|
| MP3 | best audio, encoded to MP3 VBR (about 190 kbps), tagged, with cover art |
| M4A | best AAC audio, kept as-is when the site serves AAC (no re-encode), tagged, with cover art |
| Opus | best Opus audio, kept as-is when served (YouTube usually), tagged, with cover art |
| MP4 | video that plays everywhere: H.264 + AAC in MP4, the best available up to the site's H.264 limit |
| Original | best quality exactly as the site serves it (often WebM/VP9 or AV1, up to 4K), audio and video merged |
| Transcript | Markdown: the title, channel, link and date at the top, then the text in paragraphs, each starting with its timestamp |

- Transcript language: the uploader's own subtitles in the video's language first, then automatic captions
  in that language, then English.
- The rolling repeats in automatic captions are removed.
- The done page shows the token count of the transcript, the same as for Markdown from PDFs.

### Sign-in (only when a post needs it)
- The gear card has "Sign in with": **None** (default), Firefox, Chrome, Edge, Brave, or a cookies.txt file.
- A post that fails with "login required" shows in the problems card as "This post needs you signed in: choose
  a browser in the gear card".
- If reading a browser's cookies fails (Chrome and Edge on Windows often lock them), the message suggests
  Firefox or a cookies.txt file.

### Claude (`recast-mcp`)
- `download(urls, format="mp3", clip=None, folder=None)` gives back the same shape as `convert`:
  `converted` / `failed` / `skipped`, with outputs and token counts for transcripts.
- It uses the sign-in and folder saved in the window.
- Like `convert`, it never downloads tools. If yt-dlp is missing, the failure says to download one link in the
  window first.
- `read_markdown` already reads transcripts.

## Settled during review (my calls)

- **Ctrl+V with files on the clipboard** (copied in Explorer): they are added like a drop. The clipboard is
  read only when you press Ctrl+V, never watched.
- **Big playlists:** there is no cap. The circle shows the count, and the button reads "Download 24 videos",
  so a channel link that turns out to be 1,000 videos is visible before anything starts.
- **Clip with a playlist:** the range applies to every item.
- **Clip with Transcript:** the transcript keeps only the lines inside the range.
- **Posts with no video or audio** (an Instagram photo post): the lookup lists them under problems as "no
  video or audio in this post".
- **Audio-only sites** (SoundCloud and the like): only the audio petals and Original appear.

## Left to the builder

- The exact yt-dlp format selectors and arguments behind each petal, matching the table above.
- Parsing yt-dlp's output for progress and for sorting errors (needs sign-in / site changed / other).
- How the "Links" type looks on the circle (title or count, uploader) within the existing center pages.
- Where the clip field and the sign-in choice sit in the gear card. They show only when links are in the drop.
- Paragraph length for transcripts (around a minute of speech).
