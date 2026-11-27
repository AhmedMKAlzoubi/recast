"""Office documents via Microsoft Office COM (own hidden instance), or LibreOffice headless as fallback."""
from __future__ import annotations

import csv
import io
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

from ..registry import Options, converter, ext_of, register_finalizer
from ..tools import office_backend, soffice_path

WORD_EXTS = ("docx", "doc", "rtf", "odt")
SLIDE_EXTS = ("pptx", "ppt", "odp")
SHEET_EXTS = ("xlsx", "xls", "ods")
_NO_PASS = "convertr-no-pass"  # wrong dummy password: protected files raise instead of prompting
_WD_PDF, _WD_DOCX, _PP_PDF, _XL_PDF = 17, 16, 32, 0
_EXE = {"Word.Application": "WINWORD.EXE", "Excel.Application": "EXCEL.EXE", "PowerPoint.Application": "POWERPNT.EXE"}
TIMEOUT_S = 300.0  # per document; a stalled Office instance (hidden dialog, offline printer) is stopped after this
_local = threading.local()


def _pids(exe: str) -> set[int]:
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/FO", "CSV", "/NH"], capture_output=True,
                         text=True, errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return {int(row[1]) for row in csv.reader(io.StringIO(out)) if len(row) > 1 and row[1].isdigit()}


_HINT = {"Excel.Application": " — Excel can stall when the default printer is offline; setting "
                                "'Microsoft Print to PDF' as the default printer usually fixes it"}
_stalled: set[str] = set()  # apps that stalled in this batch: the rest of their files fail fast


def _alive(app) -> bool:
    try:
        app.Name
        return True
    except Exception:  # noqa: BLE001 — RPC server gone: crashed, or closed by the user
        return False


def _app(progid: str):
    """A hidden Office instance for this thread, plus its process id when we started it ourselves.

    PowerPoint only ever runs one instance, so DispatchEx may hand back the user's own PowerPoint.
    Then no new process appears, pid is None, and we never change its settings, stop it or quit it.
    """
    apps = getattr(_local, "apps", None)
    if apps is None:
        import pythoncom

        pythoncom.CoInitialize()
        apps = _local.apps = {}
    if progid in apps and not _alive(apps[progid][0]):
        apps.pop(progid)  # replace a dead instance so one crash doesn't fail every later file
    if progid not in apps:
        import win32com.client

        before = _pids(_EXE[progid])
        app = win32com.client.DispatchEx(progid)  # separate instance: never touches the user's open documents
        new = _pids(_EXE[progid]) - before
        pid = new.pop() if len(new) == 1 else None
        if pid is not None:
            if progid == "PowerPoint.Application":
                app.DisplayAlerts = 1  # ppAlertsNone; PowerPoint cannot be hidden, decks open WithWindow=False
            else:
                app.Visible = False
                app.DisplayAlerts = 0
        apps[progid] = (app, pid)
    return apps[progid][0]


def _guarded(progid: str, work) -> None:
    name = progid.split(".")[0]
    if progid in _stalled:
        raise TimeoutError(f"skipped: {name} stalled earlier in this batch{_HINT.get(progid, '')}")
    app = _app(progid)
    pid = _local.apps[progid][1]
    killed = threading.Event()

    def stop():
        if pid is not None:
            killed.set()
            os.kill(pid, signal.SIGTERM)  # our own instance only

    timer = threading.Timer(TIMEOUT_S, stop)
    timer.start()
    try:
        work(app)
    except Exception as e:
        if killed.is_set():
            _local.apps.pop(progid, None)
            if progid in _HINT:
                _stalled.add(progid)
            raise TimeoutError(f"{name} did not finish within {TIMEOUT_S:g} s and was stopped{_HINT.get(progid, '')}") from e
        raise
    finally:
        timer.cancel()


