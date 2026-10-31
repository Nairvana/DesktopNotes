from __future__ import annotations

from PySide6.QtCore import QByteArray

from desktop_notes.i18n import current_language, normalize_language, set_language, tr
from desktop_notes.services.settings import DEFAULTS, AppSettings


def test_defaults(settings):
    assert settings.get("hotkeys/annotate") == "Ctrl+Alt+D"
    assert settings.get_bool("general/first_run") is True
    assert settings.get_int("tool/pen_width") == 3
    assert settings.get_float("editor/zoom") == 1.0
    assert settings.get("tool/eraser_mode") == "pixel"
    assert settings.theme() == "system"
    assert settings.hotkeys() == {
        "annotate": "Ctrl+Alt+D",
        "freeze": "Ctrl+Alt+F",
        "notebook": "Ctrl+Alt+N",
    }
    assert settings.language() in {"en", "zh_CN"}


def test_writes_and_typed_reads(settings):
    settings.set("general/theme", "dark")
    settings.set("general/autostart", "yes")
    settings.set("tool/pen_width", "12")
    settings.set("editor/zoom", "1.5")
    settings.sync()

    reloaded = AppSettings(settings.open_settings_file())
    assert reloaded.theme() == "dark"
    assert reloaded.get_bool("general/autostart") is True
    assert reloaded.get_int("tool/pen_width") == 12
    assert reloaded.get_float("editor/zoom") == 1.5


def test_invalid_values_fall_back(settings):
    settings.set("general/theme", "neon")
    settings.set("tool/pen_width", "not-a-number")
    settings.set("editor/zoom", "")
    assert settings.theme() == "system"
    assert settings.get_int("tool/pen_width") == DEFAULTS["tool/pen_width"]
    assert settings.get_float("editor/zoom") == DEFAULTS["editor/zoom"]


def test_geometry_round_trip(settings):
    blob = QByteArray(b"geometry-blob")
    settings.set_geometry("notebook/geometry", blob)
    assert settings.geometry("notebook/geometry") == blob
    settings.set("notebook/geometry", "not-bytes")
    assert settings.geometry("notebook/geometry").isEmpty()


def test_language_switching():
    assert normalize_language("zh") == "zh_CN"
    assert normalize_language("en") == "en"
    assert set_language("zh") == "zh_CN"
    assert current_language() == "zh_CN"
    assert tr("Pen") == "画笔"
    set_language("en")
    assert tr("Pen") == "Pen"
    assert tr("Unknown key") == "Unknown key"


def test_last_export_dir(settings, tmp_path):
    settings.set_last_export_dir(str(tmp_path))
    reloaded = AppSettings(settings.open_settings_file())
    assert reloaded.last_export_dir() == str(tmp_path)
