"""Typed application settings backed by an INI file."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QByteArray, QSettings

from desktop_notes.i18n import normalize_language, set_language

DEFAULTS: dict[str, Any] = {
    "general/language": "auto",
    "general/theme": "system",
    "general/autostart": False,
    "general/first_run": True,
    "general/start_minimized": False,
    "hotkeys/annotate": "Ctrl+Alt+D",
    "hotkeys/freeze": "Ctrl+Alt+F",
    "hotkeys/notebook": "Ctrl+Alt+N",
    "tool/color": "#E53935",
    "tool/pen_width": 3,
    "tool/highlighter_width": 18,
    "tool/eraser_width": 24,
    "tool/shape_width": 3,
    "tool/text_width": 3,
    "tool/laser_width": 8,
    "tool/eraser_mode": "pixel",
    "tool/last_tool": "pen",
    "toolbar/x": -1,
    "toolbar/y": -1,
    "toolbar/width": -1,
    "toolbar/height": -1,
    "annotation/toolbar_order": "",
    "notebook/geometry": QByteArray(),
    "notebook/splitter": QByteArray(),
    "notebook/last_id": "",
    "notebook/group": "",
    "notebook/groups": "",
    "editor/zoom": 1.0,
    "editor/dot_grid": True,
    "export/last_dir": "",
}


class AppSettings:
    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            self._settings = QSettings(QSettings.Format.IniFormat)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._settings = QSettings(str(path), QSettings.Format.IniFormat)
        self._language = normalize_language(str(self.get("general/language", "auto")))

    def get(self, key: str, default: Any = None) -> Any:
        fallback = DEFAULTS.get(key, default)
        return self._settings.value(key, fallback)

    def get_bool(self, key: str, default: bool | None = None) -> bool:
        fallback = DEFAULTS.get(key, default)
        value = self._settings.value(key, fallback)
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "on"}

    def get_int(self, key: str, default: int | None = None) -> int:
        try:
            return int(self._settings.value(key, DEFAULTS.get(key, default)))
        except (TypeError, ValueError):
            return int(DEFAULTS.get(key, default) or 0)

    def get_float(self, key: str, default: float | None = None) -> float:
        try:
            return float(self._settings.value(key, DEFAULTS.get(key, default)))
        except (TypeError, ValueError):
            return float(DEFAULTS.get(key, default) or 0.0)

    def set(self, key: str, value: Any) -> None:
        self._settings.setValue(key, value)

    def sync(self) -> None:
        self._settings.sync()

    def language(self) -> str:
        return self._language

    def apply_language(self) -> str:
        self._language = set_language(str(self.get("general/language", "auto")))
        return self._language

    def theme(self) -> str:
        value = str(self.get("general/theme", "system"))
        return value if value in {"system", "light", "dark"} else "system"

    def hotkeys(self) -> dict[str, str]:
        return {
            "annotate": str(self.get("hotkeys/annotate")),
            "freeze": str(self.get("hotkeys/freeze")),
            "notebook": str(self.get("hotkeys/notebook")),
        }

    def geometry(self, key: str) -> QByteArray:
        value = self._settings.value(key, QByteArray())
        if isinstance(value, QByteArray):
            return value
        return QByteArray()

    def set_geometry(self, key: str, value: QByteArray) -> None:
        self._settings.setValue(key, value)

    def last_export_dir(self) -> str:
        return str(self.get("export/last_dir", ""))

    def set_last_export_dir(self, folder: str) -> None:
        self.set("export/last_dir", folder)
        self.sync()

    def open_settings_file(self) -> Path | None:
        filename = self._settings.fileName()
        return Path(filename) if filename else None
