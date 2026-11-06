from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter

from desktop_notes.core.controller import CanvasController
from desktop_notes.core.model import Document, Stroke
from desktop_notes.core.renderer import RasterRenderer
from desktop_notes.core.rendering import draw_laser
from desktop_notes.core.tools import Tool
from desktop_notes.ui.overlay import OverlayWindow

pytestmark = pytest.mark.usefixtures("qapp")


def _painted_rows(image, x: int) -> list[int]:
    return [y for y in range(image.height()) if image.pixelColor(x, y).alpha() > 0]


def test_renderer_scales_device_pixels_exactly_once():
    renderer = RasterRenderer(QPointF(0, 0), QSizeF(200, 150), 1.25)
    renderer.add_stroke(
        Stroke(
            tool=Tool.PEN,
            color=QColor("#FF0000"),
            width=2.0,
            points=[QPointF(20, 60), QPointF(180, 60)],
        )
    )
    cache = renderer.cache
    assert cache.deviceIndependentSize().toSize() == QSize(200, 150)

    rows = _painted_rows(cache, 100)
    assert rows, "stroke was not rendered into the cache"
    # Document y=60 must land on device row 75 (60 * 1.25), not 60 * 1.25**2.
    assert 70 <= min(rows) <= 80
    assert 70 <= max(rows) <= 80


def test_overlay_repaints_pixels_painted_by_live_segment(qapp):
    controller = CanvasController(Document(800, 600))
    overlay = OverlayWindow(QGuiApplication.primaryScreen(), controller)
    overlay._renderer = RasterRenderer(
        QPointF(0, 0),
        QSizeF(overlay.width(), overlay.height()),
        1.25,
    )
    updates: list[object] = []
    overlay.update = lambda *args: updates.append(args[0] if args else None)  # type: ignore[method-assign]

    start = QPointF(20, 60)
    end = QPointF(220, 60)
    stroke = Stroke(
        tool=Tool.PEN,
        color=QColor("#FF0000"),
        width=3.0,
        points=[start, end],
    )
    overlay.render_segment(stroke, start, end)

    cache = overlay._renderer.cache
    assert cache.pixelColor(int(end.x() * 1.25), int(end.y() * 1.25)).alpha() > 0
    assert updates and updates[-1] is not None
    # The repainted widget area must cover where the ink actually shows up on
    # screen; a second scaling pass would push it outside this rectangle.
    assert updates[-1].contains(QPoint(int(start.x()), int(start.y())))
    assert updates[-1].contains(QPoint(int(end.x()), int(end.y())))
    overlay.deleteLater()


def test_laser_uses_the_selected_color(qapp):
    image = QImage(140, 60, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    now = 10.0
    draw_laser(
        painter,
        [(QPointF(20, 30), now - 0.02), (QPointF(120, 30), now - 0.02)],
        QPointF(0, 0),
        QColor("#1E88E5"),
        8.0,
        now=now,
    )
    painter.end()

    color = image.pixelColor(70, 30)
    assert color.alpha() > 40
    assert color.blue() > color.red() + 30


def test_pen_stroke_has_no_missing_segments_at_high_dpi(qapp):
    controller = CanvasController(Document(800, 600))
    overlay = OverlayWindow(QGuiApplication.primaryScreen(), controller)
    overlay._renderer = RasterRenderer(
        QPointF(0, 0),
        QSizeF(overlay.width(), overlay.height()),
        1.25,
    )
    controller.segment_added.connect(overlay.render_segment)
    controller.stroke_finished.connect(overlay.commit_stroke)

    controller.begin(QPointF(20, 50))
    for x in range(28, 380, 4):
        controller.move(QPointF(x, 50))
    controller.end(QPointF(380, 50))

    image = QImage(overlay.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    overlay.render(painter, QPoint(0, 0))
    painter.end()

    for x in range(30, 370, 20):
        found = any(
            image.pixelColor(x, y).alpha() > 128
            for y in range(44, 57)
        )
        assert found, f"no ink near x={x}"
    overlay.deleteLater()


def test_dark_ink_lifts_dark_colors_and_preserves_alpha(qapp):
    from desktop_notes.core.rendering import dark_ink

    lifted = dark_ink(QColor("#111111"))
    assert lifted.lightness() > 200

    red = QColor("#E53935")
    adjusted = dark_ink(red)
    assert abs(adjusted.hue() - red.hue()) <= 2
    assert adjusted.lightness() >= red.lightness()

    translucent = dark_ink(QColor(20, 20, 20, 120))
    assert translucent.alpha() == 120


def test_renderer_applies_display_ink_mapper(qapp):
    from desktop_notes.core.rendering import dark_ink

    renderer = RasterRenderer(QPointF(0, 0), QSizeF(240, 120), 1.0, ink_mapper=dark_ink)
    renderer.add_stroke(
        Stroke(
            tool=Tool.PEN,
            color=QColor("#111111"),
            width=6.0,
            points=[QPointF(20, 60), QPointF(220, 60)],
        )
    )
    color = renderer.cache.pixelColor(120, 60)
    assert color.alpha() > 128
    assert color.lightness() > 200
