"""Annotation toolbar contents bound to a CanvasController."""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QToolButton,
    QToolTip,
    QWidget,
)

from desktop_notes.core.controller import ERASER_PIXEL, ERASER_STROKE, CanvasController
from desktop_notes.core.tools import Tool, width_range
from desktop_notes.i18n import tr
from desktop_notes.ui.flow_layout import FlowLayout
from desktop_notes.ui.icons import icon
from desktop_notes.ui.pickers import ColorPopup, WidthPopup
from desktop_notes.ui.theme import TOOLBAR_COLORS, toolbar_qss
from desktop_notes.ui.toolbar_items import (
    DEFAULT_TOOLBAR_ORDER,
    ITEMS_BY_KEY,
    parse_toolbar_order,
)

ICON_COLOR = TOOLBAR_COLORS["text"]
ACTIVE_COLOR = TOOLBAR_COLORS["active"]
MUTED_COLOR = TOOLBAR_COLORS["muted"]
DANGER_COLOR = TOOLBAR_COLORS["danger"]

ICON_SIZE = 18
BUTTON_SIZE = 30

TOOL_BUTTONS: tuple[tuple[Tool, str, str], ...] = (
    (Tool.PEN, "pen", "Pen"),
    (Tool.HIGHLIGHTER, "highlighter", "Highlighter"),
    (Tool.ERASER, "eraser", "Eraser"),
    (Tool.LINE, "line", "Line"),
    (Tool.RECT, "rect", "Rectangle"),
    (Tool.ELLIPSE, "ellipse", "Ellipse"),
    (Tool.ARROW, "arrow", "Arrow"),
    (Tool.TEXT, "text", "Text"),
    (Tool.LASER, "laser", "Laser"),
)


def eraser_tooltip(mode: str) -> str:
    if mode == ERASER_PIXEL:
        return tr("Eraser: normal - right-click for whole stroke")
    return tr("Eraser: whole stroke - right-click for normal")


