"""Floating annotation toolbar window."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import QVBoxLayout, QWidget

from desktop_notes.core.controller import CanvasController
from desktop_notes.core.tools import Tool
from desktop_notes.services.settings import AppSettings
from desktop_notes.ui.tool_panel import ToolPanel

TOOL_SHORTCUTS = {
    "P": Tool.PEN,
    "H": Tool.HIGHLIGHTER,
    "E": Tool.ERASER,
    "L": Tool.LINE,
    "R": Tool.RECT,
    "O": Tool.ELLIPSE,
    "A": Tool.ARROW,
    "T": Tool.TEXT,
    "G": Tool.LASER,
}

SNAP_DISTANCE = 20
RESIZE_BORDER = 6
MIN_TOOLBAR_SIZE = QSize(160, 52)
MAX_TOOLBAR_SIZE = QSize(1600, 600)

RESIZE_CURSORS = {
    "l": Qt.CursorShape.SizeHorCursor,
    "r": Qt.CursorShape.SizeHorCursor,
    "t": Qt.CursorShape.SizeVerCursor,
    "b": Qt.CursorShape.SizeVerCursor,
    "tl": Qt.CursorShape.SizeFDiagCursor,
    "br": Qt.CursorShape.SizeFDiagCursor,
    "tr": Qt.CursorShape.SizeBDiagCursor,
    "bl": Qt.CursorShape.SizeBDiagCursor,
}


class ToolbarWindow(QWidget):
    hide_requested = Signal()

    def __init__(
        self,
        controller: CanvasController,
        settings: AppSettings,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.settings = settings
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("Desktop Notes")

        self.panel = ToolPanel(controller, self)
        self.panel.hide_requested.connect(self.hide_requested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.panel)

        self.setMinimumSize(MIN_TOOLBAR_SIZE)
        self.setMaximumSize(MAX_TOOLBAR_SIZE)

        self._drag_offset: QPoint | None = None
        self._resize_mode = ""
        self._resize_start = QPoint()
        self._resize_origin = QRect()
        self._layout_guard = False

        self.panel.setMouseTracking(True)
        self.panel.installEventFilter(self)
        self.panel.resize_grip.installEventFilter(self)
        self.panel.grip.installEventFilter(self)

        self._restore_size()
        self._restore_position()
        self._install_shortcuts(controller)

    # ------------------------------------------------------------------ size
    def _screen_bounds(self) -> tuple[int, int]:
        screen = QGuiApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is None:
            return MAX_TOOLBAR_SIZE.width(), MAX_TOOLBAR_SIZE.height()
        area = screen.availableGeometry()
        max_width = max(
            MIN_TOOLBAR_SIZE.width(),
            min(MAX_TOOLBAR_SIZE.width(), area.width() - 16),
        )
        max_height = max(
            MIN_TOOLBAR_SIZE.height(),
            min(MAX_TOOLBAR_SIZE.height(), area.height() - 32),
        )
        return max_width, max_height

    def _restore_size(self) -> None:
        width = self.settings.get_int("toolbar/width", -1)
        height = self.settings.get_int("toolbar/height", -1)
        if width <= 0:
            width = self.panel.sizeHint().width()
        if height <= 0:
            height = self.panel.heightForWidth(width)
        self._apply_size(width, height)

    def _apply_size(self, width: int, height: int) -> None:
        max_width, max_height = self._screen_bounds()
        width = max(MIN_TOOLBAR_SIZE.width(), min(max_width, int(width)))
        required = self.panel.heightForWidth(width)
        height = max(MIN_TOOLBAR_SIZE.height(), int(height), required)
        height = min(max_height, height)
        self.resize(width, height)

    def set_toolbar_size(self, width: int, height: int, *, save: bool = True) -> None:
        self._apply_size(width, height)
        self._keep_on_screen()
        if save:
            self._save_size()

    def reset_toolbar_size(self) -> None:
        natural = self.panel.sizeHint()
        self.set_toolbar_size(
            natural.width(),
            self.panel.heightForWidth(natural.width()),
        )

    def _save_size(self) -> None:
        self.settings.set("toolbar/width", self.width())
        self.settings.set("toolbar/height", self.height())
        self.settings.sync()

    def _keep_on_screen(self) -> None:
        screen = QGuiApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        x = max(area.left(), min(area.right() - self.width() + 1, self.x()))
        y = max(area.top(), min(area.bottom() - self.height() + 1, self.y()))
        if x != self.x() or y != self.y():
            self.move(x, y)

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        if self._layout_guard:
            return
        required = self.panel.heightForWidth(self.width())
        if self.height() < required:
            _max_width, max_height = self._screen_bounds()
            self._layout_guard = True
            try:
                self.resize(self.width(), min(required, max_height))
            finally:
                self._layout_guard = False

    # ------------------------------------------------------------------ position
    def _restore_position(self) -> None:
        x = self.settings.get_int("toolbar/x", -1)
        y = self.settings.get_int("toolbar/y", -1)
        if x < 0 or y < 0 or not self._visible_at(QPoint(x, y)):
            screen = QGuiApplication.primaryScreen()
            area = screen.availableGeometry() if screen else self.rect()
            x = area.center().x() - self.width() // 2
            y = area.top() + 18
        self.move(x, y)
        self._keep_on_screen()

    @staticmethod
    def _visible_at(point: QPoint) -> bool:
        probe = point + QPoint(12, 12)
        for screen in QGuiApplication.screens():
            if screen.availableGeometry().contains(probe):
                return True
        return False

    def _snap_and_save(self) -> None:
        screen = QGuiApplication.screenAt(self.frameGeometry().center())
        if screen is not None:
            area = screen.availableGeometry()
            x, y = self.x(), self.y()
            if abs(x - area.left()) <= SNAP_DISTANCE:
                x = area.left()
            elif abs(area.right() - (x + self.width() - 1)) <= SNAP_DISTANCE:
                x = area.right() - self.width() + 1
            if abs(y - area.top()) <= SNAP_DISTANCE:
                y = area.top()
            elif abs(area.bottom() - (y + self.height() - 1)) <= SNAP_DISTANCE:
                y = area.bottom() - self.height() + 1
            x = max(area.left(), min(area.right() - self.width() + 1, x))
            y = max(area.top(), min(area.bottom() - self.height() + 1, y))
            self.move(x, y)
        self.settings.set("toolbar/x", self.x())
        self.settings.set("toolbar/y", self.y())
        self._save_size()

    def moveEvent(self, event: object) -> None:
        super().moveEvent(event)
        if self.isVisible() and self._drag_offset is None:
            self.settings.set("toolbar/x", self.x())
            self.settings.set("toolbar/y", self.y())

    # ------------------------------------------------------------------ drag / resize
    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if watched is self.panel.grip:
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                return True
            if event.type() == QEvent.Type.MouseMove and self._drag_offset is not None:
                self.move(event.globalPosition().toPoint() - self._drag_offset)
                return True
            if event.type() == QEvent.Type.MouseButtonRelease and self._drag_offset is not None:
                self._drag_offset = None
                self._snap_and_save()
                return True
            if (
                event.type() == QEvent.Type.MouseButtonDblClick
                and event.button() == Qt.MouseButton.LeftButton
            ):
                self.reset_toolbar_size()
                return True
        if watched is self.panel.resize_grip:
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._start_resize("br", event.globalPosition().toPoint())
                return True
            if event.type() == QEvent.Type.MouseMove and self._resize_mode == "br":
                self._resize_to(event.globalPosition().toPoint())
                return True
            if event.type() == QEvent.Type.MouseButtonRelease and self._resize_mode == "br":
                self._finish_resize()
                return True
        if watched is self.panel:
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                mode = self._edge_at(event.position().toPoint())
                if mode:
                    self._start_resize(mode, event.globalPosition().toPoint())
                    return True
            if event.type() == QEvent.Type.MouseMove:
                if self._resize_mode and self._resize_mode != "br":
                    self._resize_to(event.globalPosition().toPoint())
                    return True
                if self._resize_mode != "br":
                    self._update_resize_cursor(event.position().toPoint())
            if (
                event.type() == QEvent.Type.MouseButtonRelease
                and self._resize_mode
                and self._resize_mode != "br"
            ):
                self._finish_resize()
                return True
            if event.type() == QEvent.Type.Leave and not self._resize_mode:
                self.panel.unsetCursor()
        return super().eventFilter(watched, event)

    def _edge_at(self, point: QPoint) -> str:
        if not self.rect().contains(point):
            return ""
        left = point.x() <= RESIZE_BORDER
        right = point.x() >= self.width() - RESIZE_BORDER
        top = point.y() <= RESIZE_BORDER
        bottom = point.y() >= self.height() - RESIZE_BORDER
        mode = ""
        if top:
            mode += "t"
        if bottom:
            mode += "b"
        if left:
            mode += "l"
        if right:
            mode += "r"
        return mode

    def _update_resize_cursor(self, point: QPoint) -> None:
        mode = self._edge_at(point)
        cursor = RESIZE_CURSORS.get(mode)
        if cursor is None:
            self.panel.unsetCursor()
        else:
            self.panel.setCursor(cursor)

    def _start_resize(self, mode: str, position: QPoint) -> None:
        self._resize_mode = mode
        self._resize_start = position
        self._resize_origin = self.geometry()
        self.panel.setCursor(RESIZE_CURSORS[mode])

    def _resize_to(self, position: QPoint) -> None:
        if not self._resize_mode:
            return
        delta = position - self._resize_start
        origin = self._resize_origin
        width = origin.width()
        height = origin.height()
        if "r" in self._resize_mode:
            width += delta.x()
        if "l" in self._resize_mode:
            width -= delta.x()
        if "b" in self._resize_mode:
            height += delta.y()
        if "t" in self._resize_mode:
            height -= delta.y()
        self._apply_size(width, height)
        if "l" in self._resize_mode:
            self.move(origin.right() - self.width() + 1, self.y())
        if "t" in self._resize_mode:
            self.move(self.x(), origin.bottom() - self.height() + 1)

    def _finish_resize(self) -> None:
        self._resize_mode = ""
        self.panel.unsetCursor()
        self._keep_on_screen()
        self._save_size()

    # ------------------------------------------------------------------ window
    def _install_shortcuts(self, controller: CanvasController) -> None:
        self._shortcuts: list[QShortcut] = []
        bindings = (
            ("Esc", lambda: self.hide_requested.emit()),
            ("Ctrl+Z", controller.undo),
            ("Ctrl+Y", controller.redo),
            ("Ctrl+Shift+Z", controller.redo),
        )
        for sequence, callback in bindings:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)
        for key, tool in TOOL_SHORTCUTS.items():
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(lambda value=tool: controller.set_tool(value))
            self._shortcuts.append(shortcut)

    def show_toolbar(self) -> None:
        max_width, max_height = self._screen_bounds()
        if self.width() > max_width or self.height() > max_height:
            self._apply_size(
                min(self.width(), max_width),
                min(self.height(), max_height),
            )
        self._keep_on_screen()
        self.show()
        self.raise_()
        self.activateWindow()

    def hide_toolbar(self) -> None:
        self._snap_and_save()
        self.hide()

    def closeEvent(self, event: QEvent) -> None:
        self._snap_and_save()
        self.hide()
        event.ignore()

    def refresh_position(self) -> None:
        if not self._visible_at(self.pos()):
            self._restore_position()
        else:
            self._keep_on_screen()
