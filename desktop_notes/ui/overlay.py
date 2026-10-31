"""One translucent drawing surface per screen."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QScreen,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from desktop_notes.core.controller import CanvasController
from desktop_notes.core.geometry import expanded, segment_rect
from desktop_notes.core.renderer import RasterRenderer
from desktop_notes.core.rendering import draw_laser, draw_stroke
from desktop_notes.core.tools import Tool
from desktop_notes.platform_win.click_through import set_click_through as apply_click_through

TOOL_KEYS = {
    Qt.Key.Key_P: Tool.PEN,
    Qt.Key.Key_H: Tool.HIGHLIGHTER,
    Qt.Key.Key_E: Tool.ERASER,
    Qt.Key.Key_L: Tool.LINE,
    Qt.Key.Key_R: Tool.RECT,
    Qt.Key.Key_O: Tool.ELLIPSE,
    Qt.Key.Key_A: Tool.ARROW,
    Qt.Key.Key_T: Tool.TEXT,
    Qt.Key.Key_G: Tool.LASER,
}


class OverlayWindow(QWidget):
    hide_requested = Signal()
    activated = Signal(object)

    def __init__(self, screen: QScreen, controller: CanvasController) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.screen = screen
        self.controller = controller
        self.origin = QPointF()
        self._renderer: RasterRenderer | None = None
        self._background: QPixmap | None = None
        self._click_through = False
        self._cursor_pos: QPointF | None = None
        self._preview_rect = QRectF()
        self._laser_rect = QRectF()
        self._toolbar: QWidget | None = None

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        self._apply_screen(screen)
        self._update_cursor_shape()
        screen.geometryChanged.connect(self._on_screen_geometry)
        screen.physicalDotsPerInchChanged.connect(self._on_screen_geometry)

        controller.preview_changed.connect(self._refresh_preview)
        controller.laser_changed.connect(self.set_laser_rect)
        controller.tool_changed.connect(self._on_tool_changed)
        controller.width_changed.connect(self._on_width_changed)
        controller.color_changed.connect(self._on_color_changed)

    # ------------------------------------------------------------------ screen
    def _apply_screen(self, screen: QScreen) -> None:
        self.screen = screen
        geometry = screen.geometry()
        self.setGeometry(geometry)
        self.origin = QPointF(geometry.topLeft())
        self._renderer = RasterRenderer(
            self.origin,
            QSizeF(geometry.size()),
            screen.devicePixelRatio(),
        )
        self._renderer.rebuild(self.controller.document)
        self._background = None
        self._preview_rect = QRectF()
        self._laser_rect = QRectF()

    def update_screen(self, screen: QScreen) -> None:
        self._apply_screen(screen)
        self._update_cursor_shape()
        self.update()

    def _on_screen_geometry(self) -> None:
        self.update_screen(self.screen)

    def document_rect(self) -> QRectF:
        if self._renderer is None:
            return QRectF()
        return self._renderer.document_rect()

    def _to_document(self, point: QPointF) -> QPointF:
        return point + self.origin

    def _to_local(self, rect: QRectF) -> QRect:
        return QRectF(
            rect.x() - self.origin.x(),
            rect.y() - self.origin.y(),
            rect.width(),
            rect.height(),
        ).toAlignedRect()

    # ------------------------------------------------------------------ rendering
    def paintEvent(self, _event: QPaintEvent) -> None:
        if self._renderer is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Layered windows are hit-tested per pixel on Windows: fully transparent
        # areas let clicks fall through to the desktop. An alpha of 1 is
        # invisible but keeps the whole surface interactive.
        painter.fillRect(QRectF(self.rect()), QColor(0, 0, 0, 1))

        if self._background is not None and not self._background.isNull():
            painter.drawPixmap(
                QRectF(self.rect()),
                self._background,
                QRectF(self._background.rect()),
            )

        cache = self._renderer.cache
        painter.drawImage(
            QRectF(0, 0, self.width(), self.height()),
            cache,
            QRectF(cache.rect()),
        )

        preview = self.controller.preview_stroke
        if preview is not None:
            painter.save()
            painter.translate(-self.origin)
            draw_stroke(painter, preview)
            painter.restore()

        points = self.controller.laser_points
        if points:
            draw_laser(
                painter,
                points,
                self.origin,
                self.controller.color,
                self.controller.width,
            )

        self._paint_eraser_cursor(painter)
        painter.end()

    def _paint_eraser_cursor(self, painter: QPainter) -> None:
        if self._click_through or self.controller.tool is not Tool.ERASER:
            return
        if self._cursor_pos is None:
            return
        radius = max(3.0, self.controller.width / 2.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        dark = QPen(QColor(0, 0, 0, 110), 3.0)
        painter.setPen(dark)
        painter.drawEllipse(self._cursor_pos, radius, radius)
        painter.setPen(QPen(QColor(255, 255, 255, 230), 1.2))
        painter.drawEllipse(self._cursor_pos, radius, radius)

    def render_segment(self, stroke: object, a: QPointF, b: QPointF) -> None:
        if self._renderer is None:
            return
        self._renderer.add_segment(stroke, a, b)  # type: ignore[arg-type]
        dirty = expanded(segment_rect(a, b), stroke.width / 2.0 + 3.0)  # type: ignore[attr-defined]
        if self.document_rect().intersects(dirty):
            self.update(self._to_local(dirty))

    def commit_stroke(self, stroke: object) -> None:
        if self._renderer is None:
            return
        tool = stroke.tool  # type: ignore[attr-defined]
        if tool is not Tool.ERASER:
            self._renderer.add_stroke(stroke)  # type: ignore[arg-type]
        self._preview_rect = QRectF()
        self.update(self._to_local(stroke.bounds()))  # type: ignore[attr-defined]

    def rebuild(self) -> None:
        if self._renderer is None:
            return
        self._renderer.rebuild(self.controller.document)
        self._preview_rect = QRectF()
        self._laser_rect = QRectF()
        self.update()

    def _refresh_preview(self) -> None:
        preview = self.controller.preview_stroke
        new_rect = preview.bounds() if preview is not None else QRectF()
        combined = self._preview_rect.united(new_rect)
        self._preview_rect = new_rect
        if combined.isNull():
            return
        self.update(self._to_local(expanded(combined, 4.0)))

    def set_laser_rect(self, rect: object) -> None:
        new_rect = QRectF(rect)  # type: ignore[arg-type]
        combined = self._laser_rect.united(new_rect)
        self._laser_rect = new_rect
        if combined.isNull():
            return
        self.update(self._to_local(expanded(combined, 14.0)))

    # ------------------------------------------------------------------ modes
    def set_frozen_background(self, pixmap: QPixmap | None) -> None:
        self._background = pixmap
        self.update()

    @property
    def frozen_background(self) -> QPixmap | None:
        return self._background

    def clear_frozen_background(self) -> None:
        self._background = None
        self.update()

    def set_click_through(self, enabled: bool) -> None:
        self._click_through = enabled
        apply_click_through(self, enabled)
        self._update_cursor_shape()
        self.update()

    def set_toolbar(self, toolbar: QWidget) -> None:
        """Register the floating toolbar so clicks over it never start strokes."""
        self._toolbar = toolbar

    def _on_tool_changed(self, _tool: object) -> None:
        self._update_cursor_shape()
        self.update()

    def _on_width_changed(self, _width: int) -> None:
        if self.controller.tool is Tool.ERASER or self.controller.laser_active:
            self.update()

    def _on_color_changed(self, _color: object) -> None:
        if self.controller.laser_active:
            self.update()

    def _update_cursor_shape(self) -> None:
        if self._click_through:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        tool = self.controller.tool
        if tool is Tool.ERASER:
            self.setCursor(Qt.CursorShape.BlankCursor)
        elif tool is Tool.TEXT:
            self.setCursor(Qt.CursorShape.IBeamCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    # ------------------------------------------------------------------ input
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._click_through or event.button() != Qt.MouseButton.LeftButton:
            return
        local = event.position()
        if (
            self._toolbar is not None
            and self._toolbar.isVisible()
            and self._toolbar.frameGeometry().contains(self.mapToGlobal(local.toPoint()))
        ):
            self._toolbar.raise_()
            return
        self._cursor_pos = local
        self.activated.emit(self.screen)
        self.controller.begin(self._to_document(local))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._click_through:
            return
        local = event.position()
        previous = self._cursor_pos
        self._cursor_pos = local
        if self.controller.tool is Tool.ERASER:
            radius = max(3.0, self.controller.width / 2.0)
            anchor = previous or local
            old = QRectF(
                anchor.x() - radius - 2,
                anchor.y() - radius - 2,
                radius * 2 + 4,
                radius * 2 + 4,
            )
            new = QRectF(
                local.x() - radius - 2,
                local.y() - radius - 2,
                radius * 2 + 4,
                radius * 2 + 4,
            )
            self.update(old.united(new).toAlignedRect())
        if self.controller.drawing:
            self.controller.move(self._to_document(local))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._click_through or event.button() != Qt.MouseButton.LeftButton:
            return
        self.controller.end(self._to_document(event.position()))

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if not delta:
            super().wheelEvent(event)
            return
        steps = int(delta / 120) or (1 if delta > 0 else -1)
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            steps *= 4
        self.controller.adjust_width(steps)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.hide_requested.emit()
            return
        modifiers = event.modifiers()
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_Z and modifiers & Qt.KeyboardModifier.ShiftModifier:
                self.controller.redo()
                return
            if key == Qt.Key.Key_Z:
                self.controller.undo()
                return
            if key == Qt.Key.Key_Y:
                self.controller.redo()
                return
        if modifiers == Qt.KeyboardModifier.NoModifier and key in TOOL_KEYS:
            self.controller.set_tool(TOOL_KEYS[key])
            return
        super().keyPressEvent(event)

    def enterEvent(self, event: object) -> None:
        if self.controller.tool is Tool.ERASER and not self._click_through:
            self.setCursor(Qt.CursorShape.BlankCursor)
        super().enterEvent(event)

    def closeEvent(self, event: object) -> None:
        self.hide()
        event.ignore()

    def screen_name(self) -> str:
        return self.screen.name()
