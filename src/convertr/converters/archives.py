"""Archives: zip <-> tar / tar.gz / tar.xz, streamed member by member (never extracted to disk)."""
from __future__ import annotations

import shutil
import tarfile
import time
import zipfile
from pathlib import Path
from typing import IO, Callable, Iterator

from ..registry import Options, converter, ext_of

ARCHIVE_EXTS = ("zip", "tar", "tar.gz", "tar.xz")
_TAR_MODE = {"tar": "w", "tar.gz": "w:gz", "tar.xz": "w:xz"}

# (name, is_dir, mtime, size, opener)
Member = tuple[str, bool, float, int, Callable[[], IO[bytes]]]


def _read(src: Path) -> Iterator[Member]:
    if ext_of(src) == "zip":
        with zipfile.ZipFile(src) as z:
            for info in z.infolist():
                mtime = time.mktime(info.date_time + (0, 0, -1))
                yield info.filename.rstrip("/"), info.is_dir(), mtime, info.file_size, lambda i=info: z.open(i)
    else:
        with tarfile.open(src, "r:*") as t:
            for m in t:
                if m.isdir() or m.isfile():  # links and devices are not carried over
                    yield m.name.rstrip("/"), m.isdir(), m.mtime, m.size, lambda m=m: t.extractfile(m)


@converter(ARCHIVE_EXTS, ARCHIVE_EXTS, lane="cpu")
def convert_archive(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    out = ext_of(dst)
    if out == "zip":
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            for name, is_dir, mtime, size, opener in _read(srcs[0]):
                info = zipfile.ZipInfo(name + ("/" if is_dir else ""), time.localtime(max(mtime, 315532800))[:6])
                if is_dir:
                    z.writestr(info, b"")
                    continue
                info.compress_type = zipfile.ZIP_DEFLATED
                with opener() as fsrc, z.open(info, "w", force_zip64=size > 2**31) as fdst:
                    shutil.copyfileobj(fsrc, fdst)
    else:
        with tarfile.open(dst, _TAR_MODE[out], format=tarfile.PAX_FORMAT) as t:
            for name, is_dir, mtime, size, opener in _read(srcs[0]):
                info = tarfile.TarInfo(name)
                info.mtime = mtime
                if is_dir:
                    info.type, info.mode = tarfile.DIRTYPE, 0o755
                    t.addfile(info)
                    continue
                info.size, info.mode = size, 0o644
                with opener() as fsrc:
                    t.addfile(info, fsrc)
    return []
