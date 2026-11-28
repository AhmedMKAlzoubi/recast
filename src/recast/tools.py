"""External tools: FFmpeg and Pandoc (downloaded on first use), Office / LibreOffice detection."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal, Sequence

def _bin_dir(base: Path) -> Path:
    """Where FFmpeg and Pandoc live. Moves the folder convertr (the old name) downloaded them to."""
    new, old = base / "Recast" / "bin", base / "convertr" / "bin"
    if old.is_dir() and not new.exists():
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            old.rename(new)
        except OSError:
            return old  # in use right now: keep using it, move it next time
        try:
            old.parent.rmdir()
        except OSError:
            pass
    return new


BIN_DIR = _bin_dir(Path(os.environ.get("LOCALAPPDATA", Path.home())))


@dataclass(frozen=True)
class Pinned:
    url: str
    sha256: str
    size: int
    exe: str  # path of the main exe inside the zip


PINNED: dict[str, Pinned] = {
    "ffmpeg": Pinned(
        "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
        "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
        119467219,
        "ffmpeg-9.1-essentials_build/bin/ffmpeg.exe",
    ),
    "pandoc": Pinned(
        "https://github.com/jgm/pandoc/releases/download/3.14/pandoc-3.14-windows-x86_64.zip",
        "0144b96e8c7b023fd382ec5ef5bdc475e873f1019d6fa72502492df2c9a94a3b",
        43614099,
        "pandoc-3.14/pandoc.exe",
    ),
}
_COMPANIONS = {"ffmpeg": ("ffprobe.exe",)}


def find_tool(name: str) -> Path | None:
    on_path = shutil.which(name)
    if on_path and all(shutil.which(c.removesuffix(".exe")) for c in _COMPANIONS.get(name, ())):
        return Path(on_path)
    local = BIN_DIR / f"{name}.exe"
    if local.exists() and all((BIN_DIR / c).exists() for c in _COMPANIONS.get(name, ())):
        return local
    return None


def download_tool(name: str, progress: Callable[[int, int], None] | None = None) -> Path:
    pin = PINNED[name]
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BIN_DIR.parent) as tmp:
        zpath = Path(tmp) / "dl.zip"
        digest, done = hashlib.sha256(), 0
        with urllib.request.urlopen(pin.url, timeout=60) as r, zpath.open("wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, pin.size)
        if digest.hexdigest() != pin.sha256:
            raise RuntimeError(f"checksum mismatch for {name} download — not installed")
        wanted = {Path(pin.exe).name, *_COMPANIONS.get(name, ())}
        folder = pin.exe.rpartition("/")[0]
        with zipfile.ZipFile(zpath) as z:
            for member in z.namelist():
                base = member.rpartition("/")[2]
                if base in wanted and member.rpartition("/")[0] == folder:
                    staged = Path(tmp) / base
                    with z.open(member) as src, staged.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    os.replace(staged, BIN_DIR / base)  # an interrupted extract never leaves a broken exe
    return BIN_DIR / Path(pin.exe).name


def office_backend() -> Literal["msoffice", "libreoffice"] | None:
    try:
        import winreg

        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"))
        return "msoffice"
    except OSError:
        pass
    return "libreoffice" if soffice_path() else None


def soffice_path() -> Path | None:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\LibreOffice\UNO\InstallPath") as k:
            p = Path(winreg.QueryValueEx(k, "")[0]) / "soffice.exe"
            if p.exists():
                return p
    except OSError:
        pass
    p = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")
    return p if p.exists() else None


def missing_tools(jobs: Sequence) -> list[str]:
    needed = {n for j in jobs for n in j.route.needs}
    missing = {n for n in needed if n != "office" and find_tool(n) is None}
    if "office" in needed and office_backend() is None:
        missing.add("office")
    return sorted(missing)


def install_libreoffice() -> None:
    """Open winget in a visible console so the user sees and accepts its prompts."""
    subprocess.Popen(
        ["winget", "install", "-e", "--id", "TheDocumentFoundation.LibreOffice"],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )
