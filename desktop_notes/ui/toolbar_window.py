"""Floating annotation toolbar window."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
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
        self.adjustSize()
        self.setFixedSize(self.sizeHint())

        self._drag_offset: QPoint | None = None
        self.panel.grip.installEventFilter(self)
        self._restore_position()
        self._install_shortcuts(controller)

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
        self.settings.sync()

    def moveEvent(self, event: object) -> None:
        super().moveEvent(event)
        if self.isVisible() and self._drag_offset is None:
            self.settings.set("toolbar/x", self.x())
            self.settings.set("toolbar/y", self.y())

    # ------------------------------------------------------------------ drag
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
        return super().eventFilter(watched, event)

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
        self.adjustSize()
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
