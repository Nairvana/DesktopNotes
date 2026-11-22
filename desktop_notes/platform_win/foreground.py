"""Report whether another application owns the foreground window."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from ctypes import wintypes

from PySide6.QtGui import QGuiApplication

logger = logging.getLogger("desktop_notes.foreground")


def foreground_is_external() -> bool | None:
    """True when a different process is in front, None when that cannot be known."""
    if sys.platform != "win32" or QGuiApplication.platformName().lower() != "windows":
        return None
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(int(hwnd)), ctypes.byref(pid))
        if not pid.value:
            return None
        return pid.value != os.getpid()
    except Exception:
        logger.exception("Could not read the foreground window")
        return None
