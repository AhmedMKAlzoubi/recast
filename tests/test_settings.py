def test_old_settings_are_copied_once(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings

    from recast.ui import settings as st

    monkeypatch.setattr(st, "_old", lambda: QSettings(str(tmp_path / "old.ini"), QSettings.Format.IniFormat))
    monkeypatch.setattr(st, "_new", lambda: QSettings(str(tmp_path / "new.ini"), QSettings.Format.IniFormat))
    old = st._old()
    old.setValue("target/pdf", "docx-clean")
    old.setValue("pace/page", 1.6)
    old.sync()
    s = st.open_settings()
    assert s.value("target/pdf") == "docx-clean" and float(s.value("pace/page")) == 1.6
    s.setValue("target/pdf", "md")
    s.sync()
    assert st.open_settings().value("target/pdf") == "md"  # not copied again
