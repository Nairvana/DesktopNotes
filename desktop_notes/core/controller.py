"""Tool state, input handling, undo/redo and renderer notifications."""

from __future__ import annotations

import time
from collections.abc import Iterable

from PySide6.QtCore import QObject, QPointF, QRectF, QTimer, Signal
from PySide6.QtGui import QColor, QUndoStack

from desktop_notes.core.geometry import distance, expanded
from desktop_notes.core.history import AddStrokeCommand, ClearCommand, EraseStrokesCommand
from desktop_notes.core.model import Document, Stroke
from desktop_notes.core.rendering import LASER_LIFETIME
from desktop_notes.core.tools import Tool, width_range

MIN_POINT_DISTANCE = 0.75
MIN_SHAPE_SIZE = 2.0
UNDO_LIMIT = 200

ERASER_PIXEL = "pixel"
ERASER_STROKE = "stroke"
ERASER_MODES = (ERASER_PIXEL, ERASER_STROKE)

DEFAULT_WIDTHS = {
    "pen": 3,
    "highlighter": 18,
    "eraser": 24,
    "shape": 3,
    "text": 3,
    "laser": 8,
}


def width_group(tool: Tool) -> str:
    if tool is Tool.PEN:
        return "pen"
    if tool is Tool.HIGHLIGHTER:
        return "highlighter"
    if tool is Tool.ERASER:
        return "eraser"
    if tool is Tool.LASER:
        return "laser"
    if tool is Tool.TEXT:
        return "text"
    return "shape"


