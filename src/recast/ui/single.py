"""One Recast window at a time: a second launch hands its paths to the open window and exits.

Windows starts one process per file selected in Explorer ("Convert with Recast" on 20 files = 20 launches), so
paths that arrive close together are gathered into one drop."""
from __future__ import annotations

import getpass
import tempfile
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SERVER_NAME = "recast-" + getpass.getuser()
CONNECT_MS = 1500
BATCH_MS = 300


def send_to_running(paths: list[str]) -> bool:
    """True if a running Recast took the paths (an empty list just brings its window forward)."""
    deadline = time.monotonic() + CONNECT_MS / 1000
    while True:  # the pipe is busy for a moment after each launch it accepts: retry
        sock = QLocalSocket()
        sock.connectToServer(SERVER_NAME)
        if sock.waitForConnected(100):
            break
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    sock.write(("\n".join(paths) + "\n\n").encode("utf-8"))  # blank line = end of message
    sock.waitForBytesWritten(CONNECT_MS)  # False when the pipe took it all at once, so check what is left
    ok = sock.bytesToWrite() == 0
    sock.disconnectFromServer()
    if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
        sock.waitForDisconnected(CONNECT_MS)
    return ok


def forward_or_claim(paths: list[str], wait_s: float = 10.0) -> QLockFile | None:
    """The first launch gets a held lock (it opens the window); a later one forwards its paths and gets None.

    Launches that start together (Explorer opens one per selected file) wait for the first window to listen."""
    lock = QLockFile(str(Path(tempfile.gettempdir()) / f"{SERVER_NAME}.lock"))
    lock.setStaleLockTime(0)  # stale only when its process is gone, never by age
    if lock.tryLock(0):
        return lock
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if send_to_running(paths):
            return None
        if lock.tryLock(0):  # the other launch died before opening its window
            return lock
    lock.tryLock(0)
    return lock if lock.isLocked() else None


def listen(on_paths: Callable[[list[Path]], None]) -> QLocalServer:
    """Serve SERVER_NAME; `on_paths` gets each batch of forwarded paths (an empty batch: just show the window)."""
    server = QLocalServer()
    if not server.listen(SERVER_NAME):  # a leftover from a crashed run: clear it and try again
        QLocalServer.removeServer(SERVER_NAME)
        server.listen(SERVER_NAME)
    batch: list[Path] = []
    timer = QTimer(server, singleShot=True, interval=BATCH_MS)

    def flush():
        got = list(dict.fromkeys(batch))
        batch.clear()
        on_paths(got)

    timer.timeout.connect(flush)

    def accept():
        sock = server.nextPendingConnection()
        buf = bytearray()

        def read():
            buf.extend(bytes(sock.readAll()))
            if buf.endswith(b"\n\n"):
                batch.extend(Path(line) for line in buf.decode("utf-8").splitlines() if line.strip())
                buf.clear()
                timer.start()  # restarts: launches that keep arriving join the same batch

        sock.readyRead.connect(read)
        sock.disconnected.connect(read)  # the socket belongs to the server, which frees it
        read()  # what arrived before readyRead was connected

    server.newConnection.connect(accept)
    return server
