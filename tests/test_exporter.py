from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage

from desktop_notes.core.model import Document, Stroke
from desktop_notes.core.tools import Tool
from desktop_notes.services.exporter import (
    MAX_EXPORT_PIXELS,
    compose,
    make_thumbnail,
    render_annotations,
    render_document,
    save_pdf,
    save_png,
)

pytestmark = pytest.mark.usefixtures("qapp")


def pen_document() -> Document:
    document = Document(200, 100)
    document.add(
        Stroke(
            tool=Tool.PEN,
            color=QColor("#E53935"),
            width=6,
            points=[QPointF(10, 50), QPointF(190, 50)],
        )
    )
    return document


def test_render_annotations_size_and_transparency():
    document = pen_document()
    image = render_annotations(document, QRectF(0, 0, 200, 100), 2.0)
    assert image.width() == 400 and image.height() == 200
    assert image.pixelColor(2, 2).alpha() == 0
    assert image.pixelColor(200, 100).alpha() > 0


def test_eraser_clears_ink_on_transparent_layer():
    document = pen_document()
    document.add(
        Stroke(
            tool=Tool.ERASER,
            color=QColor("#000000"),
            width=40,
            points=[QPointF(100, 20), QPointF(100, 80)],
        )
    )
    annotations = render_annotations(document, QRectF(0, 0, 200, 100), 1.0)
    assert annotations.pixelColor(100, 50).alpha() == 0
    assert annotations.pixelColor(40, 50).alpha() > 0

    output = compose(annotations, QRectF(0, 0, 200, 100), paper=QColor("#FFFFFF"))
    erased = output.pixelColor(100, 50)
    assert erased.red() > 245 and erased.green() > 245 and erased.blue() > 245


def test_compose_uses_background_and_paper():
    image = QImage(20, 20, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#123456"))
    annotations = render_annotations(Document(), QRectF(0, 0, 20, 20), 1.0)
    composed = compose(annotations, QRectF(0, 0, 20, 20), background=image)
    assert composed.pixelColor(5, 5).name() == "#123456"

    paper = compose(annotations, QRectF(0, 0, 20, 20), paper=QColor("#FFFFFF"))
    assert paper.pixelColor(5, 5).name() == "#ffffff"


def test_save_png_and_pdf(tmp_path):
    document = pen_document()
    rect = QRectF(0, 0, 200, 100)
    png = tmp_path / "note.png"
    save_png(png, document, rect, scale=1.0, paper=QColor("#FFFFFF"))
    assert png.exists() and png.stat().st_size > 0

    pdf = tmp_path / "note.pdf"
    save_pdf(pdf, document, rect, scale=1.0, paper=QColor("#FFFFFF"))
    assert pdf.exists() and pdf.stat().st_size > 100


def test_thumbnail_width_and_render_document():
    document = pen_document()
    thumbnail = make_thumbnail(document, QRectF(0, 0, 200, 100), paper=QColor("#FFFFFF"), width=80)
    assert thumbnail.width() == 80 and thumbnail.height() == 40
    assert make_thumbnail(Document(), QRectF(0, 0, 0, 0), paper=QColor("#FFFFFF")).isNull()

    image = render_document(document, QRectF(0, 0, 200, 100), scale=1.0, paper=QColor("#FFFFFF"))
    assert image.width() == 200 and image.height() == 100


def test_oversized_export_is_rejected():
    side = int(MAX_EXPORT_PIXELS**0.5) + 100
    with pytest.raises(ValueError):
        render_annotations(Document(), QRectF(0, 0, side, side), 1.0)
