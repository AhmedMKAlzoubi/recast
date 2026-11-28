"""Second launches are separate processes, as when Explorer starts one Recast per selected file."""
import subprocess
import sys
import time
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def name(monkeypatch):
    from recast.ui import single

    monkeypatch.setattr(single, "SERVER_NAME", f"recast-test-{time.monotonic_ns()}")
    return single.SERVER_NAME


def launch(name: str, call: str, *paths: str) -> subprocess.Popen:
    code = ("import sys; from PySide6.QtCore import QCoreApplication; app = QCoreApplication([]); "
            f"from recast.ui import single; single.SERVER_NAME = {name!r}; "
            f"r = single.{call}(sys.argv[1:]); print(r if isinstance(r, bool) else r is None)")
    return subprocess.Popen([sys.executable, "-c", code, *paths], stdout=subprocess.PIPE, text=True)


def pump(procs, until=lambda: True, timeout=20.0):
    from PySide6.QtWidgets import QApplication

    end = time.monotonic() + timeout
    while time.monotonic() < end and (any(p.poll() is None for p in procs) or not until()):
        QApplication.processEvents()
        time.sleep(0.01)
    return [p.stdout.read().strip() for p in procs]


def test_no_running_window_means_no_delivery(qapp, name):
    from recast.ui.single import send_to_running

    assert send_to_running(["C:/x.png"]) is False


def test_launches_forward_their_paths_as_one_batch(qapp, name):
    from recast.ui.single import listen

    got = []
    server = listen(got.append)
    out = pump([launch(name, "send_to_running", f"C:/f{i}.png") for i in range(4)], lambda: got)
    assert out == ["True"] * 4 and sorted(p for b in got for p in b) == [Path(f"C:/f{i}.png") for i in range(4)]
    assert len(got) == 1  # one drop, not four
    server.close()


def test_empty_launch_just_raises_the_window(qapp, name):
    from recast.ui.single import listen

    got = []
    server = listen(got.append)
    assert pump([launch(name, "send_to_running")], lambda: got) == ["True"] and got == [[]]
    server.close()


def test_launches_at_the_same_moment_open_one_window(qapp, name):
    from recast.ui.single import forward_or_claim, listen

    first = forward_or_claim([])
    assert first is not None  # this launch owns the window
    procs = [launch(name, "forward_or_claim", f"C:/c{i}.png") for i in range(3)]
    time.sleep(0.5)  # the others start before the first window listens
    got = []
    server = listen(got.append)
    out = pump(procs, lambda: sum(len(b) for b in got) == 3)
    assert out == ["True"] * 3  # each forwarded (returned None) instead of opening a window
    assert sorted(p for b in got for p in b) == [Path(f"C:/c{i}.png") for i in range(3)]
    server.close()
    first.unlock()
