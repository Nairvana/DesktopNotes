"""Zoomable notebook page canvas and its editor toolbar."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPalette,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QToolButton,
    QToolTip,
    QWidget,
)

from desktop_notes.core.controller import CanvasController
from desktop_notes.core.geometry import expanded, segment_rect
from desktop_notes.core.renderer import RasterRenderer
from desktop_notes.core.rendering import dark_ink, draw_laser, draw_stroke
from desktop_notes.core.tools import Tool, width_range
from desktop_notes.i18n import tr
from desktop_notes.ui.icons import icon
from desktop_notes.ui.pickers import ColorPopup, WidthPopup
from desktop_notes.ui.theme import icon_color
from desktop_notes.ui.tool_panel import (
    TOOL_BUTTONS,
    ColorButton,
    EraserButton,
    eraser_tooltip,
)

PAGE_MARGIN = 12
MIN_ZOOM = 0.2
MAX_ZOOM = 1.5
GRID_STEP = 24.0

PAPER_LIGHT = QColor("#FFFFFF")
PAPER_DARK = QColor("#252423")
GRID_LIGHT = QColor("#D9D5D0")
GRID_DARK = QColor("#3F3C3A")
BORDER_LIGHT = QColor(0, 0, 0, 18)
BORDER_DARK = QColor(255, 255, 255, 22)
SHADOW_LIGHT = QColor(0, 0, 0, 26)
SHADOW_DARK = QColor(0, 0, 0, 96)

EDITOR_TOOLS = tuple(
    entry for entry in TOOL_BUTTONS if entry[0] is not Tool.LASER
)


class PageCanvas(QWidget):
    zoom_requested = Signal(float)
    escape_requested = Signal()

    def __init__(self, controller: CanvasController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._zoom = 0.5
        self._renderer: RasterRenderer | None = None
        self._background: QImage | None = None
        self._dot_grid = True
        self._preview_rect = QRectF()
        self._laser_rect = QRectF()
        self._cursor_pos: QPointF | None = None

        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._connect_controller(controller)
        self.set_page(controller)

    # ------------------------------------------------------------------ setup
    def _connect_controller(self, controller: CanvasController) -> None:
        controller.segment_added.connect(self._on_segment)
        controller.stroke_finished.connect(self._on_stroke)
        controller.document_rebuilt.connect(self._on_rebuilt)
        controller.preview_changed.connect(self._refresh_preview)
        controller.laser_changed.connect(self._set_laser)
        controller.tool_changed.connect(self._on_tool_changed)
        controller.width_changed.connect(self._on_width_changed)
        controller.color_changed.connect(self._on_color_changed)

    def set_controller(self, controller: CanvasController) -> None:
        self.controller = controller
        self._connect_controller(controller)
        self.set_page(controller)
        self._update_cursor_shape()

    def set_page(self, controller: CanvasController) -> None:
        document = controller.document
        width = document.width if document.width > 0 else 1920.0
        height = document.height if document.height > 0 else 1080.0
        document.width = width
        document.height = height
        self._page_size = QSizeF(width, height)
        self._rebuild_renderer()
        self._update_size()

    def _rebuild_renderer(self) -> None:
        scale = max(0.1, self._zoom * self.devicePixelRatioF())
        self._renderer = RasterRenderer(
            QPointF(0, 0),
            self._page_size,
            scale,
            ink_mapper=dark_ink if self._dark_ink() else None,
        )
        self._renderer.rebuild(self.controller.document)

    def _is_dark(self) -> bool:
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _dark_ink(self) -> bool:
        background = self._background
        has_background = background is not None and not background.isNull()
        return not has_background and self._is_dark()

    def refresh_theme(self) -> None:
        self._rebuild_renderer()
        self.update()

    def _update_size(self) -> None:
        width = self._page_size.width() * self._zoom + PAGE_MARGIN * 2
        height = self._page_size.height() * self._zoom + PAGE_MARGIN * 2
        self.setFixedSize(max(1, int(width)), max(1, int(height)))
        self.update()

    # ------------------------------------------------------------------ zoom & grid
    @property
    def zoom(self) -> float:
        return self._zoom

    def set_zoom(self, zoom: float, maximum: float = MAX_ZOOM) -> float:
        value = max(MIN_ZOOM, min(maximum, float(zoom)))
        if abs(value - self._zoom) < 1e-4:
            return self._zoom
        self._zoom = value
        self._preview_rect = QRectF()
        self._laser_rect = QRectF()
        self._rebuild_renderer()
        self._update_size()
        return self._zoom

    def zoom_to_fit(self, viewport: QSize) -> float:
        """Scale the page until one pair of edges reaches the viewport border.

        The fit has no percentage ceiling: the limiting axis is exactly the
        viewport, so the rendered size stays bounded by the window.
        """
        if viewport.width() <= 0 or viewport.height() <= 0:
            return self._zoom
        available_w = max(50, viewport.width() - PAGE_MARGIN * 2)
        available_h = max(50, viewport.height() - PAGE_MARGIN * 2)
        zoom = min(
            available_w / self._page_size.width(),
            available_h / self._page_size.height(),
        )
        return self.set_zoom(zoom, math.inf)

    def set_dot_grid(self, enabled: bool) -> None:
        self._dot_grid = enabled
        self.update()

    def set_background(self, image: QImage | None) -> None:
        had_background = self._background is not None
        self._background = image
        has_background = image is not None and not image.isNull()
        if had_background != has_background:
            self._rebuild_renderer()
        self.update()

    @property
    def background(self) -> QImage | None:
        return self._background

    @property
    def dot_grid(self) -> bool:
        return self._dot_grid

    @property
    def page_rect(self) -> QRectF:
        return QRectF(
            PAGE_MARGIN,
            PAGE_MARGIN,
            self._page_size.width() * self._zoom,
            self._page_size.height() * self._zoom,
        )

    # ------------------------------------------------------------------ painting
    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Window))

        dark = self._is_dark()
        page = self.page_rect
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(SHADOW_DARK if dark else SHADOW_LIGHT)
        painter.drawRoundedRect(page.translated(0, 4), 3, 3)
        painter.setBrush(PAPER_DARK if dark else PAPER_LIGHT)
        painter.drawRoundedRect(page, 2, 2)
        painter.setPen(QPen(BORDER_DARK if dark else BORDER_LIGHT, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(page.adjusted(0.5, 0.5, -0.5, -0.5), 2, 2)

        if self._background is not None and not self._background.isNull():
            painter.drawImage(page, self._background)
        elif self._dot_grid:
            self._paint_grid(painter, page, dark)

        if self._renderer is not None:
            cache = self._renderer.cache
            painter.drawImage(page, cache, QRectF(cache.rect()))

        painter.save()
        painter.translate(PAGE_MARGIN, PAGE_MARGIN)
        painter.scale(self._zoom, self._zoom)
        preview = self.controller.preview_stroke
        if preview is not None:
            draw_stroke(painter, preview, dark_ink if self._dark_ink() else None)
        if self.controller.laser_points:
            laser_color = self.controller.color
            if self._dark_ink():
                laser_color = dark_ink(QColor(laser_color))
            draw_laser(
                painter,
                self.controller.laser_points,
                QPointF(0, 0),
                laser_color,
                self.controller.width,
            )
        painter.restore()

        self._paint_eraser_cursor(painter)
        painter.end()

    def _paint_grid(self, painter: QPainter, page: QRectF, dark: bool) -> None:
        if GRID_STEP * self._zoom < 9:
            return
        painter.save()
        painter.setClipRect(page)
        painter.translate(PAGE_MARGIN, PAGE_MARGIN)
        painter.scale(self._zoom, self._zoom)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(GRID_DARK if dark else GRID_LIGHT)
        radius = max(0.8, 1.1 / self._zoom)
        x = GRID_STEP
        while x < self._page_size.width():
            y = GRID_STEP
            while y < self._page_size.height():
                painter.drawEllipse(QPointF(x, y), radius, radius)
                y += GRID_STEP
            x += GRID_STEP
        painter.restore()

    def _paint_eraser_cursor(self, painter: QPainter) -> None:
        if self.controller.tool is not Tool.ERASER or self._cursor_pos is None:
            return
        radius = max(3.0, self.controller.width * self._zoom / 2.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(0, 0, 0, 110), 3.0))
        painter.drawEllipse(self._cursor_pos, radius, radius)
        painter.setPen(QPen(QColor(255, 255, 255, 230), 1.2))
        painter.drawEllipse(self._cursor_pos, radius, radius)

    # ------------------------------------------------------------------ coords
    def _to_document(self, local: QPointF) -> QPointF:
        return QPointF(
            (local.x() - PAGE_MARGIN) / self._zoom,
            (local.y() - PAGE_MARGIN) / self._zoom,
        )

    def _to_local_rect(self, rect: QRectF) -> QRectF:
        return QRectF(
            rect.x() * self._zoom + PAGE_MARGIN,
            rect.y() * self._zoom + PAGE_MARGIN,
            rect.width() * self._zoom,
            rect.height() * self._zoom,
        )

    # ------------------------------------------------------------------ controller hooks
    def _on_segment(self, stroke: object, a: QPointF, b: QPointF) -> None:
        if self._renderer is None:
            return
        self._renderer.add_segment(stroke, a, b)  # type: ignore[arg-type]
        dirty = expanded(segment_rect(a, b), stroke.width / 2.0 + 3.0)  # type: ignore[attr-defined]
        self.update(self._to_local_rect(dirty).toAlignedRect().adjusted(-2, -2, 2, 2))

    def _on_stroke(self, stroke: object) -> None:
        if self._renderer is None:
            return
        if stroke.tool is not Tool.ERASER:  # type: ignore[attr-defined]
            self._renderer.add_stroke(stroke)  # type: ignore[arg-type]
        self._preview_rect = QRectF()
        self.update(self._to_local_rect(stroke.bounds()).toAlignedRect().adjusted(-2, -2, 2, 2))  # type: ignore[attr-defined]

    def _on_rebuilt(self) -> None:
        if self._renderer is not None:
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
        self.update(self._to_local_rect(expanded(combined, 4.0)).toAlignedRect())

    def _set_laser(self, rect: object) -> None:
        new_rect = QRectF(rect)  # type: ignore[arg-type]
        combined = self._laser_rect.united(new_rect)
        self._laser_rect = new_rect
        if combined.isNull():
            return
        self.update(self._to_local_rect(expanded(combined, 14.0)).toAlignedRect())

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
        tool = self.controller.tool
        if tool is Tool.ERASER:
            self.setCursor(Qt.CursorShape.BlankCursor)
        elif tool is Tool.TEXT:
            self.setCursor(Qt.CursorShape.IBeamCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    # ------------------------------------------------------------------ input
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        local = event.position()
        if not self.page_rect.contains(local):
            return
        self._cursor_pos = local
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.controller.begin(self._to_document(local))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        local = event.position()
        previous = self._cursor_pos
        self._cursor_pos = local
        if self.controller.tool is Tool.ERASER:
            radius = max(3.0, self.controller.width * self._zoom / 2.0)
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
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.controller.end(self._to_document(event.position()))

    def wheelEvent(self, event: QWheelEvent) -> None:
        modifiers = event.modifiers()
        delta = event.angleDelta().y()
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            if delta:
                self.zoom_requested.emit(1.12 if delta > 0 else 1.0 / 1.12)
            event.accept()
            return
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            # Keep a way to scroll a zoomed-in page.
            super().wheelEvent(event)
            return
        if not delta:
            super().wheelEvent(event)
            return
        steps = int(delta / 120) or (1 if delta > 0 else -1)
        self.controller.adjust_width(steps)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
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
        if modifiers == Qt.KeyboardModifier.NoModifier:
            if key == Qt.Key.Key_Escape:
                self.escape_requested.emit()
                return
            mapping = {
                Qt.Key.Key_P: Tool.PEN,
                Qt.Key.Key_B: Tool.PEN,
                Qt.Key.Key_H: Tool.HIGHLIGHTER,
                Qt.Key.Key_E: Tool.ERASER,
                Qt.Key.Key_L: Tool.LINE,
                Qt.Key.Key_R: Tool.RECT,
                Qt.Key.Key_O: Tool.ELLIPSE,
                Qt.Key.Key_A: Tool.ARROW,
                Qt.Key.Key_T: Tool.TEXT,
            }
            if key in mapping:
                self.controller.set_tool(mapping[key])
                return
        super().keyPressEvent(event)


class EditorToolbar(QFrame):
    export_requested = Signal(str)
    zoom_in_requested = Signal()
    zoom_out_requested = Signal()
    fit_requested = Signal()
    grid_toggled = Signal(bool)

    def __init__(self, controller: CanvasController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("editorBar")
        self.controller = controller
        self._buttons: dict[Tool, QToolButton] = {}
        self._icon_names = {tool: icon_name for tool, icon_name, _label in EDITOR_TOOLS}
        self.eraser_button: EraserButton | None = None
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._color_popup: ColorPopup | None = None
        self._width_popup: WidthPopup | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 5, 10, 5)
        layout.setSpacing(2)

        tone = icon_color().name()
        for tool, icon_name, label in EDITOR_TOOLS:
            if tool is Tool.ERASER:
                eraser = EraserButton(self)
                eraser.mode_toggle_requested.connect(self._toggle_eraser_mode)
                self.eraser_button = eraser
                button: QToolButton = eraser
            else:
                button = QToolButton(self)
            button.setCheckable(True)
            button.setIcon(icon(icon_name, tone, 19))
            button.setIconSize(QSize(19, 19))
            button.setFixedSize(32, 32)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(tr(label))
            button.clicked.connect(lambda _checked=False, value=tool: self.controller.set_tool(value))
            self._group.addButton(button)
            self._buttons[tool] = button
            layout.addWidget(button)

        layout.addWidget(self._separator())

        self.color_button = ColorButton(self, outline=tone, hover=tone)
        self.color_button.setToolTip(tr("Color"))
        self.color_button.clicked.connect(self._open_color_popup)
        layout.addWidget(self.color_button)

        self.width_button = QToolButton(self)
        self.width_button.setObjectName("widthButton")
        self.width_button.setFixedHeight(30)
        self.width_button.setMinimumWidth(46)
        self.width_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.width_button.clicked.connect(self._open_width_popup)
        layout.addWidget(self.width_button)

        layout.addWidget(self._separator())

        self.undo_button = self._action("undo", tr("Undo"), self.controller.undo)
        self.redo_button = self._action("redo", tr("Redo"), self.controller.redo)
        self.clear_button = self._action("trash", tr("Clear"), self.controller.clear)
        self.undo_button.setEnabled(False)
        self.redo_button.setEnabled(False)
        layout.addWidget(self.undo_button)
        layout.addWidget(self.redo_button)
        layout.addWidget(self.clear_button)

        layout.addStretch(1)

        self.grid_button = self._action("grid", tr("Show grid"), None, checkable=True)
        self.grid_button.toggled.connect(self.grid_toggled)
        self.grid_button.toggled.connect(self._sync_grid_icon)
        self.zoom_out_button = self._action(
            "zoom_out", tr("Zoom out"), lambda: self.zoom_out_requested.emit()
        )
        self.zoom_label = QLabel("100%", self)
        self.zoom_label.setObjectName("zoomLabel")
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_in_button = self._action(
            "zoom_in", tr("Zoom in"), lambda: self.zoom_in_requested.emit()
        )
        self.fit_button = self._action("fit", tr("Fit"), lambda: self.fit_requested.emit())
        layout.addWidget(self.grid_button)
        layout.addWidget(self.zoom_out_button)
        layout.addWidget(self.zoom_label)
        layout.addWidget(self.zoom_in_button)
        layout.addWidget(self.fit_button)

        layout.addWidget(self._separator())

        self.export_button = self._action("save", tr("Export"), None)
        self.export_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.export_button)
        menu.addAction(tr("Export PNG"), lambda: self.export_requested.emit("png"))
        menu.addAction(tr("Export PDF"), lambda: self.export_requested.emit("pdf"))
        self.export_button.setMenu(menu)
        layout.addWidget(self.export_button)

        self._connect_controller(controller)
        self._sync_tool(controller.tool)
        self.color_button.set_color(controller.color)
        self._sync_width(controller.width)
        self._sync_eraser_tooltip(controller.eraser_mode)

    def set_controller(self, controller: CanvasController) -> None:
        self.controller = controller
        self._connect_controller(controller)
        self._sync_tool(controller.tool)
        self.color_button.set_color(controller.color)
        self._sync_width(controller.width)
        self._sync_eraser_tooltip(controller.eraser_mode)
        self.undo_button.setEnabled(controller.undo_stack.canUndo())
        self.redo_button.setEnabled(controller.undo_stack.canRedo())

    def _connect_controller(self, controller: CanvasController) -> None:
        controller.tool_changed.connect(self._sync_tool)
        controller.color_changed.connect(self._sync_color)
        controller.width_changed.connect(self._sync_width)
        controller.eraser_mode_changed.connect(self._sync_eraser_tooltip)
        controller.undo_stack.canUndoChanged.connect(self.undo_button.setEnabled)
        controller.undo_stack.canRedoChanged.connect(self.redo_button.setEnabled)

    def refresh_icons(self) -> None:
        tone = icon_color().name()
        self._refresh_tool_icons()
        self._sync_grid_icon(self.grid_button.isChecked())
        for button, icon_name in (
            (self.undo_button, "undo"),
            (self.redo_button, "redo"),
            (self.clear_button, "trash"),
            (self.zoom_out_button, "zoom_out"),
            (self.zoom_in_button, "zoom_in"),
            (self.fit_button, "fit"),
            (self.export_button, "save"),
        ):
            button.setIcon(icon(icon_name, tone, 19))
        self.color_button.set_outline(tone, tone)

    # ------------------------------------------------------------------ build
    def _action(
        self,
        icon_name: str,
        tooltip: str,
        callback: object = None,
        *,
        checkable: bool = False,
    ) -> QToolButton:
        button = QToolButton(self)
        button.setIcon(icon(icon_name, icon_color(), 19))
        button.setIconSize(QSize(19, 19))
        button.setFixedSize(32, 32)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(tooltip)
        if checkable:
            button.setCheckable(True)
        if callback is not None:
            button.clicked.connect(callback)
        return button

    def _separator(self) -> QFrame:
        line = QFrame(self)
        line.setObjectName("editorSeparator")
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFixedHeight(24)
        return line

    # ------------------------------------------------------------------ state
    def _sync_tool(self, tool: Tool) -> None:
        target = self._buttons.get(tool)
        if target is not None and not target.isChecked():
            target.setChecked(True)
        for _value, button in self._buttons.items():
            if button is not target and button.isChecked():
                button.setChecked(False)
        self._refresh_tool_icons()
        self._sync_width(self.controller.width)
        self.update()

    def _sync_color(self, color: QColor) -> None:
        self.color_button.set_color(color)
        self.color_button.update()

    def _refresh_tool_icons(self) -> None:
        accent = self.palette().color(QPalette.ColorRole.Highlight).name()
        tone = icon_color().name()
        for tool, button in self._buttons.items():
            name = self._icon_names[tool]
            button.setIcon(icon(name, accent if button.isChecked() else tone, 19))

    def _sync_grid_icon(self, checked: bool | None = None) -> None:
        if checked is None:
            checked = self.grid_button.isChecked()
        accent = self.palette().color(QPalette.ColorRole.Highlight).name()
        tone = icon_color().name()
        self.grid_button.setIcon(icon("grid", accent if checked else tone, 19))

    def _sync_width(self, width: int) -> None:
        self.width_button.setText(f"{width}px")
        self.width_button.setToolTip(f"{tr('Width')}: {width}px")
        if self._width_popup is not None and self._width_popup.isVisible():
            minimum, maximum = width_range(self.controller.tool)
            self._width_popup.configure(minimum, maximum, width, self.controller.color)

    def _sync_eraser_tooltip(self, mode: str) -> None:
        if self.eraser_button is not None:
            self.eraser_button.setToolTip(eraser_tooltip(mode))

    def _toggle_eraser_mode(self) -> None:
        self.controller.toggle_eraser_mode()
        if self.eraser_button is not None:
            QToolTip.showText(
                QCursor.pos(),
                eraser_tooltip(self.controller.eraser_mode),
                self.eraser_button,
            )

    def set_zoom_label(self, zoom: float) -> None:
        self.zoom_label.setText(f"{round(zoom * 100)}%")

    def set_grid_checked(self, checked: bool) -> None:
        self.grid_button.blockSignals(True)
        self.grid_button.setChecked(checked)
        self.grid_button.blockSignals(False)
        self._sync_grid_icon(checked)

    def _open_color_popup(self) -> None:
        if self._color_popup is None:
            self._color_popup = ColorPopup(self)
            self._color_popup.color_selected.connect(self.controller.set_color)
        self._color_popup.set_current(self.controller.color)
        self._color_popup.show_near(self.color_button)

    def _open_width_popup(self) -> None:
        minimum, maximum = width_range(self.controller.tool)
        if self._width_popup is None:
            self._width_popup = WidthPopup(self)
            self._width_popup.width_changed.connect(self.controller.set_width)
        self._width_popup.configure(minimum, maximum, self.controller.width, self.controller.color)
        self._width_popup.show_near(self.width_button)
