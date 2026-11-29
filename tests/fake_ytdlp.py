"""A stand-in for yt-dlp in tests: behaves as the JSON config in $FAKE_YTDLP says, and logs every call's argv."""
import json
import os
import sys
import time
from pathlib import Path

cfg = json.loads(Path(os.environ["FAKE_YTDLP"]).read_text("utf-8"))
argv = sys.argv[1:]
log = Path(cfg["log"])
prior = [json.loads(line) for line in log.read_text("utf-8").splitlines()] if log.exists() else []
with log.open("a", encoding="utf-8") as f:
    f.write(json.dumps(argv) + "\n")
url = argv[-1] if argv else ""

if "-U" in argv:
    print(cfg.get("update", "yt-dlp is up to date"))
    sys.exit(0)

fail = cfg.get("fails", {}).get(url) or cfg.get("fail")
if fail and len([a for a in prior if "-U" not in a]) < cfg.get("fail_times", 10**9):
    print(fail, file=sys.stderr)
    sys.exit(1)

if "-J" in argv:
    print(json.dumps(cfg.get("infos", {}).get(url, cfg.get("info", {}))))
    sys.exit(0)

for _ in range(int(cfg.get("sleep", 0) * 10)):
    time.sleep(0.1)
base = argv[argv.index("-o") + 1].replace(".%(ext)s", "")
if "--skip-download" in argv:
    lang = argv[argv.index("--sub-langs") + 1]
    Path(f"{base}.{lang}.vtt").write_text(cfg.get("vtt", "WEBVTT\n"), "utf-8")
else:
    ext = next((argv[argv.index(o) + 1] for o in ("--audio-format", "--merge-output-format") if o in argv), "webm")
    print("recast 50 100", flush=True)
    Path(f"{base}.{ext}").write_bytes(b"fake-media")
    print("recast 100 100", flush=True)
