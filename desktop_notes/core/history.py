from __future__ import annotations

from PySide6.QtGui import QUndoCommand

from desktop_notes.core.model import Document, Stroke


class AddStrokeCommand(QUndoCommand):
    def __init__(self, document: Document, stroke: Stroke) -> None:
        super().__init__("Draw")
        self._document = document
        self._stroke = stroke

    def redo(self) -> None:
        self._document.add(self._stroke)

    def undo(self) -> None:
        self._document.remove(self._stroke)


class EraseStrokesCommand(QUndoCommand):
    """Whole-stroke erase: one undo step per drag gesture."""

    def __init__(self, document: Document, records: list[tuple[int, Stroke]]) -> None:
        super().__init__("Erase strokes")
        self._document = document
        self._records = list(records)

    def redo(self) -> None:
        for _index, stroke in self._records:
            self._document.remove(stroke)

    def undo(self) -> None:
        for index, stroke in reversed(self._records):
            self._document.strokes.insert(
                max(0, min(index, len(self._document.strokes))), stroke
            )


class ClearCommand(QUndoCommand):
    def __init__(self, document: Document) -> None:
        super().__init__("Clear")
        self._document = document
        self._old: list[Stroke] = []

    def redo(self) -> None:
        self._old = self._document.clear()

    def undo(self) -> None:
        self._document.restore(self._old)
