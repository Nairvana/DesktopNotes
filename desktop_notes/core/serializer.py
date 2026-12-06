"""Reading and writing the .dnb note package.

A note is a ZIP archive containing a small manifest, the vector document and a
thumbnail. Writes are atomic so a crash cannot leave a half-written note.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage

from desktop_notes.core.model import Document, Stroke
from desktop_notes.core.note import Note
from desktop_notes.core.tools import Tool
from desktop_notes.version import APP_NAME, __version__

SCHEMA_VERSION = 2
MANIFEST_NAME = "manifest.json"
DOCUMENT_NAME = "document.json"
THUMBNAIL_NAME = "thumbnail.png"
BACKGROUND_NAME = "background.png"
MAX_MEMBER_BYTES = 30 * 1024 * 1024
MAX_TOTAL_BYTES = 80 * 1024 * 1024


class DocumentError(Exception):
    """Raised when a note file cannot be read or is not a valid note."""


def _color_to_text(color: QColor) -> str:
    return color.name(QColor.NameFormat.HexArgb)


def stroke_to_dict(stroke: Stroke) -> dict[str, Any]:
    data: dict[str, Any] = {
        "tool": stroke.tool.value,
        "color": _color_to_text(stroke.color),
        "width": round(float(stroke.width), 3),
        "points": [[round(p.x(), 3), round(p.y(), 3)] for p in stroke.points],
    }
    if stroke.opacity != 1.0:
        data["opacity"] = round(float(stroke.opacity), 3)
    if stroke.text:
        data["text"] = stroke.text
    if stroke.font_size:
        data["font_size"] = round(float(stroke.font_size), 3)
    return data


def stroke_from_dict(data: dict[str, Any]) -> Stroke:
    try:
        tool = Tool(str(data["tool"]))
    except (KeyError, ValueError) as exc:
        raise DocumentError(f"Unknown stroke tool: {data.get('tool')!r}") from exc
    points_raw = data.get("points") or []
    if not isinstance(points_raw, list):
        raise DocumentError("Stroke points must be a list")
    points = []
    try:
        from PySide6.QtCore import QPointF

        for point in points_raw:
            if not isinstance(point, (list, tuple)) or len(point) < 2:
                raise ValueError("bad point")
            points.append(QPointF(float(point[0]), float(point[1])))
    except (TypeError, ValueError) as exc:
        raise DocumentError("Stroke contains an invalid point") from exc
    if not points:
        raise DocumentError("Stroke has no points")
    color = QColor(str(data.get("color", "#ffe53935")))
    if not color.isValid():
        color = QColor("#E53935")
    try:
        width = max(0.5, float(data.get("width", 3.0)))
        opacity = max(0.0, min(1.0, float(data.get("opacity", 1.0))))
        font_size = max(0.0, float(data.get("font_size", 0.0)))
    except (TypeError, ValueError) as exc:
        raise DocumentError("Stroke has invalid numeric attributes") from exc
    text = str(data.get("text", ""))
    if tool is Tool.TEXT and not text:
        raise DocumentError("Text stroke has no text")
    return Stroke(
        tool=tool,
        color=color,
        width=width,
        points=points,
        opacity=opacity,
        text=text,
        font_size=font_size,
    )


def document_to_dict(document: Document) -> dict[str, Any]:
    return {
        "schema": SCHEMA_VERSION,
        "width": document.width,
        "height": document.height,
        "strokes": [stroke_to_dict(stroke) for stroke in document.strokes],
    }


def document_from_dict(data: dict[str, Any]) -> Document:
    if not isinstance(data, dict):
        raise DocumentError("Document must be a JSON object")
    schema = int(data.get("schema", 1))
    if schema > SCHEMA_VERSION:
        raise DocumentError(f"Unsupported document schema: {schema}")
    try:
        width = float(data.get("width", 0.0))
        height = float(data.get("height", 0.0))
    except (TypeError, ValueError) as exc:
        raise DocumentError("Document has invalid dimensions") from exc
    document = Document(width, height)
    for raw in data.get("strokes", []):
        if not isinstance(raw, dict):
            raise DocumentError("Stroke entry must be an object")
        document.add(stroke_from_dict(raw))
    return document


def _image_to_png_bytes(image: QImage | None) -> bytes | None:
    if image is None or image.isNull():
        return None
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        return None
    return bytes(buffer.data())


def _png_bytes_to_image(data: bytes | None) -> QImage | None:
    if not data:
        return None
    image = QImage()
    if not image.loadFromData(QByteArray(data), "PNG"):
        return None
    return image


def _check_zip_members(archive: zipfile.ZipFile) -> None:
    total = 0
    for info in archive.infolist():
        if info.file_size > MAX_MEMBER_BYTES:
            raise DocumentError("Note contains an oversized member")
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise DocumentError("Note is too large")
        if info.filename.startswith("/") or ".." in Path(info.filename).parts:
            raise DocumentError("Note contains an unsafe path")


def _background_png(image: QImage | None) -> bytes | None:
    if image is None or image.isNull():
        return None
    if image.devicePixelRatio() != 1.0:
        image = image.copy()
        image.setDevicePixelRatio(1.0)
    return _image_to_png_bytes(image)


def save_note(note: Note, path: Path, thumbnail: QImage | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": SCHEMA_VERSION,
        "app": APP_NAME,
        "app_version": __version__,
        "id": note.id,
        "title": note.title,
        "created": note.created.isoformat(),
        "modified": note.modified.isoformat(),
        "page_width": note.page_width,
        "page_height": note.page_height,
        "group": note.group,
        "has_background": note.background is not None and not note.background.isNull(),
    }
    document = document_to_dict(note.document)
    png = _image_to_png_bytes(thumbnail)
    background = _background_png(note.background)

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.stem}-", suffix=".tmp", dir=str(path.parent)
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2))
            archive.writestr(DOCUMENT_NAME, json.dumps(document, ensure_ascii=False))
            if png:
                archive.writestr(THUMBNAIL_NAME, png)
            if background:
                archive.writestr(BACKGROUND_NAME, background)
        with open(temp_path, "rb+") as handle:
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        note.path = path
    finally:
        with contextlib.suppress(OSError):
            temp_path.unlink(missing_ok=True)


def _read_json(archive: zipfile.ZipFile, name: str) -> dict[str, Any]:
    try:
        raw = archive.read(name)
    except KeyError as exc:
        raise DocumentError(f"Note is missing {name}") from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DocumentError(f"Note contains invalid {name}") from exc
    if not isinstance(data, dict):
        raise DocumentError(f"Note contains invalid {name}")
    return data


def read_manifest(path: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(path) as archive:
            _check_zip_members(archive)
            return _read_json(archive, MANIFEST_NAME)
    except (OSError, zipfile.BadZipFile) as exc:
        raise DocumentError(f"Could not open note: {path.name}") from exc


def update_manifest(path: Path, updates: dict[str, Any]) -> None:
    """Rewrite selected manifest keys without touching the document or dates."""
    try:
        with zipfile.ZipFile(path) as archive:
            _check_zip_members(archive)
            members = {name: archive.read(name) for name in archive.namelist()}
    except (OSError, zipfile.BadZipFile) as exc:
        raise DocumentError(f"Could not open note: {path.name}") from exc
    manifest = json.loads(members[MANIFEST_NAME].decode("utf-8"))
    if not isinstance(manifest, dict):
        raise DocumentError(f"Note contains invalid {MANIFEST_NAME}")
    manifest.update(updates)
    members[MANIFEST_NAME] = json.dumps(
        manifest, ensure_ascii=False, indent=2
    ).encode("utf-8")

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.stem}-", suffix=".tmp", dir=str(path.parent)
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in members.items():
                archive.writestr(name, data)
        os.replace(temp_path, path)
    finally:
        with contextlib.suppress(OSError):
            temp_path.unlink(missing_ok=True)


def read_thumbnail(path: Path) -> QImage | None:
    try:
        with zipfile.ZipFile(path) as archive:
            _check_zip_members(archive)
            if THUMBNAIL_NAME not in archive.namelist():
                return None
            return _png_bytes_to_image(archive.read(THUMBNAIL_NAME))
    except (OSError, zipfile.BadZipFile):
        return None


def load_note(path: Path) -> Note:
    try:
        with zipfile.ZipFile(path) as archive:
            _check_zip_members(archive)
            manifest = _read_json(archive, MANIFEST_NAME)
            document_data = _read_json(archive, DOCUMENT_NAME)
            thumbnail = None
            if THUMBNAIL_NAME in archive.namelist():
                thumbnail = _png_bytes_to_image(archive.read(THUMBNAIL_NAME))
            background = None
            if BACKGROUND_NAME in archive.namelist():
                background = _png_bytes_to_image(archive.read(BACKGROUND_NAME))
    except (OSError, zipfile.BadZipFile) as exc:
        raise DocumentError(f"Could not open note: {path.name}") from exc

    schema = int(manifest.get("schema", 1))
    if schema > SCHEMA_VERSION:
        raise DocumentError(f"Unsupported note schema: {schema}")
    document = document_from_dict(document_data)
    try:
        created = datetime.fromisoformat(str(manifest.get("created")))
        modified = datetime.fromisoformat(str(manifest.get("modified")))
    except (TypeError, ValueError):
        created = modified = datetime.now().replace(microsecond=0)
    width = float(manifest.get("page_width", 1920.0))
    height = float(manifest.get("page_height", 1080.0))
    if document.width <= 0:
        document.width = width
    if document.height <= 0:
        document.height = height
    note = Note(
        id=str(manifest.get("id") or path.stem),
        title=str(manifest.get("title") or "Untitled note"),
        created=created,
        modified=modified,
        document=document,
        page_width=width,
        page_height=height,
        group=str(manifest.get("group") or ""),
        path=path,
        thumbnail=thumbnail,
        background=background,
    )
    return note
