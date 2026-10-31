from __future__ import annotations

import json
import zipfile

import pytest
from PySide6.QtGui import QColor, QImage

from desktop_notes.core.note import Note
from desktop_notes.core.serializer import DocumentError
from desktop_notes.services.notebook_store import NotebookStore, note_thumbnail

pytestmark = pytest.mark.usefixtures("qapp")


def rewrite_modified(path, value: str) -> None:
    with zipfile.ZipFile(path) as archive:
        entries = {info.filename: archive.read(info.filename) for info in archive.infolist()}
    manifest = json.loads(entries["manifest.json"])
    manifest["modified"] = value
    entries["manifest.json"] = json.dumps(manifest).encode("utf-8")
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)


def test_create_list_and_load(paths):
    store = NotebookStore(paths)
    note = store.create("First note")
    assert note.path is not None and note.path.exists()

    summaries = store.list_notes()
    assert len(summaries) == 1
    assert summaries[0].id == note.id
    assert summaries[0].title == "First note"
    assert summaries[0].thumbnail is not None
    assert store.path_for(note.id) == note.path

    loaded = store.load(note.id)
    assert loaded.id == note.id
    assert loaded.title == "First note"


def test_save_updates_title_and_modified(paths):
    store = NotebookStore(paths)
    note = store.create("Old")
    initial = note.modified
    note.title = "  New title  "
    store.save(note)
    assert note.title == "New title"
    assert note.modified >= initial
    assert store.load(note.id).title == "New title"


def test_delete_moves_to_trash(paths):
    store = NotebookStore(paths)
    note = store.create("Trash me")
    path = note.path
    assert path is not None
    store.delete(note)
    assert not path.exists()
    assert list(paths.trash.glob("*.dnb"))
    assert store.list_notes() == []


def test_ensure_welcome_creates_note_once(paths):
    store = NotebookStore(paths)
    welcome = store.ensure_welcome()
    assert welcome is not None
    assert welcome.document.text_content()
    assert welcome.thumbnail is not None and welcome.thumbnail.width() == 320
    assert store.ensure_welcome() is None
    assert len(store.list_notes()) == 1


def test_unreadable_note_is_reported(paths):
    broken = paths.notebooks / "broken.dnb"
    broken.write_bytes(b"not a zip")
    store = NotebookStore(paths)
    summaries = store.list_notes()
    assert len(summaries) == 1
    assert summaries[0].error
    with pytest.raises(DocumentError):
        store.load("broken")


def test_list_is_sorted_by_modified(paths):
    store = NotebookStore(paths)
    first = store.create("Older")
    second = store.create("Newer")
    rewrite_modified(first.path, "2020-01-01T00:00:00")
    rewrite_modified(second.path, "2030-01-01T00:00:00")
    titles = [summary.title for summary in store.list_notes()]
    assert titles == ["Newer", "Older"]
    assert first.id != second.id


def test_thumbnail_uses_the_captured_background(paths):
    note = Note.new("Screen", width=400, height=200)
    background = QImage(800, 400, QImage.Format.Format_ARGB32_Premultiplied)
    background.fill(QColor("#123456"))
    note.background = background
    thumbnail = note_thumbnail(note)
    assert thumbnail.width() == 320
    assert thumbnail.height() == 160
    assert thumbnail.pixelColor(160, 80).name() == "#123456"

    store = NotebookStore(paths)
    store.save(note, thumbnail)
    loaded = store.load(note.id)
    assert loaded.background is not None and loaded.background.width() == 800
