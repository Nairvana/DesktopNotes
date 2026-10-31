from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor

from desktop_notes.core.geometry import arrow_head_points, distance, segment_rect
from desktop_notes.core.model import Document, Stroke
from desktop_notes.core.tools import Tool

pytestmark = pytest.mark.usefixtures("qapp")


def pen_stroke(points=((10, 10), (50, 30), (90, 60))) -> Stroke:
    return Stroke(
        tool=Tool.PEN,
        color=QColor("#123456"),
        width=4.0,
        points=[QPointF(x, y) for x, y in points],
    )


def test_stroke_bounds_and_geometry():
    stroke = pen_stroke()
    bounds = stroke.bounds()
    assert bounds.contains(QPointF(10, 10))
    assert bounds.contains(QPointF(90, 60))
    assert bounds.width() > 80
    assert distance(QPointF(0, 0), QPointF(3, 4)) == 5
    rect = segment_rect(QPointF(10, 10), QPointF(4, 2))
    assert rect.left() == 4 and rect.top() == 2


def test_text_stroke_bounds_and_content():
    stroke = Stroke(
        tool=Tool.TEXT,
        points=[QPointF(20, 30)],
        text="Hello",
        font_size=24,
    )
    assert not stroke.text_rect().isNull()
    assert stroke.bounds().contains(QPointF(20, 30))


def test_arrow_head_requires_arrow():
    stroke = pen_stroke()
    assert stroke.arrow_head() == []
    arrow = Stroke(
        tool=Tool.ARROW,
        points=[QPointF(0, 0), QPointF(100, 0)],
        width=3,
    )
    head = arrow.arrow_head()
    assert len(head) == 3
    assert head[0] == QPointF(100, 0)
    assert len(arrow_head_points(QPointF(0, 0), QPointF(0, 0), 2)) == 0


def test_document_operations():
    document = Document(800, 600)
    first, second = pen_stroke(), pen_stroke(((200, 200), (240, 240)))
    document.add(first)
    document.add(second)
    assert document.bounds().contains(QPointF(10, 10))
    assert document.remove(second) is True
    assert document.remove(second) is False
    document.restore([first, second])
    assert len(document.strokes) == 2
    removed = document.clear()
    assert len(removed) == 2 and document.is_empty()
    assert document.page_size().width() == 800


def test_text_content_only_text_strokes():
    document = Document()
    document.add(pen_stroke())
    document.add(Stroke(tool=Tool.TEXT, points=[QPointF(0, 0)], text="one"))
    document.add(Stroke(tool=Tool.TEXT, points=[QPointF(0, 0)], text=""))
    document.add(Stroke(tool=Tool.TEXT, points=[QPointF(0, 0)], text="two"))
    assert document.text_content() == "one\ntwo"