class EraserButton(QToolButton):
    mode_toggle_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stroke_mode = False

    def set_stroke_mode(self, enabled: bool) -> None:
        if enabled != self._stroke_mode:
            self._stroke_mode = enabled
            self.update()

    @property
    def stroke_mode(self) -> bool:
        return self._stroke_mode

    def paintEvent(self, event: object) -> None:
        super().paintEvent(event)
        if not self._stroke_mode:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(24, 23, 26), 1.2))
        painter.setBrush(QColor(ACTIVE_COLOR))
        painter.drawEllipse(QPoint(self.width() - 7, self.height() - 7), 2.6, 2.6)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.mode_toggle_requested.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class ColorButton(QToolButton):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        outline: str = "rgba(255, 255, 255, 0.85)",
        hover: str = "white",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("colorButton")
        self.setFixedSize(24, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._outline = outline
        self._hover = hover
        self._color = QColor("#E53935")
        self.set_color(self._color)

    def set_outline(self, outline: str, hover: str | None = None) -> None:
        self._outline = outline
        if hover is not None:
            self._hover = hover
        self.set_color(self._color)

    def set_color(self, color: QColor) -> None:
        self._color = QColor(color)
        name = self._color.name()
        self.setStyleSheet(
            "QToolButton#colorButton {"
            f" background-color: {name};"
            f" border: 2px solid {self._outline};"
            " border-radius: 12px;"
            "}"
            f"QToolButton#colorButton:hover {{ border-color: {self._hover}; }}"
        )
        self.setToolTip(f"{tr('Color')}: {name}")


class ResizeGrip(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("resizeGrip")
        self.setFixedSize(10, 10)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setToolTip(tr("Drag to adjust the width. Double-click to reset."))

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(MUTED_COLOR)
        color.setAlpha(190)
        painter.setPen(QPen(color, 1.1))
        width, height = self.width(), self.height()
        middle = height // 2
        painter.drawLine(QPoint(3, middle), QPoint(width - 4, middle))
        painter.drawLine(QPoint(5, middle - 2), QPoint(3, middle))
        painter.drawLine(QPoint(5, middle + 2), QPoint(3, middle))
        painter.drawLine(QPoint(width - 6, middle - 2), QPoint(width - 4, middle))
        painter.drawLine(QPoint(width - 6, middle + 2), QPoint(width - 4, middle))


class ToolPanel(QFrame):
    selection_requested = Signal()
    save_to_notebook_requested = Signal()
    freeze_toggled = Signal(bool)
    click_through_toggled = Signal(bool)
    settings_requested = Signal()
    notebook_requested = Signal()
    hide_requested = Signal()
    layout_changed = Signal()

    def __init__(self, controller: CanvasController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("toolPanel")
        self.setStyleSheet(toolbar_qss())
        self._buttons: dict[Tool, QToolButton] = {}
        self._icon_names = {tool: icon_name for tool, icon_name, _label in TOOL_BUTTONS}
        self._labels = {tool: tr(label) for tool, _icon, label in TOOL_BUTTONS}
        self._fallback_separator: QFrame | None = None
        self._fallback_visible = False
        self.eraser_button: EraserButton | None = None
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._color_popup: ColorPopup | None = None
        self._width_popup: WidthPopup | None = None

        self._flow = FlowLayout(self, hspacing=1, vspacing=1, justify=True)
        self._flow.setContentsMargins(6, 5, 10, 5)
        self._widgets: dict[str, QWidget] = {}
        self._decorations: list[QWidget] = []
        self._order: tuple[str, ...] = DEFAULT_TOOLBAR_ORDER

        self.grip = QToolButton(self)
        self.grip.setObjectName("gripButton")
        self.grip.setIcon(icon("grip", MUTED_COLOR, 15))
        self.grip.setIconSize(QSize(15, 15))
        self.grip.setFixedSize(18, 28)
        self.grip.setCursor(Qt.CursorShape.SizeAllCursor)
        self.grip.setToolTip(tr("Drag to move. Double-click to reset the toolbar size."))

        for tool, icon_name, label in TOOL_BUTTONS:
            self._widgets[icon_name] = self._tool_button(tool, icon_name, tr(label))

        self.color_button = ColorButton(self)
        self.color_button.setToolTip(tr("Color"))
        self.color_button.clicked.connect(self._open_color_popup)
        self._widgets["color"] = self.color_button

        self.width_button = QToolButton(self)
        self.width_button.setObjectName("widthButton")
        self.width_button.setFixedHeight(26)
        self.width_button.setFixedWidth(40)
        self.width_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.width_button.clicked.connect(self._open_width_popup)
        self._widgets["width"] = self.width_button

        self.undo_button = self._action_button("undo", tr("Undo"), self.controller.undo)
        self.redo_button = self._action_button("redo", tr("Redo"), self.controller.redo)
        self.clear_button = self._action_button(
            "trash", tr("Clear"), self.controller.clear, danger=True
        )
        self.undo_button.setEnabled(False)
        self.redo_button.setEnabled(False)
        self._widgets["undo"] = self.undo_button
        self._widgets["redo"] = self.redo_button
        self._widgets["clear"] = self.clear_button

        self.select_button = self._action_button(
            "select",
            tr("Save selected area"),
            lambda: self.selection_requested.emit(),
        )
        self.save_button = self._action_button(
            "save",
            tr("Save to notebook"),
            lambda: self.save_to_notebook_requested.emit(),
        )
        self.freeze_button = self._action_button(
            "camera", tr("Freeze Screen"), None, checkable=True
        )
        self.freeze_button.toggled.connect(self.freeze_toggled)
        self._widgets["select"] = self.select_button
        self._widgets["save"] = self.save_button
        self._widgets["freeze"] = self.freeze_button

        self.click_through_button = self._action_button(
            "click_through", tr("Click-through"), None, checkable=True
        )
        self.click_through_button.toggled.connect(self.click_through_toggled)
        self.notebook_button = self._action_button(
            "notebook", tr("Notebook"), lambda: self.notebook_requested.emit()
        )
        self.settings_button = self._action_button(
            "settings", tr("Settings"), lambda: self.settings_requested.emit()
        )
        self.hide_button = self._action_button(
            "hide", tr("Hide"), lambda: self.hide_requested.emit()
        )
        self._widgets["click_through"] = self.click_through_button
        self._widgets["notebook"] = self.notebook_button
        self._widgets["settings"] = self.settings_button
        self._widgets["hide"] = self.hide_button

        self.resize_grip = ResizeGrip(self)
        self.resize_grip.raise_()

        self.controller.tool_changed.connect(self._sync_tool)
        self.controller.color_changed.connect(self._sync_color)
        self.controller.width_changed.connect(self._sync_width)
        self.controller.eraser_mode_changed.connect(self._sync_eraser_tooltip)
        self.controller.undo_stack.canUndoChanged.connect(self.undo_button.setEnabled)
        self.controller.undo_stack.canRedoChanged.connect(self.redo_button.setEnabled)

        self._sync_tool(self.controller.tool)
        self._sync_color(self.controller.color)
        self._sync_width(self.controller.width)
        self._sync_eraser_tooltip(self.controller.eraser_mode)
        self.set_order(DEFAULT_TOOLBAR_ORDER)

    # ------------------------------------------------------------------ order
    @property
    def order(self) -> tuple[str, ...]:
        return self._order

    def set_order(self, order: str | Iterable[str] | None) -> None:
        self._order = tuple(parse_toolbar_order(order))
        self._rebuild_layout()

    def _rebuild_layout(self) -> None:
        layout = self._flow
        while layout.count():
            layout.takeAt(0)
        for decoration in self._decorations:
            decoration.deleteLater()
        self._decorations.clear()
        self._fallback_separator = None
        self._fallback_visible = False
        for widget in self._widgets.values():
            widget.hide()

        layout.addWidget(self.grip)
        layout.addWidget(self._separator())

        previous_group = ""
        for key in self._order:
            widget = self._widgets.get(key)
            spec = ITEMS_BY_KEY.get(key)
            if widget is None or spec is None:
                continue
            if previous_group and spec.group != previous_group:
                layout.addWidget(self._separator())
            previous_group = spec.group
            widget.show()
            layout.addWidget(widget)
        self._fallback_separator = self._separator()
        layout.addWidget(self._fallback_separator)
        for tool, icon_name, _label in TOOL_BUTTONS:
            if icon_name not in self._order:
                layout.addWidget(self._buttons[tool])
        layout.invalidate()
        self.updateGeometry()
        self._sync_tool(self.controller.tool)
        self.update()
        self.resize_grip.raise_()

    # ------------------------------------------------------------------ build
    def _tool_button(self, tool: Tool, icon_name: str, label: str) -> QToolButton:
        if tool is Tool.ERASER:
            eraser = EraserButton(self)
            eraser.mode_toggle_requested.connect(self._toggle_eraser_mode)
            self.eraser_button = eraser
            button: QToolButton = eraser
        else:
            button = QToolButton(self)
        button.setCheckable(True)
        button.setIcon(icon(icon_name, ICON_COLOR, ICON_SIZE))
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.setFixedSize(BUTTON_SIZE, BUTTON_SIZE)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(label)
        button.clicked.connect(lambda _checked=False, value=tool: self.controller.set_tool(value))
        self._group.addButton(button)
        self._buttons[tool] = button
        return button

    def _action_button(
        self,
        icon_name: str,
        tooltip: str,
        callback: object = None,
        *,
        checkable: bool = False,
        danger: bool = False,
    ) -> QToolButton:
        button = QToolButton(self)
        if danger:
            button.setObjectName("dangerButton")
        button.setIcon(icon(icon_name, DANGER_COLOR if danger else ICON_COLOR, ICON_SIZE))
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.setFixedSize(BUTTON_SIZE, BUTTON_SIZE)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(tooltip)
        if checkable:
            button.setCheckable(True)
            button.toggled.connect(
                lambda checked, value=button, name=icon_name: value.setIcon(
                    icon(name, ACTIVE_COLOR if checked else ICON_COLOR, ICON_SIZE)
                )
            )
        if callback is not None:
            button.clicked.connect(callback)
        return button

    def _separator(self) -> QFrame:
        line = QFrame(self)
        line.setObjectName("toolSeparator")
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFixedHeight(20)
        line.setProperty("flowSeparator", True)
        self._decorations.append(line)
        return line

    
    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        self.resize_grip.move(self.width() - 10, self.height() - 10)
        self.resize_grip.raise_()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self.layout().heightForWidth(width)

    # ------------------------------------------------------------------ state
    def _sync_tool(self, tool: Tool) -> None:
        target = self._buttons.get(tool)
        if target is not None and not target.isChecked():
            target.setChecked(True)
        for _value, item in self._buttons.items():
            if item is not target and item.isChecked():
                item.setChecked(False)
        fallback = target is not None and self._icon_names[tool] not in self._order
        changed = fallback != self._fallback_visible
        self._fallback_visible = fallback
        if self._fallback_separator is not None:
            self._fallback_separator.setVisible(fallback)
        for value, item in self._buttons.items():
            name = self._icon_names[value]
            label = self._labels[value]
            configured = name in self._order
            item.setVisible(configured or value is tool)
            item.setToolTip(
                label if configured or value is not tool else f"{label} ({tr('not in toolbar')})"
            )
            item.setIcon(
                icon(name, ACTIVE_COLOR if item.isChecked() else ICON_COLOR, ICON_SIZE)
            )
        self._sync_width(self.controller.width)
        if changed:
            self._flow.invalidate()
            self.updateGeometry()
            self.layout_changed.emit()
        self.repaint()

    def _sync_color(self, color: QColor) -> None:
        self.color_button.set_color(color)
        if self._color_popup is not None and self._color_popup.isVisible():
            self._color_popup.set_current(color)
        self.repaint()

    def _sync_eraser_tooltip(self, mode: str) -> None:
        if self.eraser_button is not None:
            self.eraser_button.setToolTip(eraser_tooltip(mode))
            self.eraser_button.set_stroke_mode(mode == ERASER_STROKE)

    def sync_from_controller(self) -> None:
        self._sync_tool(self.controller.tool)
        self._sync_color(self.controller.color)
        self._sync_width(self.controller.width)
        self._sync_eraser_tooltip(self.controller.eraser_mode)
        self.undo_button.setEnabled(self.controller.undo_stack.canUndo())
        self.redo_button.setEnabled(self.controller.undo_stack.canRedo())

    def showEvent(self, event: object) -> None:
        super().showEvent(event)
        self.sync_from_controller()

    def _toggle_eraser_mode(self) -> None:
        self.controller.toggle_eraser_mode()
        if self.eraser_button is not None:
            QToolTip.showText(
                QCursor.pos(),
                eraser_tooltip(self.controller.eraser_mode),
                self.eraser_button,
            )

    def _sync_width(self, width: int) -> None:
        self.width_button.setText(f"{width}px")
        self.width_button.setToolTip(f"{tr('Width')}: {width}px")
        self.width_button.update()
        if self._width_popup is not None and self._width_popup.isVisible():
            minimum, maximum = width_range(self.controller.tool)
            self._width_popup.configure(
                minimum, maximum, width, self.controller.color
            )

    def set_frozen(self, frozen: bool) -> None:
        self.freeze_button.blockSignals(True)
        self.freeze_button.setChecked(frozen)
        self.freeze_button.blockSignals(False)
        self.freeze_button.setIcon(
            icon("camera", ACTIVE_COLOR if frozen else ICON_COLOR, ICON_SIZE)
        )

    def set_click_through(self, enabled: bool) -> None:
        self.click_through_button.blockSignals(True)
        self.click_through_button.setChecked(enabled)
        self.click_through_button.blockSignals(False)
        self.click_through_button.setIcon(
            icon("click_through", ACTIVE_COLOR if enabled else ICON_COLOR, ICON_SIZE)
        )

    # ------------------------------------------------------------------ popups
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
