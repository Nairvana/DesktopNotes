"""Vector stroke painting shared by the live cache and exporters."""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF

from desktop_notes.core.geometry import smooth_path
from desktop_notes.core.model import DEFAULT_COLOR, Stroke
from desktop_notes.core.tools import Tool

HIGHLIGHTER_ALPHA = 92
LASER_COLOR = QColor("#FF3B30")
LASER_LIFETIME = 1.05

InkMapper = Callable[[QColor], QColor]


def dark_ink(color: QColor) -> QColor:
    """Lift ink toward a light tone so it stays readable on a dark page."""
    mapped = QColor(color)
    if not mapped.isValid():
        mapped = QColor(DEFAULT_COLOR)
    hue, saturation, lightness, alpha = mapped.getHslF()
    if hue < 0:
        hue = 0.0
    if saturation < 0.15:
        if lightness < 0.62:
            lightness = max(1.0 - lightness, 0.72)
    elif lightness < 0.52:
        lightness = 0.62
    return QColor.fromHslF(hue, saturation, lightness, alpha)


def _stroke_color(stroke: Stroke, ink_mapper: InkMapper | None = None) -> QColor:
    color = QColor(stroke.color)
    if not color.isValid():
        color = QColor(DEFAULT_COLOR)
    if ink_mapper is not None:
        color = ink_mapper(color)
    if stroke.tool is Tool.HIGHLIGHTER:
        color.setAlpha(HIGHLIGHTER_ALPHA)
    elif color.alpha() == 255 and stroke.opacity < 1.0:
        color.setAlphaF(stroke.opacity)
    return color


def _make_pen(stroke: Stroke, ink_mapper: InkMapper | None = None) -> QPen:
    pen = QPen(_stroke_color(stroke, ink_mapper), max(0.5, stroke.width))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def draw_stroke(painter: QPainter, stroke: Stroke, ink_mapper: InkMapper | None = None) -> None:
    if not stroke.points:
        return
    if stroke.tool is Tool.TEXT:
        _draw_text(painter, stroke, ink_mapper)
        return

    painter.save()
    if stroke.tool is Tool.ERASER:
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    painter.setPen(_make_pen(stroke, ink_mapper))
    painter.setBrush(Qt.BrushStyle.NoBrush)

    points = stroke.points
    if stroke.tool.is_shape:
        start, end = points[0], points[-1]
        if stroke.tool is Tool.LINE:
            painter.drawLine(start, end)
        elif stroke.tool is Tool.RECT:
            painter.drawRect(QRectF(start, end).normalized())
        elif stroke.tool is Tool.ELLIPSE:
            painter.drawEllipse(QRectF(start, end).normalized())
        elif stroke.tool is Tool.ARROW:
            painter.drawLine(start, end)
            head = stroke.arrow_head()
            if head:
                painter.setBrush(_stroke_color(stroke, ink_mapper))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPolygon(QPolygonF(head))
    elif len(points) == 1:
        radius = max(0.5, stroke.width / 2.0)
        painter.setBrush(_stroke_color(stroke, ink_mapper))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(points[0], radius, radius)
    else:
        painter.drawPath(smooth_path(points))
    painter.restore()


def draw_stroke_segment(
    painter: QPainter,
    stroke: Stroke,
    a: QPointF,
    b: QPointF,
    ink_mapper: InkMapper | None = None,
) -> None:
    painter.save()
    if stroke.tool is Tool.ERASER:
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    painter.setPen(_make_pen(stroke, ink_mapper))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if a == b:
        radius = max(0.5, stroke.width / 2.0)
        painter.setBrush(_stroke_color(stroke, ink_mapper))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(a, radius, radius)
    else:
        painter.drawLine(a, b)
    painter.restore()


def _draw_text(painter: QPainter, stroke: Stroke, ink_mapper: InkMapper | None = None) -> None:
    if not stroke.text:
        return
    painter.save()
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    painter.setPen(_stroke_color(stroke, ink_mapper))
    painter.setFont(stroke.font())
    flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    painter.drawText(stroke.text_rect(), flags, stroke.text)
    painter.restore()


def draw_laser(
    painter: QPainter,
    points: list[tuple[QPointF, float]],
    origin: QPointF,
    color: QColor | None = None,
    width: float = 8.0,
    now: float | None = None,
) -> None:
    if len(points) < 2:
        return
    now = now if now is not None else time.monotonic()
    base = QColor(color) if color is not None and QColor(color).isValid() else QColor(LASER_COLOR)
    base.setAlpha(255)
    scale = max(0.25, float(width) / 8.0)
    painter.save()
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.translate(-origin)
    for index in range(1, len(points)):
        a, _ta = points[index - 1]
        b, tb = points[index]
        age = now - tb
        if age < 0 or age > LASER_LIFETIME:
            continue
        fade = max(0.0, 1.0 - age / LASER_LIFETIME)
        core_width = (3.0 + 5.0 * fade) * scale
        glow = QColor(base)
        glow.setAlphaF(0.16 * fade)
        pen = QPen(glow, core_width * 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(a, b)
        core = QColor(base)
        core.setAlphaF(0.85 * fade)
        pen = QPen(core, core_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(a, b)
    painter.restore()
