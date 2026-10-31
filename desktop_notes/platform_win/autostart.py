"""Per-user autostart via HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run."""

from __future__ import annotations

import contextlib
import logging
import sys
from pathlib import Path

logger = logging.getLogger("desktop_notes.autostart")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Desktop Notes"
CREATE_NO_WINDOW = 0x08000000


def startup_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --silent'
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    executable = pythonw if pythonw.exists() else python
    main_py = Path(__file__).resolve().parents[2] / "main.py"
    return f'"{executable}" "{main_py}" --silent'


def is_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
            return True
    except FileNotFoundError:
        return False
    except OSError:
        logger.exception("Could not read autostart setting")
        return False


def set_enabled(enabled: bool) -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if enabled:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, startup_command())
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(key, VALUE_NAME)
        return True
    except OSError:
        logger.exception("Could not update autostart setting")
        return False


def launch_command_for_tests() -> str:
    return startup_command()


__all__ = ["is_enabled", "set_enabled", "startup_command", "launch_command_for_tests"]
