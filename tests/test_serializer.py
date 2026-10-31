from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage

from desktop_notes.core.model import Stroke
from desktop_notes.core.note import Note
from desktop_notes.core.serializer import (
    BACKGROUND_NAME,
    DOCUMENT_NAME,
    MANIFEST_NAME,
    THUMBNAIL_NAME,
    DocumentError,
    load_note,
    read_manifest,
    read_thumbnail,
    save_note,
)
from desktop_notes.core.tools import Tool

pytestmark = pytest.mark.usefixtures("qapp")


def make_note() -> Note:
    note = Note.new("Round trip")
    note.document.add(
        Stroke(
            tool=Tool.PEN,
            color=QColor("#336699"),
            width=4.5,
            points=[QPointF(10, 10), QPointF(20.25, 40.75)],
        )
    )
    note.document.add(
        Stroke(
            tool=Tool.TEXT,
            color=QColor("#000000"),
            points=[QPointF(50, 60)],
            text="Hello",
            font_size=18,
        )
    )
    note.document.add(
        Stroke(
            tool=Tool.HIGHLIGHTER,
            color=QColor("#FFEB3B"),
            width=20,
            points=[QPointF(0, 0), QPointF(100, 0)],
            opacity=0.5,
        )
    )
    return note


def test_note_round_trip(tmp_path):
    note = make_note()
    target = tmp_path / "note.dnb"
    thumbnail = QImage(64, 36, QImage.Format.Format_ARGB32_Premultiplied)
    thumbnail.fill(QColor("#FFFFFF"))
    save_note(note, target, thumbnail)
    assert target.exists()
    assert not list(tmp_path.glob(".*.tmp"))

    loaded = load_note(target)
    assert loaded.id == note.id
    assert loaded.title == "Round trip"
    assert loaded.page_width == 1920
    assert len(loaded.document.strokes) == 3
    loaded_pen = loaded.document.strokes[0]
    assert loaded_pen.tool is Tool.PEN
    assert loaded_pen.color.name() == "#336699"
    assert loaded_pen.points[1].x() == pytest.approx(20.25)
    assert loaded.document.strokes[1].text == "Hello"
    assert loaded.document.strokes[2].opacity == pytest.approx(0.5)
    assert loaded.thumbnail is not None and not loaded.thumbnail.isNull()

    manifest = read_manifest(target)
    assert manifest["title"] == "Round trip"
    thumb = read_thumbnail(target)
    assert thumb is not None and thumb.width() == 64


def test_background_round_trip(tmp_path):
    note = make_note()
    background = QImage(120, 80, QImage.Format.Format_ARGB32_Premultiplied)
    background.fill(QColor("#203040"))
    background.setDevicePixelRatio(1.25)
    note.background = background
    target = tmp_path / "screen.dnb"
    save_note(note, target)

    with zipfile.ZipFile(target) as archive:
        assert BACKGROUND_NAME in archive.namelist()
    assert read_manifest(target)["has_background"] is True

    loaded = load_note(target)
    assert loaded.background is not None
    assert loaded.background.size().width() == 120
    assert loaded.background.size().height() == 80
    assert loaded.background.pixelColor(10, 10).name() == "#203040"
    assert loaded.thumbnail is None


def test_missing_thumbnail_returns_none(tmp_path):
    note = make_note()
    target = tmp_path / "plain.dnb"
    save_note(note, target)
    assert read_thumbnail(target) is None
    with zipfile.ZipFile(target) as archive:
        assert THUMBNAIL_NAME not in archive.namelist()


def write_archive(path: Path, entries: dict[str, str]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)


def test_invalid_files_raise_document_error(tmp_path):
    broken = tmp_path / "broken.dnb"
    broken.write_bytes(b"not a zip")
    with pytest.raises(DocumentError):
        load_note(broken)

    missing = tmp_path / "missing.dnb"
    write_archive(missing, {MANIFEST_NAME: json.dumps({"schema": 1})})
    with pytest.raises(DocumentError):
        load_note(missing)

    bad_json = tmp_path / "bad-json.dnb"
    write_archive(bad_json, {MANIFEST_NAME: "{", DOCUMENT_NAME: "{}"})
    with pytest.raises(DocumentError):
        load_note(bad_json)


def test_newer_schema_is_rejected(tmp_path):
    target = tmp_path / "future.dnb"
    write_archive(
        target,
        {
            MANIFEST_NAME: json.dumps({"schema": 99}),
            DOCUMENT_NAME: json.dumps({"schema": 1, "strokes": []}),
        },
    )
    with pytest.raises(DocumentError):
        load_note(target)


def test_unsafe_zip_path_is_rejected(tmp_path):
    target = tmp_path / "unsafe.dnb"
    write_archive(
        target,
        {
            "../evil.txt": "x",
            MANIFEST_NAME: json.dumps({"schema": 1}),
            DOCUMENT_NAME: json.dumps({"schema": 1, "strokes": []}),
        },
    )
    with pytest.raises(DocumentError):
        load_note(target)


def test_invalid_strokes_are_rejected(tmp_path):
    target = tmp_path / "bad-stroke.dnb"
    write_archive(
        target,
        {
            MANIFEST_NAME: json.dumps({"schema": 1}),
            DOCUMENT_NAME: json.dumps(
                {"schema": 1, "strokes": [{"tool": "pen", "points": []}]}
            ),
        },
    )
    with pytest.raises(DocumentError):
        load_note(target)

    target2 = tmp_path / "bad-tool.dnb"
    write_archive(
        target2,
        {
            MANIFEST_NAME: json.dumps({"schema": 1}),
            DOCUMENT_NAME: json.dumps(
                {"schema": 1, "strokes": [{"tool": "nope", "points": [[0, 0]]}]}
            ),
        },
    )
    with pytest.raises(DocumentError):
        load_note(target2)


def test_document_dimensions_restored(tmp_path):
    note = Note.new("Sized", width=800, height=500)
    note.document.add(Stroke(tool=Tool.PEN, points=[QPointF(1, 1), QPointF(2, 2)]))
    target = tmp_path / "sized.dnb"
    save_note(note, target)
    loaded = load_note(target)
    assert loaded.document.width == 800
    assert loaded.document.height == 500
    assert loaded.page_width == 800
