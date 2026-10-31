"""System tray icon and menu."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from desktop_notes.i18n import tr
from desktop_notes.ui.icons import app_icon, icon
from desktop_notes.ui.theme import icon_color


class TrayIcon(QObject):
    annotate_requested = Signal()
    freeze_requested = Signal()
    notebook_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._tray = QSystemTrayIcon(app_icon(), app)
        self._tray.setToolTip("Desktop Notes")
        menu = QMenu()
        self._icon_actions = []
        annotate = menu.addAction(icon("pen", icon_color(), 16), tr("Annotate"))
        annotate.triggered.connect(lambda: self.annotate_requested.emit())
        self._icon_actions.append((annotate, "pen", 16))
        freeze = menu.addAction(icon("camera", icon_color(), 16), tr("Freeze Screen"))
        freeze.triggered.connect(lambda: self.freeze_requested.emit())
        self._icon_actions.append((freeze, "camera", 16))
        notebook = menu.addAction(icon("notebook", icon_color(), 16), tr("Notebook"))
        notebook.triggered.connect(lambda: self.notebook_requested.emit())
        self._icon_actions.append((notebook, "notebook", 16))
        menu.addSeparator()
        settings = menu.addAction(icon("settings", icon_color(), 16), tr("Settings"))
        settings.triggered.connect(lambda: self.settings_requested.emit())
        self._icon_actions.append((settings, "settings", 16))
        menu.addSeparator()
        quit_action = menu.addAction(icon("hide", icon_color(), 16), tr("Quit"))
        quit_action.triggered.connect(lambda: self.quit_requested.emit())
        self._icon_actions.append((quit_action, "hide", 16))
        self._menu = menu
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._activated)
        self._tray.show()

    def refresh_icons(self) -> None:
        tone = icon_color()
        for action, icon_name, size in self._icon_actions:
            action.setIcon(icon(icon_name, tone, size))

    @property
    def available(self) -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def notify(self, title: str, message: str) -> None:
        if not message:
            return
        self._tray.showMessage(
            title or "Desktop Notes",
            message,
            QSystemTrayIcon.MessageIcon.Information,
            2600,
        )

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.annotate_requested.emit()

    def hide(self) -> None:
        self._tray.hide()
