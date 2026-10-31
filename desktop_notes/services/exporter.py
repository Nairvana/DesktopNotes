"""Raster, PDF and clipboard export.

Strokes are rendered on a transparent annotation layer first; the desktop or
paper background is composited afterwards. That keeps the eraser correct: it
removes ink instead of punching holes in the captured background.
"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPixmap,
)

from desktop_notes.core.model import Document
from desktop_notes.core.rendering import draw_stroke

MAX_EXPORT_PIXELS = 64_000_000


def render_annotations(
    document: Document,
    rect: QRectF,
    scale: float = 1.0,
) -> QImage:
    width = max(1, math.ceil(rect.width() * scale))
    height = max(1, math.ceil(rect.height() * scale))
    if width * height > MAX_EXPORT_PIXELS:
        raise ValueError("Export area is too large")
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(scale, scale)
    painter.translate(-rect.x(), -rect.y())
    for stroke in document.strokes:
        if stroke.bounds().intersects(rect):
            draw_stroke(painter, stroke)
    painter.end()
    return image


def compose(
    annotations: QImage,
    rect: QRectF,
    *,
    background: QImage | QPixmap | None = None,
    paper: QColor | None = None,
) -> QImage:
    width = annotations.width()
    height = annotations.height()
    output = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    output.fill(Qt.GlobalColor.transparent)
    painter = QPainter(output)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    if background is not None:
        bg_image = background.toImage() if isinstance(background, QPixmap) else background
        painter.drawImage(QRectF(0, 0, width, height), bg_image)
    elif paper is not None:
        painter.fillRect(QRectF(0, 0, width, height), paper)
    painter.drawImage(0, 0, annotations)
    painter.end()
    return output


def render_document(
    document: Document,
    rect: QRectF,
    *,
    scale: float = 2.0,
    background: QImage | QPixmap | None = None,
    paper: QColor | None = None,
) -> QImage:
    annotations = render_annotations(document, rect, scale)
    return compose(annotations, rect, background=background, paper=paper)


def save_png(path: Path, document: Document, rect: QRectF, **kwargs: object) -> None:
    image = render_document(document, rect, **kwargs)  # type: ignore[arg-type]
    if not image.save(str(path), "PNG"):
        raise OSError(f"Could not write {path}")


def save_pdf(
    path: Path,
    document: Document,
    rect: QRectF,
    *,
    scale: float = 2.0,
    background: QImage | QPixmap | None = None,
    paper: QColor | None = None,
) -> None:
    image = render_document(
        document,
        rect,
        scale=scale,
        background=background,
        paper=paper,
    )
    writer = QPdfWriter(str(path))
    writer.setTitle("Desktop Notes")
    writer.setCreator("Desktop Notes")
    writer.setResolution(300)
    page_width = max(1.0, rect.width() * 72.0 / 96.0)
    page_height = max(1.0, rect.height() * 72.0 / 96.0)
    page_size = QPageSize(
        QSizeF(page_width, page_height),
        QPageSize.Unit.Point,
        "Desktop Notes",
        QPageSize.SizeMatchPolicy.ExactMatch,
    )
    layout = QPageLayout(
        page_size,
        QPageLayout.Orientation.Portrait,
        QMarginsF(0, 0, 0, 0),
        QPageLayout.Unit.Point,
    )
    writer.setPageLayout(layout)
    painter = QPainter(writer)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    target = QRectF(0, 0, writer.width(), writer.height())
    painter.drawImage(target, image)
    painter.end()


def make_thumbnail(
    document: Document,
    rect: QRectF,
    *,
    paper: QColor | None = None,
    background: QImage | QPixmap | None = None,
    width: int = 320,
) -> QImage:
    if rect.width() <= 0 or rect.height() <= 0:
        return QImage()
    scale = width / rect.width()
    image = render_document(
        document,
        rect,
        scale=scale,
        background=background,
        paper=paper,
    )
    return image
