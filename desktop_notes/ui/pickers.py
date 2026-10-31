"""Compact colour and width popups used by the annotation toolbar."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QColorDialog,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from desktop_notes.i18n import tr
from desktop_notes.ui.theme import popup_qss

SWATCHES = (
    "#E53935",
    "#FB8C00",
    "#FDD835",
    "#43A047",
    "#00ACC1",
    "#1E88E5",
    "#5E35B1",
    "#D81B60",
    "#000000",
    "#5F6368",
    "#B0BEC5",
    "#FFFFFF",
)


class CanvasPopup(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Popup
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(popup_qss())
        self.panel = QFrame(self)
        self.panel.setObjectName("popupPanel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.panel)

    def show_near(self, anchor: QWidget, offset: int = 8) -> None:
        self.adjustSize()
        top_left = anchor.mapToGlobal(QPoint(0, anchor.height() + offset))
        screen = QGuiApplication.screenAt(top_left) or QGuiApplication.primaryScreen()
        if screen is None:
            self.show()
            return
        area = screen.availableGeometry()
        x = min(max(area.left(), top_left.x()), area.right() - self.width())
        y = top_left.y()
        if y + self.height() > area.bottom():
            y = anchor.mapToGlobal(QPoint(0, 0)).y() - self.height() - offset
        y = min(max(area.top(), y), area.bottom() - self.height())
        self.move(x, y)
        self.show()
        self.raise_()


class LiveColorDialog(QColorDialog):
    """Non-native colour picker so previews can follow the selection live.

    The native Windows picker only reports the result after it closes, and it
    can fall behind the always-on-top annotation overlays.
    """

    def __init__(self, initial: QColor, parent: QWidget | None = None) -> None:
        super().__init__(initial, parent)
        self.setWindowTitle(tr("Color"))
        self.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)


class ColorPopup(CanvasPopup):
    color_selected = Signal(QColor)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buttons: dict[str, QToolButton] = {}
        self._current = QColor("#E53935")
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        title = QLabel(tr("Color"), self.panel)
        title.setObjectName("mutedLabel")
        layout.addWidget(title)

        grid = QGridLayout()
        grid.setSpacing(7)
        for index, name in enumerate(SWATCHES):
            button = QToolButton(self.panel)
            button.setObjectName("swatchButton")
            button.setFixedSize(28, 28)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(name)
            button.setCheckable(True)
            button.setStyleSheet(
                "QToolButton#swatchButton {"
                f" background-color: {name};"
                " border: 1px solid rgba(255, 255, 255, 0.28);"
                " border-radius: 7px;"
                "}"
                "QToolButton#swatchButton:hover { border: 2px solid white; }"
                "QToolButton#swatchButton:checked { border: 2px solid white; }"
            )
            button.clicked.connect(lambda _checked=False, value=name: self._choose(value))
            grid.addWidget(button, index // 6, index % 6)
            self._buttons[name.lower()] = button
        layout.addLayout(grid)

        more = QPushButton(tr("More colors..."), self.panel)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.clicked.connect(self._more_colors)
        layout.addWidget(more)

    def set_current(self, color: QColor) -> None:
        self._current = QColor(color)
        name = self._current.name().lower()
        for value, button in self._buttons.items():
            button.setChecked(value == name)

    def _choose(self, name: str) -> None:
        self.color_selected.emit(QColor(name))
        self.close()

    def _more_colors(self) -> None:
        self.hide()
        previous = QColor(self._current)
        current = QColor(previous)
        dialog = LiveColorDialog(current, self.window())
        dialog.currentColorChanged.connect(self.color_selected.emit)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            color = dialog.selectedColor()
            if color.isValid():
                self.color_selected.emit(color)
        else:
            self.color_selected.emit(previous)
        dialog.deleteLater()
        self.close()


class _WidthPreview(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(64)
        self._width = 3
        self._color = QColor("#E53935")

    def set_values(self, width: int, color: QColor | None = None) -> None:
        self._width = width
        if color is not None:
            self._color = QColor(color)
        self.update()

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        thickness = max(1.0, min(float(self._width), 46.0))
        pen = QPen(self._color, thickness)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        y = self.height() / 2.0
        painter.drawLine(QPointF(18, y), QPointF(max(18, self.width() - 18), y))
        painter.end()


class WidthPopup(CanvasPopup):
    width_changed = Signal(int)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        minimum: int = 1,
        maximum: int = 80,
        value: int = 3,
        color: QColor | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel(tr("Width"), self.panel)
        title.setObjectName("mutedLabel")
        header.addWidget(title)
        header.addStretch(1)
        self._value_label = QLabel(f"{value}px", self.panel)
        header.addWidget(self._value_label)
        layout.addLayout(header)

        self.slider = QSlider(Qt.Orientation.Horizontal, self.panel)
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(value)
        self.slider.setFixedWidth(240)
        layout.addWidget(self.slider)

        self.preview = _WidthPreview(self.panel)
        self.preview.set_values(value, color or QColor("#E53935"))
        layout.addWidget(self.preview)

        self.slider.valueChanged.connect(self._on_value)

    def configure(
        self,
        minimum: int,
        maximum: int,
        value: int,
        color: QColor | None = None,
    ) -> None:
        self.slider.blockSignals(True)
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(max(minimum, min(maximum, value)))
        self.slider.blockSignals(False)
        self._value_label.setText(f"{self.slider.value()}px")
        self.preview.set_values(self.slider.value(), color)

    def _on_value(self, value: int) -> None:
        self._value_label.setText(f"{value}px")
        self.preview.set_values(value)
        self.width_changed.emit(value)


class TextDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        color: QColor | None = None,
        text: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Text"))
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setModal(True)
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)

        self.editor = QPlainTextEdit(self)
        self.editor.setPlainText(text)
        self.editor.setPlaceholderText(tr("Text:"))
        self.editor.setFixedHeight(110)
        if color is not None:
            self.editor.setStyleSheet(f"color: {QColor(color).name()};")
        layout.addWidget(self.editor)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton(tr("Cancel"), self)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        accept = QPushButton(tr("Save"), self)
        accept.setProperty("primary", True)
        accept.setDefault(True)
        accept.clicked.connect(self.accept)
        buttons.addWidget(accept)
        layout.addLayout(buttons)

        self.editor.setFocus()

    def text(self) -> str:
        return self.editor.toPlainText().strip()
