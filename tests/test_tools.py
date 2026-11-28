import hashlib
import subprocess
import zipfile
from pathlib import Path

import pytest

from recast import tools


def make_zip(tmp_path: Path, members: dict) -> Path:
    z = tmp_path / "tool.zip"
    with zipfile.ZipFile(z, "w") as f:
        for name, data in members.items():
            f.writestr(name, data)
    return z


@pytest.fixture
def fake_pin(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    monkeypatch.setattr(tools, "BIN_DIR", bin_dir)
    z = make_zip(tmp_path, {"pkg-1.0/bin/pandoc.exe": b"exe-bytes", "pkg-1.0/README": b"r"})
    good = tools.Pinned(z.as_uri(), hashlib.sha256(z.read_bytes()).hexdigest(), z.stat().st_size, "pkg-1.0/bin/pandoc.exe")
    monkeypatch.setitem(tools.PINNED, "pandoc", good)
    return bin_dir, good


def test_download_extracts_exe(fake_pin):
    bin_dir, _ = fake_pin
    exe = tools.download_tool("pandoc")
    assert exe == bin_dir / "pandoc.exe" and exe.read_bytes() == b"exe-bytes"
    assert sorted(p.name for p in bin_dir.iterdir()) == ["pandoc.exe"]


def test_download_reports_progress(fake_pin):
    seen = []
    tools.download_tool("pandoc", progress=lambda done, total: seen.append((done, total)))
    assert seen and seen[-1][0] == seen[-1][1] == fake_pin[1].size


def test_download_rejects_bad_checksum(fake_pin, monkeypatch):
    bin_dir, good = fake_pin
    monkeypatch.setitem(tools.PINNED, "pandoc", tools.Pinned(good.url, "0" * 64, good.size, good.exe))
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        tools.download_tool("pandoc")
    assert not bin_dir.exists() or not any(bin_dir.iterdir())


def test_find_tool_prefers_path(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "BIN_DIR", tmp_path)
    (tmp_path / "pandoc.exe").write_bytes(b"x")
    monkeypatch.setattr(tools.shutil, "which", lambda n: r"C:\on\path\pandoc.exe" if n == "pandoc" else None)
    assert tools.find_tool("pandoc") == Path(r"C:\on\path\pandoc.exe")
    monkeypatch.setattr(tools.shutil, "which", lambda n: None)
    assert tools.find_tool("pandoc") == tmp_path / "pandoc.exe"


def test_find_ffmpeg_needs_ffprobe(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "BIN_DIR", tmp_path)
    monkeypatch.setattr(tools.shutil, "which", lambda n: None)
    (tmp_path / "ffmpeg.exe").write_bytes(b"x")
    assert tools.find_tool("ffmpeg") is None
    (tmp_path / "ffprobe.exe").write_bytes(b"x")
    assert tools.find_tool("ffmpeg") == tmp_path / "ffmpeg.exe"


def test_missing_tools_union(monkeypatch):
    from recast.paths import Job
    from recast.registry import Route

    noop = lambda s, d, o: []  # noqa: E731
    jobs = [
        Job((Path("a"),), Path("b"), Route("a", "b", noop, "ffmpeg", ("ffmpeg",)), Path(".")),
        Job((Path("a"),), Path("b"), Route("a", "b", noop, "office", ("pandoc", "office")), Path(".")),
    ]
    monkeypatch.setattr(tools, "find_tool", lambda n: None if n == "pandoc" else Path(n))
    monkeypatch.setattr(tools, "office_backend", lambda: None)
    assert tools.missing_tools(jobs) == ["office", "pandoc"]


@pytest.mark.slow
def test_real_pinned_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "BIN_DIR", tmp_path)
    for name, flag in [("ffmpeg", "-version"), ("pandoc", "--version")]:
        exe = tools.download_tool(name)
        assert subprocess.run([str(exe), flag], capture_output=True).returncode == 0
    assert (tmp_path / "ffprobe.exe").exists()


def test_download_uses_timeout_and_atomic_extract(fake_pin, monkeypatch):
    seen = {}
    real = tools.urllib.request.urlopen

    def spy(url, *a, **kw):
        seen.update(kw)
        return real(url)

    monkeypatch.setattr(tools.urllib.request, "urlopen", spy)
    exe = tools.download_tool("pandoc")
    assert seen.get("timeout") and exe.read_bytes() == b"exe-bytes"
    assert [p.name for p in exe.parent.iterdir()] == ["pandoc.exe"]  # no half-written temp left beside it


def test_office_backend_is_rechecked(monkeypatch):
    calls = []
    monkeypatch.setattr(tools, "soffice_path", lambda: calls.append(1) or None)
    import winreg

    def no_word(*a, **k):
        raise OSError

    monkeypatch.setattr(winreg, "OpenKey", no_word)
    tools.office_backend()
    tools.office_backend()
    assert len(calls) == 2  # not cached: a fresh LibreOffice install is seen without restarting


def test_old_bin_dir_is_moved(tmp_path):
    old = tmp_path / "convertr" / "bin"
    old.mkdir(parents=True)
    (old / "ffmpeg.exe").write_bytes(b"x")
    assert tools._bin_dir(tmp_path) == tmp_path / "Recast" / "bin"
    assert (tmp_path / "Recast" / "bin" / "ffmpeg.exe").read_bytes() == b"x" and not old.exists()
