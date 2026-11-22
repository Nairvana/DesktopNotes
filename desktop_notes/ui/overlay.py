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
    QRegion,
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
    Qt.Key.Key_B: Tool.PEN,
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
    selection_completed = Signal(object)
    selection_cancelled = Signal()
    click_through_toggle_requested = Signal()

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
        self._capture_mask: QRectF | None = None
        self._selection_mode = False
        self._select_start: QPointF | None = None
        self._select_current: QPointF | None = None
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

        mask = self._capture_mask
        if mask is not None:
            painter.save()
            painter.setClipRegion(
                QRegion(self.rect()).subtracted(
                    QRegion(mask.toAlignedRect().adjusted(-1, -1, 1, 1))
                )
            )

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
        if self._selection_mode:
            self._paint_selection(painter)
        if mask is not None:
            painter.restore()
        painter.end()

    def _paint_eraser_cursor(self, painter: QPainter) -> None:
        if self._selection_mode or self._click_through or self.controller.tool is not Tool.ERASER:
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

    def _paint_selection(self, painter: QPainter) -> None:
        full = QRectF(self.rect())
        dim = QColor(0, 0, 0, 110)
        if self._select_start is None or self._select_current is None:
            painter.fillRect(full, dim)
            return
        rect = QRectF(self._select_start, self._select_current).normalized().intersected(full)
        if rect.width() < 1 or rect.height() < 1:
            painter.fillRect(full, dim)
            return
        painter.fillRect(QRectF(0, 0, full.width(), rect.top()), dim)
        painter.fillRect(
            QRectF(0, rect.bottom(), full.width(), full.height() - rect.bottom()), dim
        )
        painter.fillRect(QRectF(0, rect.top(), rect.left(), rect.height()), dim)
        painter.fillRect(
            QRectF(rect.right(), rect.top(), full.width() - rect.right(), rect.height()), dim
        )

        pen = QPen(QColor(255, 255, 255, 235), 1.5)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)

        label = f"{max(1, round(rect.width()))} x {max(1, round(rect.height()))}"
        metrics = painter.fontMetrics()
        label_rect = QRectF(metrics.boundingRect(label)).adjusted(-6, -3, 6, 3)
        top = rect.top() - label_rect.height() - 6
        if top < 0:
            top = rect.top() + 6
        label_rect.moveTopLeft(QPointF(rect.left() + 6, top))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 180))
        painter.drawRoundedRect(label_rect, 4, 4)
        painter.setPen(QColor(255, 255, 255, 235))
        painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, label)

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

    @property
    def selection_mode(self) -> bool:
        return self._selection_mode

    def set_capture_mask(self, rect: QRectF | None) -> None:
        """Leave the given local area transparent while the screen is grabbed."""
        mask = QRectF(rect) if rect is not None else None
        if self._capture_mask == mask:
            return
        self._capture_mask = mask
        self.update()

    def set_selection_mode(self, enabled: bool) -> None:
        self._selection_mode = enabled
        self._select_start = None
        self._select_current = None
        if enabled:
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.releaseKeyboard()
            self._update_cursor_shape()
        self.update()

    def _selection_point(self, point: QPointF) -> QPointF:
        return QPointF(
            min(max(0.0, point.x()), float(self.width())),
            min(max(0.0, point.y()), float(self.height())),
        )

    def _cancel_selection(self) -> None:
        if not self._selection_mode:
            return
        self._select_start = None
        self._select_current = None
        self.releaseKeyboard()
        self.update()
        self.selection_cancelled.emit()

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
        if self._selection_mode:
            self.setCursor(Qt.CursorShape.CrossCursor)
            return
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
        if self._capture_mask is not None:
            event.accept()
            return
        if self._selection_mode:
            if event.button() == Qt.MouseButton.RightButton:
                self._cancel_selection()
            elif event.button() == Qt.MouseButton.LeftButton:
                self.grabKeyboard()
                self._cursor_pos = event.position()
                self._select_start = self._selection_point(event.position())
                self._select_current = self._select_start
                self.activated.emit(self.screen)
            event.accept()
            return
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
        if self._capture_mask is not None:
            return
        if self._selection_mode:
            if self._select_start is not None:
                previous = (
                    QRectF(self._select_start, self._select_current).normalized()
                    if self._select_current is not None
                    else QRectF()
                )
                self._cursor_pos = event.position()
                self._select_current = self._selection_point(event.position())
                current = QRectF(self._select_start, self._select_current).normalized()
                dirty = previous.united(current).adjusted(-10, -40, 100, 10)
                dirty = dirty.intersected(QRectF(self.rect()))
                if not dirty.isEmpty():
                    self.update(dirty.toAlignedRect())
            return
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
        if self._capture_mask is not None:
            event.accept()
            return
        if self._selection_mode:
            if event.button() != Qt.MouseButton.LeftButton:
                return
            start = self._select_start
            current = self._select_current
            self._select_start = None
            self._select_current = None
            self.releaseKeyboard()
            if start is None or current is None:
                return
            rect = QRectF(start, current).normalized().intersected(QRectF(self.rect()))
            if rect.width() < 4 or rect.height() < 4:
                self.selection_cancelled.emit()
                return
            document_rect = QRectF(rect.topLeft() + self.origin, rect.size())
            self.selection_completed.emit(document_rect)
            return
        if self._click_through or event.button() != Qt.MouseButton.LeftButton:
            return
        self.controller.end(self._to_document(event.position()))

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._capture_mask is not None:
            event.accept()
            return
        if self._selection_mode:
            event.accept()
            return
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
        if self._capture_mask is not None:
            event.accept()
            return
        key = event.key()
        if self._selection_mode:
            if key == Qt.Key.Key_Escape:
                self._cancel_selection()
            else:
                super().keyPressEvent(event)
            return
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
        if modifiers == Qt.KeyboardModifier.NoModifier and key == Qt.Key.Key_I:
            self.click_through_toggle_requested.emit()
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
