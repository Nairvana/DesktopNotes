from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSizeF
from PySide6.QtGui import QPainterPath


def distance(a: QPointF, b: QPointF) -> float:
    return math.hypot(b.x() - a.x(), b.y() - a.y())


def normalized_rect(a: QPointF, b: QPointF) -> QRectF:
    return QRectF(a, b).normalized()


def expanded(rect: QRectF, margin: float) -> QRectF:
    return rect.adjusted(-margin, -margin, margin, margin)


def segment_rect(a: QPointF, b: QPointF) -> QRectF:
    return QRectF(a, QSizeF(b.x() - a.x(), b.y() - a.y())).normalized()


def arrow_head_points(start: QPointF, end: QPointF, width: float) -> list[QPointF]:
    dx = end.x() - start.x()
    dy = end.y() - start.y()
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return []
    ux, uy = dx / length, dy / length
    head_length = max(9.0, width * 3.6)
    head_width = max(5.0, width * 2.0)
    base = QPointF(end.x() - ux * head_length, end.y() - uy * head_length)
    px, py = -uy, ux
    return [
        QPointF(end),
        QPointF(base.x() + px * head_width / 2.0, base.y() + py * head_width / 2.0),
        QPointF(base.x() - px * head_width / 2.0, base.y() - py * head_width / 2.0),
    ]


def lerp(a: QPointF, b: QPointF, t: float) -> QPointF:
    return QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)


def smooth_path(points: list[QPointF]) -> QPainterPath:
    """Catmull-Rom spline that passes through every sampled pointer position.

    Keeping the samples on the curve means the ink never drifts away from the
    cursor, while the cubic segments remove the faceted look of a polyline and
    avoid the overlapping round caps of per-segment drawing.
    """
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0])
    if len(points) == 1:
        return path
    if len(points) == 2:
        path.lineTo(points[1])
        return path
    count = len(points)
    for index in range(count - 1):
        p0 = points[index - 1] if index > 0 else points[index]
        p1 = points[index]
        p2 = points[index + 1]
        p3 = points[index + 2] if index + 2 < count else p2
        c1 = QPointF(
            p1.x() + (p2.x() - p0.x()) / 6.0,
            p1.y() + (p2.y() - p0.y()) / 6.0,
        )
        c2 = QPointF(
            p2.x() - (p3.x() - p1.x()) / 6.0,
            p2.y() - (p3.y() - p1.y()) / 6.0,
        )
        path.cubicTo(c1, c2, p2)
    return path


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
