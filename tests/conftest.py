import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True, scope="session")
def _quit_office_after_tests():
    yield
    import sys

    office = sys.modules.get("recast.converters.office")
    if office is not None:
        office.close_apps()  # never leave hidden Word/Excel running after a test run


@pytest.fixture
def clean_registry():
    from recast import registry

    routes, fins = dict(registry._ROUTES), {k: list(v) for k, v in registry._FINALIZERS.items()}
    registry._ROUTES.clear()
    registry._FINALIZERS.clear()
    yield registry
    registry._ROUTES.clear()
    registry._ROUTES.update(routes)
    registry._FINALIZERS.clear()
    registry._FINALIZERS.update(fins)


@pytest.fixture
def fake_ytdlp(tmp_path_factory, monkeypatch):
    """Replace yt-dlp with tests/fake_ytdlp.py. Call it with the fake's config; it returns log() -> argv lists."""
    import json
    import sys
    from pathlib import Path

    from recast import links, tools

    home = tmp_path_factory.mktemp("fake_ytdlp")  # outside tmp_path, so tests can check their folder stays clean
    cfg_path, log_path = home / "config.json", home / "calls.log"
    monkeypatch.setenv("FAKE_YTDLP", str(cfg_path))
    monkeypatch.setattr(links, "ytdlp_cmd", lambda: [sys.executable, str(Path(__file__).parent / "fake_ytdlp.py")])
    monkeypatch.setattr(tools, "update_ytdlp", lambda *a, **k: False)

    def log():
        return [json.loads(x) for x in log_path.read_text("utf-8").splitlines()] if log_path.exists() else []

    def configure(**cfg):
        cfg_path.write_text(json.dumps({**cfg, "log": str(log_path)}), "utf-8")
        return log

    return configure
