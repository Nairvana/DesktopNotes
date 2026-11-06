"""Incremental raster cache for a document surface."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QImage, QPainter

from desktop_notes.core.model import Document, Stroke
from desktop_notes.core.rendering import InkMapper, draw_stroke, draw_stroke_segment


class RasterRenderer:
    """Renders document coordinates into a device-pixel-ratio aware QImage.

    One renderer exists per screen (annotation mode) or per note page. Adding a
    stroke only paints the new segment; undo/redo or a resize uses ``rebuild``.
    ``ink_mapper`` adapts colors for display without changing the document.
    """

    def __init__(
        self,
        origin: QPointF,
        size: QSizeF,
        scale: float = 1.0,
        ink_mapper: InkMapper | None = None,
    ) -> None:
        self.origin = QPointF(origin)
        self.size = QSizeF(max(1.0, size.width()), max(1.0, size.height()))
        self.scale = max(1.0, float(scale))
        self.ink_mapper = ink_mapper
        self.cache = QImage(
            max(1, math.ceil(self.size.width() * self.scale)),
            max(1, math.ceil(self.size.height() * self.scale)),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        self.cache.setDevicePixelRatio(self.scale)
        self.cache.fill(Qt.GlobalColor.transparent)

    def document_rect(self) -> QRectF:
        return QRectF(self.origin, self.size)

    def _painter(self) -> QPainter:
        painter = QPainter(self.cache)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        # QPainter already applies the image's device pixel ratio, so drawing
        # happens in logical pixels; scaling here again would displace strokes.
        painter.translate(-self.origin.x(), -self.origin.y())
        return painter

    def clear(self) -> None:
        self.cache.fill(Qt.GlobalColor.transparent)

    def rebuild(self, document: Document) -> None:
        self.clear()
        painter = self._painter()
        document_rect = self.document_rect()
        for stroke in document.strokes:
            if stroke.bounds().intersects(document_rect):
                draw_stroke(painter, stroke, self.ink_mapper)
        painter.end()

    def add_stroke(self, stroke: Stroke) -> None:
        if not stroke.bounds().intersects(self.document_rect()):
            return
        painter = self._painter()
        draw_stroke(painter, stroke, self.ink_mapper)
        painter.end()

    def add_segment(self, stroke: Stroke, a: QPointF, b: QPointF) -> None:
        painter = self._painter()
        draw_stroke_segment(painter, stroke, a, b, self.ink_mapper)
        painter.end()

    def doc_to_local(self, rect: QRectF) -> QRectF:
        return QRectF(
            rect.x() - self.origin.x(),
            rect.y() - self.origin.y(),
            rect.width(),
            rect.height(),
        )
