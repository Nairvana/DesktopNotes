from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor

from desktop_notes.core.controller import CanvasController
from desktop_notes.core.model import Document
from desktop_notes.core.tools import Tool

pytestmark = pytest.mark.usefixtures("qapp")


def draw_pen(controller: CanvasController, points, end=None) -> None:
    first, *rest = points
    controller.begin(QPointF(*first))
    for point in rest:
        controller.move(QPointF(*point))
    controller.end(QPointF(*(end or points[-1])))


def test_pen_previews_whole_stroke_then_commits(qtbot):
    document = Document(800, 600)
    controller = CanvasController(document)
    segments: list[tuple] = []
    previews: list[int] = []
    finished: list[object] = []
    controller.segment_added.connect(lambda *args: segments.append(args))
    controller.preview_changed.connect(lambda: previews.append(1))
    controller.stroke_finished.connect(finished.append)

    draw_pen(controller, [(10, 10), (40, 30), (80, 50), (120, 70)])
    assert len(document.strokes) == 1
    # The pen follows the cursor as a single vector preview, so no round-capped
    # segments are rasterised one by one.
    assert segments == []
    assert previews
    assert len(finished) == 1
    assert controller.undo_stack.canUndo()

    controller.undo()
    assert document.strokes == []
    controller.redo()
    assert len(document.strokes) == 1
    controller.clear()
    assert document.strokes == []
    controller.undo()
    assert len(document.strokes) == 1


def test_tool_and_width_groups(qtbot):
    controller = CanvasController(Document())
    default_pen = controller.width
    controller.set_tool(Tool.HIGHLIGHTER)
    highlighter_width = controller.width
    controller.set_width(30)
    assert controller.width == 30
    controller.set_tool(Tool.PEN)
    assert controller.width == default_pen
    assert controller.widths["highlighter"] == 30
    assert highlighter_width != default_pen


def test_highlighter_uses_preview_until_release(qtbot):
    controller = CanvasController(Document())
    controller.set_tool(Tool.HIGHLIGHTER)
    previews: list[int] = []
    controller.preview_changed.connect(lambda: previews.append(1))

    controller.begin(QPointF(10, 10))
    controller.move(QPointF(80, 20))
    assert controller.preview_stroke is not None
    assert controller.document.strokes == []
    assert previews

    controller.end(QPointF(120, 30))
    assert controller.preview_stroke is None
    assert len(controller.document.strokes) == 1


def test_shape_commit_and_tiny_shape_ignored(qtbot):
    controller = CanvasController(Document())
    controller.set_tool(Tool.RECT)
    controller.begin(QPointF(10, 10))
    controller.move(QPointF(100, 80))
    controller.end(QPointF(100, 80))
    assert len(controller.document.strokes) == 1
    assert controller.document.strokes[0].tool is Tool.RECT

    controller.begin(QPointF(200, 200))
    controller.end(QPointF(200, 200))
    assert len(controller.document.strokes) == 1


def test_text_stroke_and_laser(qtbot):
    controller = CanvasController(Document())
    controller.add_text(QPointF(100, 100), "hello")
    stroke = controller.document.strokes[0]
    assert stroke.tool is Tool.TEXT
    assert stroke.text == "hello"
    assert stroke.font_size >= 12

    controller.set_tool(Tool.LASER)
    controller.begin(QPointF(10, 10))
    controller.move(QPointF(50, 10))
    controller.finish_current()
    assert controller.laser_active
    assert controller.has_content()


def test_eraser_stroke_is_committed_and_undoable(qtbot):
    controller = CanvasController(Document())
    draw_pen(controller, [(10, 50), (190, 50)])
    controller.set_tool(Tool.ERASER)
    controller.begin(QPointF(100, 20))
    controller.move(QPointF(100, 80))
    controller.end(QPointF(100, 80))
    assert len(controller.document.strokes) == 2
    assert controller.document.strokes[-1].tool is Tool.ERASER
    controller.undo()
    assert [s.tool for s in controller.document.strokes] == [Tool.PEN]


def test_stroke_eraser_removes_whole_strokes_in_one_undo(qtbot):
    controller = CanvasController(Document())
    for y in (50, 100, 150):
        draw_pen(controller, [(10, y), (190, y)])
    controller.set_tool(Tool.ERASER)
    controller.set_eraser_mode("stroke")
    assert controller.stroke_eraser

    controller.begin(QPointF(100, 45))
    controller.move(QPointF(100, 105))
    controller.end(QPointF(100, 160))
    assert controller.document.strokes == []
    controller.undo()
    assert [round(s.points[0].y()) for s in controller.document.strokes] == [50, 100, 150]
    controller.redo()
    assert controller.document.strokes == []


def test_pixel_eraser_still_draws_incremental_strokes(qtbot):
    controller = CanvasController(Document())
    draw_pen(controller, [(10, 50), (190, 50)])
    controller.set_tool(Tool.ERASER)
    segments: list[tuple] = []
    controller.segment_added.connect(lambda *args: segments.append(args))
    controller.begin(QPointF(100, 20))
    controller.move(QPointF(100, 80))
    controller.end(QPointF(100, 80))
    assert segments
    assert controller.document.strokes[-1].tool is Tool.ERASER


def test_eraser_mode_toggle_and_validation(qtbot):
    controller = CanvasController(Document())
    modes: list[str] = []
    controller.eraser_mode_changed.connect(modes.append)
    assert controller.eraser_mode == "pixel"
    controller.toggle_eraser_mode()
    assert controller.eraser_mode == "stroke"
    controller.toggle_eraser_mode()
    assert controller.eraser_mode == "pixel"
    controller.set_eraser_mode("nonsense")
    assert controller.eraser_mode == "pixel"
    assert modes == ["stroke", "pixel"]


def test_adjust_width_uses_tool_steps_and_ranges(qtbot):
    controller = CanvasController(Document())
    initial = controller.width
    controller.adjust_width(1)
    assert controller.width == initial + 1
    for _ in range(60):
        controller.adjust_width(1)
    assert controller.width == 30
    controller.set_tool(Tool.HIGHLIGHTER)
    controller.adjust_width(-1)
    assert controller.width == 16
    for _ in range(60):
        controller.adjust_width(-1)
    assert controller.width == 6


def test_color_validation(qtbot):
    controller = CanvasController(Document())
    controller.set_color(QColor("#00AA55"))
    assert controller.color.name() == "#00aa55"
    controller.set_color(QColor())
    assert controller.color.name() == "#00aa55"
