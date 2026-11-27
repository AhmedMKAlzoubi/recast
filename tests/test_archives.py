import tarfile
import zipfile

import pytest

from convertr.converters.archives import convert_archive
from convertr.registry import Options, route

FILES = {"top.txt": b"hello", "nested/dir/ملف.bin": bytes(range(256))}


def make_zip(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("nested/", "")
        for name, data in FILES.items():
            z.writestr(name, data)
    return path


def test_routes_registered():
    assert route("zip", "tar.gz").fn is convert_archive and route("tar.xz", "zip").fn is convert_archive


def test_zip_to_tar_gz_round_trip_bytes(tmp_path):
    src = make_zip(tmp_path / "a.zip")
    convert_archive((src,), tmp_path / "a.tar.gz", Options())
    with tarfile.open(tmp_path / "a.tar.gz") as t:
        got = {m.name: t.extractfile(m).read() for m in t.getmembers() if m.isfile()}
        assert "nested" in {m.name.rstrip("/") for m in t.getmembers() if m.isdir()}
    assert got == FILES


def test_tar_xz_to_zip(tmp_path):
    src = make_zip(tmp_path / "a.zip")
    convert_archive((src,), tmp_path / "a.tar.xz", Options())
    convert_archive((tmp_path / "a.tar.xz",), tmp_path / "b.zip", Options())
    with zipfile.ZipFile(tmp_path / "b.zip") as z:
        assert {n: z.read(n) for n in z.namelist() if not n.endswith("/")} == FILES


def test_corrupt_archive_raises(tmp_path):
    (tmp_path / "bad.zip").write_bytes(b"not a zip")
    with pytest.raises(Exception):
        convert_archive((tmp_path / "bad.zip",), tmp_path / "bad.tar", Options())