class CanvasController(QObject):
    segment_added = Signal(object, object, object)
    stroke_finished = Signal(object)
    document_rebuilt = Signal()
    preview_changed = Signal()
    laser_changed = Signal(object)
    modified = Signal()
    tool_changed = Signal(object)
    color_changed = Signal(object)
    width_changed = Signal(int)
    eraser_mode_changed = Signal(str)
    text_requested = Signal(object)

    def __init__(
        self,
        document: Document,
        parent: QObject | None = None,
        *,
        color: QColor | None = None,
        widths: dict[str, int] | None = None,
        tool: Tool = Tool.PEN,
        eraser_mode: str = ERASER_PIXEL,
    ) -> None:
        super().__init__(parent)
        self.document = document
        self.undo_stack = QUndoStack(self)
        self.undo_stack.setUndoLimit(UNDO_LIMIT)
        self._ignore_index = False
        self._widths = dict(DEFAULT_WIDTHS)
        if widths:
            for key, value in widths.items():
                if key in self._widths:
                    self._widths[key] = max(1, min(80, int(value)))
        self._tool = tool if isinstance(tool, Tool) else Tool.PEN
        self._color = QColor(color) if color and QColor(color).isValid() else QColor("#E53935")
        self._eraser_mode = (
            eraser_mode if eraser_mode in ERASER_MODES else ERASER_PIXEL
        )

        self._drawing = False
        self._current: Stroke | None = None
        self._preview: Stroke | None = None
        self._last_raw: QPointF | None = None
        self._erased: list[tuple[int, Stroke]] = []

        self._laser_points: list[tuple[QPointF, float]] = []
        self._laser_timer = QTimer(self)
        self._laser_timer.setInterval(33)
        self._laser_timer.timeout.connect(self._tick_laser)

        self.undo_stack.indexChanged.connect(self._on_index_changed)

    # ------------------------------------------------------------------ state
    @property
    def tool(self) -> Tool:
        return self._tool

    @property
    def color(self) -> QColor:
        return self._color

    @property
    def width(self) -> int:
        return self._widths[width_group(self._tool)]

    @property
    def eraser_mode(self) -> str:
        return self._eraser_mode

    @property
    def stroke_eraser(self) -> bool:
        return self._tool is Tool.ERASER and self._eraser_mode == ERASER_STROKE

    @property
    def widths(self) -> dict[str, int]:
        return dict(self._widths)

    @property
    def drawing(self) -> bool:
        return self._drawing

    @property
    def preview_stroke(self) -> Stroke | None:
        return self._preview

    @property
    def current_stroke(self) -> Stroke | None:
        return self._current

    @property
    def laser_points(self) -> list[tuple[QPointF, float]]:
        return self._laser_points

    @property
    def laser_active(self) -> bool:
        return bool(self._laser_points)

    def has_content(self) -> bool:
        return bool(self.document.strokes) or self.laser_active

    def set_tool(self, tool: Tool) -> None:
        if tool is self._tool:
            return
        self.finish_current()
        self._tool = tool
        self.tool_changed.emit(tool)
        self.width_changed.emit(self.width)

    def set_color(self, color: QColor) -> None:
        if not color.isValid() or color == self._color:
            return
        self._color = QColor(color)
        self.color_changed.emit(self._color)

    def set_width(self, width: int) -> None:
        value = max(1, min(80, int(width)))
        key = width_group(self._tool)
        if self._widths[key] == value:
            return
        self._widths[key] = value
        self.width_changed.emit(value)

    def set_widths(self, widths: dict[str, int]) -> None:
        for key, value in widths.items():
            if key in self._widths:
                self._widths[key] = max(1, min(80, int(value)))
        self.width_changed.emit(self.width)

    def adjust_width(self, steps: int) -> None:
        """Mouse-wheel width change, clamped to the range of the current tool."""
        if not steps:
            return
        low, high = width_range(self._tool)
        step = 2 if self._tool in {Tool.HIGHLIGHTER, Tool.ERASER} else 1
        value = max(low, min(high, self.width + steps * step))
        self.set_width(value)

    def set_eraser_mode(self, mode: str) -> None:
        value = mode if mode in ERASER_MODES else ERASER_PIXEL
        if value == self._eraser_mode:
            return
        self.finish_current()
        self._eraser_mode = value
        self.eraser_mode_changed.emit(value)

    def toggle_eraser_mode(self) -> None:
        self.set_eraser_mode(
            ERASER_PIXEL if self._eraser_mode == ERASER_STROKE else ERASER_STROKE
        )

    # ------------------------------------------------------------------ input
    def begin(self, point: QPointF) -> None:
        if self._drawing:
            return
        point = QPointF(point)
        if self._tool is Tool.LASER:
            self._start_laser(point)
            return
        if self._tool is Tool.TEXT:
            self.text_requested.emit(point)
            return
        if self._tool.is_shape:
            self._drawing = True
            self._preview = Stroke(
                tool=self._tool,
                color=QColor(self._color),
                width=float(self.width),
                points=[point, QPointF(point)],
            )
            self.preview_changed.emit()
            return
        if self._tool is Tool.ERASER and self._eraser_mode == ERASER_STROKE:
            self._drawing = True
            self._erased = []
            self._erase_strokes_at(point)
            return

        self._drawing = True
        self._current = Stroke(
            tool=self._tool,
            color=QColor(self._color),
            width=float(self.width),
            points=[point],
        )
        self._last_raw = point
        if self._tool is not Tool.ERASER:
            # Pen and highlighter follow the cursor as one smooth path; only
            # the eraser has to be rasterised incrementally.
            self._preview = self._current
            self.preview_changed.emit()

    def move(self, point: QPointF) -> None:
        if not self._drawing:
            return
        point = QPointF(point)
        if self._tool is Tool.LASER:
            self._laser_points.append((point, time.monotonic()))
            self._emit_laser()
            return
        if self._tool is Tool.ERASER and self._eraser_mode == ERASER_STROKE:
            self._erase_strokes_at(point)
            return
        if self._tool.is_shape:
            if self._preview is not None:
                self._preview.points[-1] = point
                self.preview_changed.emit()
            return
        if self._current is None or self._last_raw is None:
            return
        if distance(point, self._last_raw) < MIN_POINT_DISTANCE:
            return
        # Keep the raw pointer position so the ink never trails the cursor; the
        # renderer rounds the polyline into a smooth quadratic path.
        previous = self._current.points[-1]
        self._last_raw = point
        self._current.points.append(point)
        if self._tool is Tool.ERASER:
            self.segment_added.emit(self._current, previous, point)
        else:
            self.preview_changed.emit()

    def end(self, point: QPointF) -> None:
        if not self._drawing:
            return
        point = QPointF(point)
        if self._tool is Tool.LASER:
            self._drawing = False
            return
        if self._tool is Tool.ERASER and self._eraser_mode == ERASER_STROKE:
            self._erase_strokes_at(point)
            self._finish_stroke_erase()
            return
        if self._tool.is_shape:
            self._commit_preview(point)
            return
        if self._current is None:
            self._drawing = False
            return
        if self._tool.is_freehand and distance(point, self._last_raw or point) >= MIN_POINT_DISTANCE:
            previous = self._current.points[-1]
            self._current.points.append(point)
            if self._tool is Tool.ERASER:
                self.segment_added.emit(self._current, previous, point)
            else:
                self.preview_changed.emit()
        stroke = self._current
        self._current = None
        self._preview = None
        self._drawing = False
        self._last_raw = None
        self._push(AddStrokeCommand(self.document, stroke))
        self.stroke_finished.emit(stroke)
        self.modified.emit()

    def finish_current(self) -> None:
        if not self._drawing:
            return
        if self._tool is Tool.LASER:
            self._drawing = False
            return
        if self._tool is Tool.ERASER and self._eraser_mode == ERASER_STROKE:
            self._finish_stroke_erase()
            return
        if self._tool.is_shape:
            if self._preview is not None:
                point = self._preview.points[-1]
                self._commit_preview(point)
            return
        point = self._last_raw
        if point is None and self._current is not None:
            point = self._current.points[-1]
        if point is not None:
            self.end(point)
        else:
            self._drawing = False

    def _erase_strokes_at(self, point: QPointF) -> None:
        radius = max(1.0, self.width / 2.0)
        hits = [
            (index, stroke)
            for index, stroke in enumerate(self.document.strokes)
            if stroke.hit_test(point, radius)
        ]
        if not hits:
            return
        for index, stroke in reversed(hits):
            if (
                0 <= index < len(self.document.strokes)
                and self.document.strokes[index] is stroke
            ):
                del self.document.strokes[index]
                self._erased.append((index, stroke))
        self.document_rebuilt.emit()

    def _finish_stroke_erase(self) -> None:
        self._drawing = False
        records = self._erased
        self._erased = []
        if not records:
            return
        self._push(EraseStrokesCommand(self.document, records))
        self.modified.emit()

    def _commit_preview(self, point: QPointF) -> None:
        stroke = self._preview
        self._preview = None
        self._drawing = False
        if stroke is None:
            return
        stroke.points[-1] = point
        if self._tool is Tool.LINE and distance(stroke.points[0], stroke.points[-1]) < MIN_SHAPE_SIZE:
            self.preview_changed.emit()
            return
        start = stroke.points[0]
        raw_width = abs(point.x() - start.x())
        raw_height = abs(point.y() - start.y())
        if raw_width < MIN_SHAPE_SIZE and raw_height < MIN_SHAPE_SIZE:
            self.preview_changed.emit()
            return
        self._push(AddStrokeCommand(self.document, stroke))
        self.stroke_finished.emit(stroke)
        self.modified.emit()

    def add_text(self, point: QPointF, text: str) -> None:
        text = text.strip()
        if not text:
            return
        stroke = Stroke(
            tool=Tool.TEXT,
            color=QColor(self._color),
            width=float(self.width),
            points=[QPointF(point)],
            text=text,
            font_size=max(12.0, float(self.width) * 5.0),
        )
        self._push(AddStrokeCommand(self.document, stroke))
        self.stroke_finished.emit(stroke)
        self.modified.emit()

    # ------------------------------------------------------------------ actions
    def undo(self) -> None:
        self.finish_current()
        self.undo_stack.undo()

    def redo(self) -> None:
        self.finish_current()
        self.undo_stack.redo()

    def clear(self) -> None:
        self.finish_current()
        if not self.document.strokes:
            return
        self._push(ClearCommand(self.document))
        self.document_rebuilt.emit()
        self.modified.emit()

    def _push(self, command: object) -> None:
        self._ignore_index = True
        try:
            self.undo_stack.push(command)  # type: ignore[arg-type]
        finally:
            self._ignore_index = False

    def _on_index_changed(self, _index: int) -> None:
        if self._ignore_index:
            return
        self.document_rebuilt.emit()
        self.modified.emit()

    # ------------------------------------------------------------------ laser
    def _start_laser(self, point: QPointF) -> None:
        self._drawing = True
        self._laser_points.append((point, time.monotonic()))
        if not self._laser_timer.isActive():
            self._laser_timer.start()
        self._emit_laser()

    def _tick_laser(self) -> None:
        now = time.monotonic()
        self._laser_points = [
            (point, stamp)
            for point, stamp in self._laser_points
            if now - stamp <= LASER_LIFETIME
        ]
        if not self._laser_points:
            self._laser_timer.stop()
        self._emit_laser()

    def _laser_rect(self) -> QRectF:
        if not self._laser_points:
            return QRectF()
        rect = QRectF()
        for point, _stamp in self._laser_points:
            dot = QRectF(point.x(), point.y(), 0.1, 0.1)
            rect = rect.united(dot) if not rect.isNull() else dot
        width = self._widths["laser"] * 1.6 + 12.0
        return expanded(rect, width)

    def _emit_laser(self) -> None:
        self.laser_changed.emit(self._laser_rect())

    def active_segment_bounds(self) -> QRectF:
        if self._current is None:
            return QRectF()
        return self._current.bounds()

    def iter_persistent_strokes(self) -> Iterable[Stroke]:
        return iter(self.document.strokes)
