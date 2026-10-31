from __future__ import annotations

from desktop_notes.services.paths import (
    AppPaths,
    bundled_root,
    copy_settings,
    data_root,
    is_portable,
    migrate_data,
    read_data_dir_override,
    write_data_dir_override,
)


def test_bundled_root_has_notices():
    root = bundled_root()
    notices = root / "docs" / "THIRD_PARTY_NOTICES.md"
    eula = root / "docs" / "EULA.txt"
    assert notices.is_file()
    assert eula.is_file()
    text = notices.read_text(encoding="utf-8")
    assert "PySide6" in text
    assert "LGPL" in text


def test_data_root_override(monkeypatch, tmp_path):
    target = tmp_path / "custom data"
    monkeypatch.setenv("DESKTOP_NOTES_DATA_DIR", str(target))
    assert data_root() == target.resolve()


def test_portable_flag(monkeypatch, tmp_path):
    monkeypatch.delenv("DESKTOP_NOTES_DATA_DIR", raising=False)
    monkeypatch.setenv("DESKTOP_NOTES_PORTABLE", "1")
    assert is_portable()
    paths = AppPaths(tmp_path / "data")
    assert paths.root == (tmp_path / "data").resolve()


def test_app_paths_layout(tmp_path):
    paths = AppPaths(tmp_path / "data")
    paths.ensure()
    for folder in (paths.notebooks, paths.trash, paths.logs, paths.cache):
        assert folder.is_dir()
    assert paths.settings_file.parent == paths.root


def test_data_dir_override_round_trip(tmp_path):
    base = tmp_path / "base"
    target = tmp_path / "custom"
    target.mkdir()
    write_data_dir_override(base, target)
    assert read_data_dir_override(base) == target.resolve()
    write_data_dir_override(base, base)
    assert read_data_dir_override(base) is None
    write_data_dir_override(base, target)
    write_data_dir_override(base, None)
    assert read_data_dir_override(base) is None


def test_app_paths_follows_saved_override(monkeypatch, tmp_path):
    monkeypatch.delenv("DESKTOP_NOTES_DATA_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    base = AppPaths()
    assert base.root == (tmp_path / "appdata" / "Desktop Notes").resolve()
    assert base.bootstrap == base.root
    base.ensure()

    target = tmp_path / "notes"
    target.mkdir()
    base.save_data_override(target)
    assert AppPaths().root == target.resolve()
    assert data_root() == target.resolve()

    base.save_data_override(None)
    assert AppPaths().root == base.root


def test_migrate_data_copies_notes_and_settings(tmp_path):
    current = AppPaths(tmp_path / "current")
    current.ensure()
    (current.notebooks / "one.dnb").write_bytes(b"note")
    current.settings_file.write_text("[general]\ntheme=dark\n", encoding="utf-8")

    target = tmp_path / "target"
    migrate_data(current, target)
    copy_settings(current, target)
    assert (target / "notebooks" / "one.dnb").read_bytes() == b"note"
    assert "theme=dark" in (target / "settings.ini").read_text(encoding="utf-8")

    # Existing notes are never overwritten.
    (target / "notebooks" / "one.dnb").write_bytes(b"changed")
    migrate_data(current, target)
    assert (target / "notebooks" / "one.dnb").read_bytes() == b"changed"
