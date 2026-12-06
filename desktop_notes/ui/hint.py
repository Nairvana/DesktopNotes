"""Transient in-app hint drawn as a strip sliding out of the toolbar.

Routine feedback (selection saved, click-through toggled, ...) used to fire a
Windows tray notification for every step. The strip keeps the message next to
the toolbar, slides out towards the outer half of the screen, matches the
toolbar height and fades after a short delay.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
)
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QLabel,
    QWidget,
)

from desktop_notes.ui.theme import TOOLBAR_COLORS

DISPLAY_MS = 1300
SLIDE_MS = 170
FADE_MS = 220
MAX_TEXT_WIDTH = 460
GAP = 6


class HintPill(QWidget):
    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowTitle("Desktop Notes")

        self.panel = QFrame(self)
        self.panel.setObjectName("hintPanel")
        self.label = QLabel(self.panel)
        self.label.setObjectName("hintText")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.panel.setStyleSheet(_pill_qss())
        self._side = "right"
        self._label_width = 0
        self.text = ""

        self.effect = QGraphicsOpacityEffect(self)
        self.effect.setOpacity(1.0)
        self.setGraphicsEffect(self.effect)
        self.fade = QPropertyAnimation(self.effect, b"opacity", self)
        self.fade.setDuration(FADE_MS)
        self.fade.setEasingCurve(QEasingCurve.Type.InCubic)
        self.fade.finished.connect(self.hide)

        self.slide = QPropertyAnimation(self, b"geometry", self)
        self.slide.setDuration(SLIDE_MS)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DISPLAY_MS)
        self._timer.timeout.connect(self._fade_out)

    # ------------------------------------------------------------------ show
    def flash(self, text: str, anchor: QWidget | None = None) -> None:
        if not text:
            return
        self.text = text
        screen = self._screen_for(anchor)
        area = screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1080)
        anchor_geo = anchor.geometry() if anchor is not None and anchor.isVisible() else None
        side = self._choose_side(area, anchor_geo, screen)
        self._side = side

        height = anchor_geo.height() if anchor_geo is not None else 34
        height = max(30, min(height, 96))
        room = self._room(area, anchor_geo, side)
        width_limit = max(90, min(MAX_TEXT_WIDTH, room - GAP))
        metrics = self.label.fontMetrics()
        width_needed = metrics.horizontalAdvance(text) + 26
        width = min(width_needed, width_limit)
        self._label_width = width - 26
        self.label.setText(
            metrics.elidedText(text, Qt.TextElideMode.ElideRight, self._label_width)
        )

        target = self._target_rect(area, anchor_geo, side, width, height)
        start = QRect(target)
        if anchor_geo is not None:
            if side == "left":
                start.setLeft(target.right() - 10)
            else:
                start.setRight(target.left() + 10)

        self.slide.stop()
        self.fade.stop()
        self.effect.setOpacity(1.0)
        self.setGeometry(start)
        self.show()
        self.raise_()
        self.slide.setStartValue(start)
        self.slide.setEndValue(target)
        self.slide.start()
        self._timer.start()

    def _fade_out(self) -> None:
        if not self.isVisible():
            return
        self.fade.stop()
        self.fade.setStartValue(1.0)
        self.fade.setEndValue(0.0)
        self.fade.start()

    def dismiss(self) -> None:
        self._timer.stop()
        self.slide.stop()
        self.fade.stop()
        self.hide()

    # ------------------------------------------------------------------ geometry
    def resizeEvent(self, _event: object) -> None:
        self.panel.setGeometry(self.rect())
        metrics = self.label.fontMetrics()
        text_height = metrics.height()
        y = max(0, (self.height() - text_height) // 2)
        x = max(0, self.width() - 13 - self._label_width) if self._side == "left" else 13
        self.label.setGeometry(x, y, max(0, self._label_width), text_height)

    def _screen_for(self, anchor: QWidget | None) -> QScreen | None:
        if anchor is not None and anchor.isVisible():
            screen = anchor.screen()
            if screen is not None:
                return screen
        return QGuiApplication.primaryScreen()

    @staticmethod
    def _taskbar_side(area: QRect, screen: QScreen | None) -> str | None:
        if screen is None:
            return None
        full = screen.geometry()
        if area.left() > full.left():
            return "left"
        if area.right() < full.right():
            return "right"
        if area.top() > full.top():
            return "top"
        if area.bottom() < full.bottom():
            return "bottom"
        return None

    def _choose_side(
        self, area: QRect, anchor_geo: QRect | None, screen: QScreen | None
    ) -> str:
        if anchor_geo is None:
            return "right"
        left_room = anchor_geo.left() - area.left() - GAP
        right_room = area.right() - anchor_geo.right() - GAP
        taskbar = self._taskbar_side(area, screen)
        # Never grow into a docked taskbar; otherwise grow towards the screen
        # centre: quadrants 1/2 (right half) draw left, 3/4 (left half) right.
        if taskbar == "left" and right_room >= 120:
            return "right"
        if taskbar == "right" and left_room >= 120:
            return "left"
        prefer = "left" if anchor_geo.center().x() >= area.center().x() else "right"
        preferred_room = left_room if prefer == "left" else right_room
        other = right_room if prefer == "left" else left_room
        if preferred_room < 120 and other > preferred_room:
            return "right" if prefer == "left" else "left"
        return prefer

    @staticmethod
    def _room(area: QRect, anchor_geo: QRect | None, side: str) -> int:
        if anchor_geo is None:
            return area.width() - 16
        if side == "left":
            return max(0, anchor_geo.left() - area.left() - GAP)
        return max(0, area.right() - anchor_geo.right() - GAP)

    @staticmethod
    def _target_rect(
        area: QRect,
        anchor_geo: QRect | None,
        side: str,
        width: int,
        height: int,
    ) -> QRect:
        if anchor_geo is None:
            x = area.center().x() - width // 2
            y = area.bottom() - height - 48
        else:
            y = anchor_geo.top()
            x = (
                anchor_geo.left() - width - GAP
                if side == "left"
                else anchor_geo.right() + GAP + 1
            )
        x = max(area.left() + 2, min(x, area.right() - width - 2))
        y = max(area.top() + 2, min(y, area.bottom() - height - 2))
        return QRect(x, y, width, height)


def _pill_qss() -> str:
    c = TOOLBAR_COLORS
    return f"""
    QFrame#hintPanel {{
        background-color: {c['panel']};
        border: 1px solid {c['border']};
        border-radius: 12px;
    }}
    QLabel#hintText {{
        color: {c['text']};
        background: transparent;
        font-size: 12px;
    }}
    """
