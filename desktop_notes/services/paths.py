"""Filesystem locations, including portable mode and a custom data folder."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings

APP_FOLDER_NAME = "Desktop Notes"
DATA_DIR_KEY = "general/data_dir"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def bundled_root() -> Path:
    """Directory holding data files shipped with the application."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def is_portable() -> bool:
    flag = os.environ.get("DESKTOP_NOTES_PORTABLE")
    if flag and flag.lower() in {"1", "true", "yes"}:
        return True
    return (app_dir() / "portable.flag").exists()


def _default_root() -> Path:
    if is_portable():
        return app_dir() / "data"
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / APP_FOLDER_NAME


def _env_override() -> Path | None:
    value = os.environ.get("DESKTOP_NOTES_DATA_DIR")
    if not value:
        return None
    return Path(value).expanduser().resolve()


def bootstrap_root() -> Path:
    """Settings location that remembers a user-chosen data folder.

    The override has to live outside the custom folder, otherwise the app
    could never find its way back to it on the next start.
    """
    override = _env_override()
    return override if override is not None else _default_root().resolve()


def read_data_dir_override(root: Path) -> Path | None:
    settings = Path(root) / "settings.ini"
    if not settings.exists():
        return None
    store = QSettings(str(settings), QSettings.Format.IniFormat)
    value = str(store.value(DATA_DIR_KEY, "") or "").strip()
    if not value:
        return None
    target = Path(value).expanduser()
    try:
        target = target.resolve()
        base = Path(root).resolve()
    except OSError:
        return None
    return target if target != base else None


def write_data_dir_override(root: Path, target: Path | None) -> None:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    store = QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat)
    if target is None:
        store.remove(DATA_DIR_KEY)
    else:
        store.setValue(DATA_DIR_KEY, str(Path(target).resolve()))
    store.sync()


def data_root() -> Path:
    override = _env_override()
    if override is not None:
        return override
    base = _default_root().resolve()
    custom = read_data_dir_override(base)
    if custom is not None and custom.is_dir():
        return custom
    return base


class AppPaths:
    def __init__(self, root: Path | None = None) -> None:
        if root is not None:
            self.root = Path(root).resolve()
            self.bootstrap: Path | None = None
        else:
            override = _env_override()
            if override is not None:
                self.root = override
                self.bootstrap = None
            else:
                base = _default_root().resolve()
                custom = read_data_dir_override(base)
                self.root = custom if custom is not None and custom.is_dir() else base
                self.bootstrap = base
        self.notebooks = self.root / "notebooks"
        self.trash = self.root / "trash"
        self.logs = self.root / "logs"
        self.cache = self.root / "cache"
        self.settings_file = self.root / "settings.ini"

    def ensure(self) -> None:
        for folder in (self.root, self.notebooks, self.trash, self.logs, self.cache):
            folder.mkdir(parents=True, exist_ok=True)

    @property
    def portable(self) -> bool:
        return is_portable()

    def display_path(self) -> str:
        return str(self.root)

    def save_data_override(self, target: Path | None) -> None:
        """Remember the folder used on the next start.

        Without a bootstrap root (environment override or explicit path) the
        choice cannot be persisted, which keeps tests and the portable
        environment isolated.
        """
        if self.bootstrap is None:
            return
        if target is not None and Path(target).resolve() == self.bootstrap:
            write_data_dir_override(self.bootstrap, None)
            return
        write_data_dir_override(self.bootstrap, target)


def migrate_data(current: AppPaths, target: Path) -> None:
    """Copy notes and trash into a new data folder without overwriting."""
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    fd, probe = tempfile.mkstemp(prefix=".write-", dir=str(target))
    os.close(fd)
    Path(probe).unlink(missing_ok=True)
    for name, pattern in (("notebooks", "*.dnb"), ("trash", "*.dnb")):
        source = current.root / name
        destination = target / name
        destination.mkdir(parents=True, exist_ok=True)
        if not source.is_dir():
            continue
        for item in source.glob(pattern):
            copy = destination / item.name
            if not copy.exists():
                shutil.copy2(item, copy)


def copy_settings(current: AppPaths, target: Path) -> None:
    """Carry preferences over to the new data folder."""
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    destination = target / "settings.ini"
    if current.settings_file.exists() and current.settings_file != destination:
        shutil.copy2(current.settings_file, destination)
