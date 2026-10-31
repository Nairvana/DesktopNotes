"""SVG icon loading with runtime recolouring."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QSize
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

RESOURCES = Path(__file__).resolve().parents[1] / "resources"
ICON_DIR = RESOURCES / "icons"

_DEFAULT_COLOR = "#E8EAED"
_DISABLED_COLOR = "#6B7280"
_icon_cache: dict[tuple[str, str, int], QIcon] = {}
_pixmap_cache: dict[tuple[str, str, int, float], QPixmap] = {}


def _svg_data(name: str, color: QColor) -> bytes:
    path = ICON_DIR / f"{name}.svg"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return b""
    return text.replace("currentColor", color.name()).encode("utf-8")


def pixmap(name: str, color: str | QColor = _DEFAULT_COLOR, size: int = 20, dpr: float = 2.0) -> QPixmap:
    tone = QColor(color) if not isinstance(color, QColor) else QColor(color)
    key = (name, tone.name(), size, dpr)
    cached = _pixmap_cache.get(key)
    if cached is not None:
        return cached
    data = _svg_data(name, tone)
    image = QImage(int(size * dpr), int(size * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    if data:
        renderer = QSvgRenderer(QByteArray(data))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(painter)
        painter.end()
    image.setDevicePixelRatio(dpr)
    result = QPixmap.fromImage(image)
    _pixmap_cache[key] = result
    return result


def icon(name: str, color: str | QColor = _DEFAULT_COLOR, size: int = 20) -> QIcon:
    tone = QColor(color) if not isinstance(color, QColor) else QColor(color)
    key = (name, tone.name(), size)
    cached = _icon_cache.get(key)
    if cached is not None:
        return cached
    result = QIcon()
    result.addPixmap(pixmap(name, tone, size), QIcon.Mode.Normal, QIcon.State.Off)
    result.addPixmap(pixmap(name, tone, size), QIcon.Mode.Active, QIcon.State.Off)
    result.addPixmap(pixmap(name, tone, size), QIcon.Mode.Selected, QIcon.State.Off)
    result.addPixmap(pixmap(name, _DISABLED_COLOR, size), QIcon.Mode.Disabled, QIcon.State.Off)
    _icon_cache[key] = result
    return result


def app_icon() -> QIcon:
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        file = RESOURCES / f"app_{size}.png"
        if file.exists():
            result.addFile(str(file), QSize(size, size))
    ico = RESOURCES / "app.ico"
    if ico.exists():
        result.addFile(str(ico))
    return result
