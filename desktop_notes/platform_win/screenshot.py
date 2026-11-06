"""Screen capture helpers built on Qt."""

from __future__ import annotations

import ctypes
import logging
import sys

from PySide6.QtGui import QGuiApplication, QPixmap, QScreen

logger = logging.getLogger("desktop_notes.screenshot")


def flush_compositor() -> None:
    """Wait until DWM has composed the latest window updates."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.dwmapi.DwmFlush()
    except (AttributeError, OSError):
        logger.debug("DwmFlush is not available", exc_info=True)


def capture_screen(screen: QScreen) -> QPixmap:
    try:
        flush_compositor()
        pixmap = screen.grabWindow(0)
    except Exception:
        logger.exception("Screen capture failed for %s", screen.name())
        return QPixmap()
    if pixmap.isNull():
        logger.warning("Screen capture returned an empty image for %s", screen.name())
    return pixmap


def capture_all() -> dict[str, QPixmap]:
    result: dict[str, QPixmap] = {}
    for index, screen in enumerate(QGuiApplication.screens()):
        key = _screen_key(screen, index)
        result[key] = capture_screen(screen)
    return result


def _screen_key(screen: QScreen, index: int) -> str:
    return f"{screen.name() or 'screen'}-{index}"


def screen_key(screen: QScreen) -> str:
    screens = QGuiApplication.screens()
    try:
        index = screens.index(screen)
    except ValueError:
        index = 0
    return _screen_key(screen, index)


def capture_screen_set(screens: list[QScreen]) -> dict[str, QPixmap]:
    result: dict[str, QPixmap] = {}
    for index, screen in enumerate(screens):
        result[_screen_key(screen, index)] = capture_screen(screen)
    return result
