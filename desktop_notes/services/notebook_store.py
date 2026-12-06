"""Persistent note library backed by .dnb packages."""

from __future__ import annotations

import logging
import shutil
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage

from desktop_notes.core.model import Stroke
from desktop_notes.core.note import Note
from desktop_notes.core.serializer import (
    DocumentError,
    load_note,
    read_manifest,
    read_thumbnail,
    save_note,
    update_manifest,
)
from desktop_notes.core.tools import Tool
from desktop_notes.i18n import tr
from desktop_notes.services.exporter import make_thumbnail
from desktop_notes.services.paths import AppPaths

logger = logging.getLogger("desktop_notes.store")

PAPER_COLOR = QColor("#FFFFFF")


@dataclass
class NoteSummary:
    id: str
    title: str
    modified: datetime
    created: datetime
    page_width: float
    page_height: float
    path: Path
    thumbnail: QImage | None = field(default=None, repr=False)
    group: str = ""
    error: str = ""


class NotebookStore:
    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self.paths.ensure()
        self._paths: dict[str, Path] = {}

    # ------------------------------------------------------------------ library
    def list_notes(self) -> list[NoteSummary]:
        notes: list[NoteSummary] = []
        self._paths.clear()
        for path in sorted(self.paths.notebooks.glob("*.dnb")):
            try:
                manifest = read_manifest(path)
                note_id = str(manifest.get("id") or path.stem)
                notes.append(
                    NoteSummary(
                        id=note_id,
                        title=str(manifest.get("title") or tr("Untitled note")),
                        modified=_parse_date(manifest.get("modified"), path),
                        created=_parse_date(manifest.get("created"), path),
                        page_width=float(manifest.get("page_width", 1920.0)),
                        page_height=float(manifest.get("page_height", 1080.0)),
                        path=path,
                        thumbnail=read_thumbnail(path),
                        group=str(manifest.get("group") or ""),
                    )
                )
                self._paths[note_id] = path
            except (DocumentError, OSError, TypeError, ValueError) as exc:
                logger.warning("Skipping unreadable note %s: %s", path.name, exc)
                stamp = datetime.fromtimestamp(path.stat().st_mtime) if path.exists() else datetime.now()
                notes.append(
                    NoteSummary(
                        id=path.stem,
                        title=path.stem,
                        modified=stamp,
                        created=stamp,
                        page_width=1920.0,
                        page_height=1080.0,
                        path=path,
                        error=str(exc),
                    )
                )
                self._paths[path.stem] = path
        notes.sort(key=lambda item: item.modified, reverse=True)
        return notes

    def load(self, note_id: str) -> Note:
        path = self._paths.get(note_id)
        if path is None:
            path = self.paths.notebooks / f"{note_id}.dnb"
        if not path.exists():
            raise DocumentError(f"Note not found: {note_id}")
        return load_note(path)

    def create(self, title: str = "") -> Note:
        note = Note.new(title or tr("Untitled note"))
        self.save(note, note_thumbnail(note))
        return note

    def save(self, note: Note, thumbnail: QImage | None = None) -> None:
        title = note.title.strip() or tr("Untitled note")
        note.title = title
        note.modified = datetime.now().replace(microsecond=0)
        path = note.path or self.paths.notebooks / f"{note.id}.dnb"
        save_note(note, path, thumbnail)
        if thumbnail is not None:
            note.thumbnail = thumbnail
        self._paths[note.id] = path

    def delete(self, note: Note) -> None:
        path = note.path or self._paths.get(note.id)
        if path is not None:
            self.delete_file(path)
        self._paths.pop(note.id, None)

    def delete_file(self, path: Path) -> None:
        if not path.exists():
            return
        self.paths.trash.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = self.paths.trash / f"{path.stem}-{stamp}.dnb"
        shutil.move(str(path), str(target))
        for note_id, known in list(self._paths.items()):
            if known == path:
                self._paths.pop(note_id, None)

    # ------------------------------------------------------------------ groups
    def groups(self) -> list[str]:
        names = {summary.group for summary in self.list_notes() if summary.group}
        return sorted(names, key=str.casefold)

    def assign_group(self, note_ids: Iterable[str], group: str) -> int:
        """Regroup notes without touching their modified time or ink."""
        moved = 0
        for note_id in note_ids:
            path = self._paths.get(note_id) or self.paths.notebooks / f"{note_id}.dnb"
            if not path.exists():
                continue
            try:
                update_manifest(path, {"group": group})
            except (DocumentError, OSError) as exc:
                logger.warning("Could not regroup note %s: %s", note_id, exc)
                continue
            moved += 1
        return moved

    def path_for(self, note_id: str) -> Path | None:
        return self._paths.get(note_id)

    # ------------------------------------------------------------------ welcome
    def ensure_welcome(self) -> Note | None:
        if any(self.paths.notebooks.glob("*.dnb")):
            return None
        note = Note.new(tr("Welcome note title"))
        width = 1600.0
        height = 900.0
        note.page_width = width
        note.page_height = height
        note.document.width = width
        note.document.height = height

        heading = Stroke(
            tool=Tool.TEXT,
            color=QColor("#1A73E8"),
            width=3,
            points=[QPointF(120, 110)],
            text=tr("Welcome note line 1"),
            font_size=46,
        )
        note.document.add(heading)
        lines = (
            "Welcome note line 2",
            "Welcome note line 3",
            "Welcome note line 4",
            "Welcome note line 5",
        )
        for index, key in enumerate(lines):
            note.document.add(
                Stroke(
                    tool=Tool.TEXT,
                    color=QColor("#202124"),
                    width=3,
                    points=[QPointF(120, 230 + index * 90)],
                    text=tr(key),
                    font_size=28,
                )
            )
        note.document.add(
            Stroke(
                tool=Tool.TEXT,
                color=QColor("#5F6368"),
                width=3,
                points=[QPointF(120, 640)],
                text=tr("Welcome note hint"),
                font_size=22,
            )
        )
        note.document.add(
            Stroke(
                tool=Tool.PEN,
                color=QColor("#E53935"),
                width=4,
                points=[
                    QPointF(120, 740),
                    QPointF(260, 700),
                    QPointF(400, 760),
                    QPointF(540, 710),
                ],
            )
        )
        rect = QRectF(0, 0, width, height)
        thumbnail = make_thumbnail(note.document, rect, paper=PAPER_COLOR, width=320)
        self.save(note, thumbnail)
        return note


def note_thumbnail(note: Note) -> QImage:
    rect = QRectF(0, 0, note.page_width, note.page_height)
    background = note.background
    paper = None if background is not None and not background.isNull() else PAPER_COLOR
    return make_thumbnail(
        note.document,
        rect,
        paper=paper,
        background=background,
        width=320,
    )


def _parse_date(value: object, path: Path) -> datetime:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        try:
            return datetime.fromtimestamp(path.stat().st_mtime)
        except OSError:
            return datetime.now().replace(microsecond=0)
