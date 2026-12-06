from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtGui import QImage

from desktop_notes.core.model import Document

DEFAULT_PAGE_WIDTH = 1920.0
DEFAULT_PAGE_HEIGHT = 1080.0


@dataclass
class Note:
    id: str
    title: str
    created: datetime
    modified: datetime
    document: Document
    page_width: float = DEFAULT_PAGE_WIDTH
    page_height: float = DEFAULT_PAGE_HEIGHT
    group: str = ""
    path: Path | None = None
    thumbnail: QImage | None = field(default=None, repr=False)
    background: QImage | None = field(default=None, repr=False)

    @classmethod
    def new(
        cls,
        title: str,
        width: float = DEFAULT_PAGE_WIDTH,
        height: float = DEFAULT_PAGE_HEIGHT,
    ) -> Note:
        now = datetime.now().replace(microsecond=0)
        return cls(
            id=uuid.uuid4().hex,
            title=title or "Untitled note",
            created=now,
            modified=now,
            document=Document(width, height),
            page_width=width,
            page_height=height,
        )
