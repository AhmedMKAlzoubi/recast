# Recast: fixes after the first real use — short design

Status: approved in conversation · 2026-11-29

Ahmed tested Recast 1.0 plus links and reported six things. Each is a small change; together they need no plan
beyond this note.

1. **"1 to check" was clipped.** The done page needs 165 px, and the circle's center gives 156. Fix: the center
   area becomes 172 px tall. It still fits inside the circle, because the lines near the top and bottom are short.
2. **Two progress bars.** Remove the rectangular "loading models" bar. The ring is the only bar; the text
   "Loading Docling's models…" stays under it while they load.
3. **Links were hard to find.** The empty circle says "Drop files, folders or links" and gets a "Paste a link"
   button under Browse…, which does what Ctrl+V does.
4. **Image links broke** when the `<name>_images` folder no longer matched the Markdown's name (a second run, a
   rename, a deleted folder). With "Save images" on, Markdown output is one folder:
   `<name>/<name>.md` plus `<name>/images/fig-N.png`, linked as `images/fig-N.png`. Renaming the Markdown or
   moving the folder keeps the links working. This covers PDFs and other Docling sources, and Pandoc's
   documents → Markdown. Split parts land in the same folder.
5. **Choose where files go.** One "Save to" setting in the gear card's App section: "Next to the original"
   (default) or a folder you choose once and Recast remembers. A dropped folder is still mirrored into
   `<folder>_converted`, inside the chosen folder. Links follow the same setting; with "Next to the original"
   they go to `Downloads\Recast`, since a link has no original. This replaces the links-only folder row.
   `recast-mcp`'s `convert` keeps saving next to the originals (its documented rule); `download` uses the setting.
6. **No more `recast-log.txt`.** The "to check" list in the window is the record. Past 200 rows it ends with
   "and N more".

Not changing: MP4 → MP3 (it worked; Ahmed deleted the MP3 afterwards).