def close_apps() -> None:
    for progid, (app, pid) in getattr(_local, "apps", {}).items():
        if pid is None:
            continue  # not ours (the user's PowerPoint): leave it running
        try:
            if progid == "PowerPoint.Application" and app.Presentations.Count:
                continue  # the user opened a deck in it meanwhile
            app.Quit()
        except Exception:  # noqa: BLE001 — already gone
            pass
    _local.apps = {}
    _stalled.clear()


register_finalizer("office", close_apps)


def _word(src: Path, dst: Path) -> None:
    def work(app):
        doc = app.Documents.Open(str(src), ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False,
                                 PasswordDocument=_NO_PASS, Visible=False)
        try:
            if ext_of(dst) == "pdf":
                doc.ExportAsFixedFormat(OutputFileName=str(dst), ExportFormat=_WD_PDF, OpenAfterExport=False,
                                        OptimizeFor=0, CreateBookmarks=1)
            else:
                doc.SaveAs2(str(dst), FileFormat=_WD_DOCX)
        finally:
            doc.Close(SaveChanges=0)

    _guarded("Word.Application", work)


def _powerpoint(src: Path, dst: Path) -> None:
    def work(app):
        # Work on a copy: if the user has this deck open, PowerPoint would hand back (and we'd close) their copy.
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / src.name
            shutil.copy2(src, copy)
            # "file::password::" makes a protected deck fail at once instead of showing a password prompt
            pres = app.Presentations.Open(f"{copy}::{_NO_PASS}::", ReadOnly=True, Untitled=False, WithWindow=False)
            try:
                pres.SaveAs(str(dst), _PP_PDF)
            finally:
                pres.Close()

    _guarded("PowerPoint.Application", work)


def _excel(src: Path, dst: Path) -> None:
    def work(app):
        wb = app.Workbooks.Open(str(src), UpdateLinks=0, ReadOnly=True, Password=_NO_PASS)
        try:
            wb.ExportAsFixedFormat(_XL_PDF, str(dst))
        finally:
            wb.Close(False)

    _guarded("Excel.Application", work)


def _libreoffice(src: Path, dst: Path) -> None:
    soffice = soffice_path()
    if soffice is None:
        raise RuntimeError("needs Microsoft Office or LibreOffice")
    out = ext_of(dst)
    with tempfile.TemporaryDirectory() as tmp:
        args = [str(soffice), f"-env:UserInstallation={Path(tmp, 'profile').as_uri()}", "--headless"]
        if ext_of(src) == "pdf":
            args.append("--infilter=writer_pdf_import")
        args += ["--convert-to", "pdf" if out == "pdf" else "docx:MS Word 2007 XML", "--outdir", tmp, str(src)]
        r = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=300,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        produced = Path(tmp) / f"{src.stem}.{out}"
        if not produced.exists():
            raise RuntimeError(f"LibreOffice could not convert this file: {r.stderr.strip()[-300:]}")
        shutil.move(produced, dst)


def to_pdf(src: Path, dst: Path) -> None:
    src, dst = src.resolve(), dst.resolve()
    backend = office_backend()
    if backend is None:
        raise RuntimeError("needs Microsoft Office or LibreOffice")
    if backend == "libreoffice":
        return _libreoffice(src, dst)
    e = ext_of(src)
    (_powerpoint if e in SLIDE_EXTS else _excel if e in SHEET_EXTS else _word)(src, dst)


@converter(WORD_EXTS, ["pdf"], lane="office", needs=("office",))
@converter(("doc", "rtf", "odt", "pdf"), ["docx"], lane="office", needs=("office",))
@converter(SLIDE_EXTS, ["pdf"], lane="office", needs=("office",))
@converter(SHEET_EXTS, ["pdf"], lane="office", needs=("office",))
def office_convert(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    src, dst = srcs[0].resolve(), dst.resolve()
    if ext_of(dst) == "pdf":
        to_pdf(src, dst)
    elif office_backend() == "msoffice":
        _word(src, dst)
    else:
        _libreoffice(src, dst)
    return []
