from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainterPath, QPainterPathStroker

from desktop_notes.core.geometry import (
    arrow_head_points,
    distance,
    expanded,
    normalized_rect,
    smooth_path,
)
from desktop_notes.core.tools import Tool

DEFAULT_COLOR = "#E53935"


@dataclass(slots=True)
class Stroke:
    tool: Tool
    color: QColor = field(default_factory=lambda: QColor(DEFAULT_COLOR))
    width: float = 3.0
    points: list[QPointF] = field(default_factory=list)
    opacity: float = 1.0
    text: str = ""
    font_size: float = 0.0

    def bounds(self) -> QRectF:
        if not self.points:
            return QRectF()
        if self.tool is Tool.TEXT:
            return self._text_bounds()
        if len(self.points) == 1:
            point = self.points[0]
            r = QRectF(point.x(), point.y(), 0.1, 0.1)
            return expanded(r, self.width / 2.0 + 2.0)
        if self.tool.is_shape:
            rect = normalized_rect(self.points[0], self.points[-1])
            return expanded(rect, self.width / 2.0 + 6.0)
        xs = [p.x() for p in self.points]
        ys = [p.y() for p in self.points]
        rect = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
        return expanded(rect, self.width / 2.0 + 2.0)

    def font(self) -> QFont:
        font = QFont()
        size = int(round(self.font_size or max(12.0, self.width * 5.0)))
        font.setPixelSize(max(8, size))
        return font

    def text_rect(self) -> QRectF:
        if not self.text or not self.points:
            return QRectF()
        metrics = QFontMetricsF(self.font())
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        rect = metrics.boundingRect(QRectF(0, 0, 10000, 10000), flags, self.text)
        rect.translate(self.points[0])
        return rect

    def _text_bounds(self) -> QRectF:
        rect = self.text_rect()
        return expanded(rect, 2.0) if not rect.isNull() else QRectF()

    def arrow_head(self) -> list[QPointF]:
        if self.tool is not Tool.ARROW or len(self.points) < 2:
            return []
        return arrow_head_points(self.points[0], self.points[-1], self.width)

    def centerline_path(self) -> QPainterPath:
        path = QPainterPath()
        points = self.points
        if not points:
            return path
        if self.tool in {Tool.LINE, Tool.ARROW}:
            path.moveTo(points[0])
            path.lineTo(points[-1])
            head = self.arrow_head()
            if head:
                path.moveTo(head[0])
                path.lineTo(head[1])
                path.lineTo(head[2])
                path.closeSubpath()
            return path
        if self.tool is Tool.RECT:
            path.addRect(normalized_rect(points[0], points[-1]))
            return path
        if self.tool is Tool.ELLIPSE:
            path.addEllipse(normalized_rect(points[0], points[-1]))
            return path
        return smooth_path(points)

    def hit_test(self, point: QPointF, radius: float) -> bool:
        """True when the eraser circle touches any part of this stroke."""
        if not self.points:
            return False
        radius = max(0.5, radius)
        if self.tool is Tool.TEXT:
            return expanded(self.text_rect(), radius + 2.0).contains(point)
        if not expanded(self.bounds(), radius).contains(point):
            return False
        if len(self.points) == 1:
            return distance(point, self.points[0]) <= self.width / 2.0 + radius
        stroker = QPainterPathStroker()
        stroker.setWidth(max(1.0, self.width + radius * 2.0))
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return stroker.createStroke(self.centerline_path()).contains(point)


class Document:
    def __init__(self, width: float = 0.0, height: float = 0.0) -> None:
        self.width = float(width)
        self.height = float(height)
        self.strokes: list[Stroke] = []

    def add(self, stroke: Stroke) -> None:
        self.strokes.append(stroke)

    def remove(self, stroke: Stroke) -> bool:
        if self.strokes and self.strokes[-1] is stroke:
            self.strokes.pop()
            return True
        for index in range(len(self.strokes) - 1, -1, -1):
            if self.strokes[index] is stroke:
                del self.strokes[index]
                return True
        return False

    def clear(self) -> list[Stroke]:
        old = list(self.strokes)
        self.strokes.clear()
        return old

    def restore(self, strokes: list[Stroke]) -> None:
        self.strokes = list(strokes)

    def bounds(self) -> QRectF:
        if not self.strokes:
            return QRectF()
        result = self.strokes[0].bounds()
        for stroke in self.strokes[1:]:
            result = result.united(stroke.bounds())
        return result

    def is_empty(self) -> bool:
        return not self.strokes

    def text_content(self) -> str:
        return "\n".join(s.text for s in self.strokes if s.tool is Tool.TEXT and s.text)

    def page_size(self) -> QSizeF:
        return QSizeF(self.width, self.height)
