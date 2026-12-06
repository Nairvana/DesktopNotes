"""App-styled modal dialogs (frameless cards that follow the theme)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from desktop_notes.i18n import tr
from desktop_notes.ui.icons import pixmap


class _CardDialog(QDialog):
    """Frameless rounded card; the native title bar never matches the theme."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self._drag_from: QPoint | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        self.card = QFrame(self)
        self.card.setObjectName("dialogCard")
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 110))
        self.card.setGraphicsEffect(shadow)
        outer.addWidget(self.card)

        self.body = QVBoxLayout(self.card)
        self.body.setContentsMargins(20, 18, 20, 16)
        self.body.setSpacing(10)

    def _header(self, icon_name: str, title: str, tone: str = "accent") -> None:
        row = QHBoxLayout()
        row.setSpacing(12)
        badge = QFrame(self.card)
        badge.setObjectName(f"dialogBadge_{tone}")
        badge.setFixedSize(36, 36)
        badge_layout = QVBoxLayout(badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        glyph = QLabel(badge)
        glyph.setPixmap(pixmap(icon_name, "#FFFFFF", 18))
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge_layout.addWidget(glyph)
        row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        heading = QLabel(title, self.card)
        heading.setObjectName("dialogTitle")
        heading.setWordWrap(True)
        heading.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(heading, 1)
        self.body.addLayout(row)

    def _footer(self, confirm_text: str, *, danger: bool, on_confirm) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        cancel = QPushButton(tr("Cancel"), self.card)
        cancel.setObjectName("dialogCancel")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        cancel.setDefault(True)
        row.addWidget(cancel)
        confirm = QPushButton(confirm_text, self.card)
        confirm.setObjectName("dangerButton" if danger else "dialogPrimary")
        confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm.clicked.connect(on_confirm)
        row.addWidget(confirm)
        self.body.addLayout(row)
        self.confirm_button = confirm
        cancel.setFocus()

    # ------------------------------------------------------------- dragging
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_from)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_from = None
        super().mouseReleaseEvent(event)


class ConfirmDialog(_CardDialog):
    def __init__(
        self,
        parent: QWidget | None,
        *,
        title: str,
        message: str,
        details: list[str] | None = None,
        warning: str = "",
        confirm_text: str,
        danger: bool = True,
        icon_name: str = "trash",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self._header(icon_name, title, "danger" if danger else "accent")

        text = QLabel(message, self.card)
        text.setObjectName("dialogBody")
        text.setWordWrap(True)
        text.setTextFormat(Qt.TextFormat.PlainText)
        self.body.addWidget(text)

        if details:
            panel = QFrame(self.card)
            panel.setObjectName("dialogDetails")
            panel_layout = QVBoxLayout(panel)
            panel_layout.setContentsMargins(12, 8, 12, 8)
            panel_layout.setSpacing(3)
            for line in details:
                label = QLabel(f"•  {line}", panel)
                label.setObjectName("dialogDetail")
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(False)
                panel_layout.addWidget(label)
            self.body.addWidget(panel)

        if warning:
            warn = QLabel(warning, self.card)
            warn.setObjectName("dialogWarning")
            warn.setWordWrap(True)
            warn.setTextFormat(Qt.TextFormat.PlainText)
            self.body.addWidget(warn)

        self._footer(confirm_text, danger=danger, on_confirm=self.accept)
        self.setFixedWidth(430)


class PromptDialog(_CardDialog):
    """Single-line text prompt, used for creating and renaming groups."""

    def __init__(
        self,
        parent: QWidget | None,
        *,
        title: str,
        message: str,
        text: str = "",
        placeholder: str = "",
        confirm_text: str,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self._header("folder", title)

        caption = QLabel(message, self.card)
        caption.setObjectName("dialogBody")
        caption.setWordWrap(True)
        caption.setTextFormat(Qt.TextFormat.PlainText)
        self.body.addWidget(caption)

        self.edit = QLineEdit(text, self.card)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setMaxLength(24)
        self.body.addWidget(self.edit)

        self._footer(confirm_text, danger=False, on_confirm=self._confirm)
        self.edit.returnPressed.connect(self._confirm)
        self.edit.selectAll()
        self.setFixedWidth(390)

    def _confirm(self) -> None:
        if self.edit.text().strip():
            self.accept()

    def value(self) -> str:
        return self.edit.text().strip()


def ask_confirmation(
    parent: QWidget | None,
    *,
    title: str,
    message: str,
    details: list[str] | None = None,
    warning: str = "",
    confirm_text: str,
    danger: bool = True,
    icon_name: str = "trash",
) -> bool:
    dialog = ConfirmDialog(
        parent,
        title=title,
        message=message,
        details=details,
        warning=warning,
        confirm_text=confirm_text,
        danger=danger,
        icon_name=icon_name,
    )
    return dialog.exec() == QDialog.DialogCode.Accepted


def ask_text(
    parent: QWidget | None,
    *,
    title: str,
    message: str,
    text: str = "",
    placeholder: str = "",
    confirm_text: str,
) -> str | None:
    dialog = PromptDialog(
        parent,
        title=title,
        message=message,
        text=text,
        placeholder=placeholder,
        confirm_text=confirm_text,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    value = dialog.value()
    return value or None
