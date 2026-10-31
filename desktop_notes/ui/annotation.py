"""Coordinates overlays, toolbar, freeze capture and saving to the notebook."""

from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import QObject, QPointF, QRectF, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPixmap, QScreen
from PySide6.QtWidgets import QApplication, QDialog

from desktop_notes.core.controller import CanvasController
from desktop_notes.core.model import Stroke
from desktop_notes.core.note import Note
from desktop_notes.i18n import tr
from desktop_notes.platform_win.screenshot import capture_screen
from desktop_notes.services.exporter import compose, render_annotations
from desktop_notes.services.notebook_store import NotebookStore, note_thumbnail
from desktop_notes.services.settings import AppSettings
from desktop_notes.ui.overlay import OverlayWindow
from desktop_notes.ui.pickers import TextDialog
from desktop_notes.ui.toolbar_window import ToolbarWindow

logger = logging.getLogger("desktop_notes.annotation")

FREEZE_DELAY_MS = 180
CAPTURE_DELAY_MS = 160


class AnnotationSession(QObject):
    visibility_changed = Signal(bool)
    message = Signal(str)
    note_saved = Signal(str)
    notebook_requested = Signal()
    settings_requested = Signal()

    def __init__(
        self,
        controller: CanvasController,
        settings: AppSettings,
        store: NotebookStore | None = None,
    ) -> None:
        super().__init__()
        self.controller = controller
        self.settings = settings
        self.store = store
        self.overlays: dict[str, OverlayWindow] = {}
        self._visible = False
        self._frozen = False
        self._click_through = False
        self._capturing = False
        self._capture_token = 0
        self._pending_export: tuple[str, QScreen] | None = None
        self._restore_after_capture = False
        self._active_screen: QScreen | None = None

        self.toolbar = ToolbarWindow(controller, settings)
        self.toolbar.hide_requested.connect(self.hide)
        self.toolbar.panel.copy_requested.connect(self.copy_to_clipboard)
        self.toolbar.panel.save_to_notebook_requested.connect(self.save_to_notebook)
        self.toolbar.panel.freeze_toggled.connect(self.set_frozen)
        self.toolbar.panel.click_through_toggled.connect(self.set_click_through)
        self.toolbar.panel.settings_requested.connect(self.settings_requested)
        self.toolbar.panel.notebook_requested.connect(self.notebook_requested)

        controller.segment_added.connect(self._on_segment)
        controller.stroke_finished.connect(self._on_stroke)
        controller.document_rebuilt.connect(self._on_rebuilt)
        controller.text_requested.connect(self._on_text_requested)

        self.refresh_screens()

        app = QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(lambda _screen: self.refresh_screens())
            app.screenRemoved.connect(lambda _screen: self.refresh_screens())
            app.primaryScreenChanged.connect(lambda _screen: self.refresh_screens())

    # ------------------------------------------------------------------ screens
    def refresh_screens(self) -> None:
        screens = QGuiApplication.screens()
        current = {self._screen_key(screen): screen for screen in screens}
        for key in list(self.overlays):
            if key not in current:
                overlay = self.overlays.pop(key)
                overlay.hide()
                overlay.deleteLater()
        for key, screen in current.items():
            overlay = self.overlays.get(key)
            if overlay is None:
                overlay = OverlayWindow(screen, self.controller)
                overlay.hide_requested.connect(self.hide)
                overlay.activated.connect(self._set_active_screen)
                self.overlays[key] = overlay
            else:
                overlay.update_screen(screen)
            overlay.set_toolbar(self.toolbar)
        if self._visible and self._frozen:
            if not self._capturing:
                self._frozen = False
                self._start_freeze(reveal=True)
            return
        if self._visible:
            for overlay in self.overlays.values():
                overlay.show()
                overlay.raise_()
            self.toolbar.show_toolbar()
            self._apply_click_through()
        self.toolbar.refresh_position()

    @staticmethod
    def _screen_key(screen: QScreen) -> str:
        geometry = screen.geometry()
        return f"{screen.name()}:{geometry.x()}:{geometry.y()}:{geometry.width()}x{geometry.height()}"

    def overlay_for_screen(self, screen: QScreen) -> OverlayWindow | None:
        return self.overlays.get(self._screen_key(screen))

    def _set_active_screen(self, screen: object) -> None:
        if isinstance(screen, QScreen):
            self._active_screen = screen

    def _export_screen(self) -> QScreen | None:
        if self._active_screen in QGuiApplication.screens():
            return self._active_screen
        screen = QGuiApplication.screenAt(QCursor.pos())
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        return screen

    # ------------------------------------------------------------------ visibility
    @property
    def visible(self) -> bool:
        return self._visible

    @property
    def frozen(self) -> bool:
        return self._frozen

    @property
    def click_through(self) -> bool:
        return self._click_through

    def show(self, freeze: bool = False) -> None:
        if self._visible:
            if freeze and not self._frozen:
                self.set_frozen(True)
            return
        self.refresh_screens()
        if freeze:
            self._start_freeze(reveal=True)
        else:
            self._reveal()

    def hide(self) -> None:
        self._cancel_capture()
        was_visible = self._visible
        self.controller.finish_current()
        self._hide_ui()
        self._reset_modes()
        self._visible = False
        if was_visible:
            self.visibility_changed.emit(False)

    def toggle(self) -> None:
        if self._visible:
            self.hide()
        else:
            self.show()

    def toggle_freeze(self) -> None:
        if not self._visible:
            self.show(freeze=True)
        else:
            self.set_frozen(not self._frozen)

    def _reset_modes(self) -> None:
        self._frozen = False
        self.toolbar.panel.set_frozen(False)
        self._click_through = False
        self.toolbar.panel.set_click_through(False)
        for overlay in self.overlays.values():
            overlay.set_click_through(False)
            overlay.clear_frozen_background()

    def _reveal(self) -> None:
        was_visible = self._visible
        for overlay in self.overlays.values():
            overlay.show()
            overlay.raise_()
        self.toolbar.show_toolbar()
        self._apply_click_through()
        self._visible = True
        if not was_visible:
            self.visibility_changed.emit(True)

    def _hide_ui(self) -> None:
        for overlay in self.overlays.values():
            overlay.hide()
        self.toolbar.hide_toolbar()

    # ------------------------------------------------------------------ freeze
    def set_frozen(self, frozen: bool) -> None:
        if frozen == self._frozen:
            self.toolbar.panel.set_frozen(frozen)
            return
        if frozen:
            if not self._visible:
                self.show(freeze=True)
                return
            if self._capturing:
                return
            self._start_freeze(reveal=True)
        else:
            if self._capturing:
                self._cancel_capture()
                self._reset_modes()
                self._reveal()
                return
            self._frozen = False
            for overlay in self.overlays.values():
                overlay.clear_frozen_background()
            self.toolbar.panel.set_frozen(False)

    def _start_freeze(self, reveal: bool) -> None:
        if self._capturing or self._pending_export is not None:
            return
        self._capturing = True
        self._restore_after_capture = reveal
        token = self._next_capture_token()
        self._hide_ui()
        QTimer.singleShot(FREEZE_DELAY_MS, lambda: self._finish_freeze(token))

    def _finish_freeze(self, token: int) -> None:
        if token != self._capture_token:
            return
        try:
            captured = 0
            for screen in QGuiApplication.screens():
                overlay = self.overlay_for_screen(screen)
                if overlay is None:
                    continue
                pixmap = capture_screen(screen)
                if pixmap.isNull():
                    continue
                overlay.set_frozen_background(pixmap)
                captured += 1
            if captured:
                self._frozen = True
                self.toolbar.panel.set_frozen(True)
                self.message.emit(
                    tr("Frozen screen - draw, copy or save to the notebook, then press Esc")
                )
            else:
                self._frozen = False
                self.toolbar.panel.set_frozen(False)
                self.message.emit(tr("Screen capture failed"))
        finally:
            self._capturing = False
            restore = self._restore_after_capture
            self._restore_after_capture = False
            if restore:
                self._reveal()

    # ------------------------------------------------------------------ click-through
    def set_click_through(self, enabled: bool) -> None:
        self._click_through = enabled
        self.toolbar.panel.set_click_through(enabled)
        self._apply_click_through()
        self.message.emit(
            tr("Click-through is on. Use the toolbar or hotkey to turn it off.")
            if enabled
            else tr("Click-through disabled")
        )

    def toggle_click_through(self) -> None:
        if not self._visible:
            self.show()
        self.set_click_through(not self._click_through)

    def _apply_click_through(self) -> None:
        for overlay in self.overlays.values():
            overlay.set_click_through(self._click_through)

    # ------------------------------------------------------------------ capture tokens
    def _next_capture_token(self) -> int:
        self._capture_token += 1
        return self._capture_token

    def _cancel_capture(self) -> None:
        if self._capturing or self._pending_export is not None:
            self._capture_token += 1
        self._capturing = False
        self._pending_export = None
        self._restore_after_capture = False

    # ------------------------------------------------------------------ text
    def _on_text_requested(self, point: object) -> None:
        dialog = TextDialog(self.toolbar, color=self.controller.color)
        dialog.adjustSize()
        cursor = QCursor.pos()
        screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            x = min(max(area.left(), cursor.x() + 12), area.right() - dialog.width())
            y = min(max(area.top(), cursor.y() + 12), area.bottom() - dialog.height())
            dialog.move(x, y)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.controller.add_text(point, dialog.text())
        dialog.deleteLater()

    # ------------------------------------------------------------------ rendering hooks
    def _on_segment(self, stroke: object, a: object, b: object) -> None:
        for overlay in self.overlays.values():
            overlay.render_segment(stroke, a, b)  # type: ignore[arg-type]

    def _on_stroke(self, stroke: object) -> None:
        for overlay in self.overlays.values():
            overlay.commit_stroke(stroke)

    def _on_rebuilt(self) -> None:
        for overlay in self.overlays.values():
            overlay.rebuild()

    # ------------------------------------------------------------------ save & copy
    def copy_to_clipboard(self) -> None:
        if self._frozen:
            self._export_frozen("copy")
            return
        self._start_live_export("copy")

    def save_to_notebook(self) -> None:
        if self.store is None:
            self.message.emit(tr("Notebook unavailable"))
            return
        if self._frozen:
            self._export_frozen("note")
            return
        self._start_live_export("note")

    def _start_live_export(self, action: str) -> None:
        if self._capturing:
            return
        screen = self._export_screen()
        if screen is None:
            self.message.emit(tr("No screen available"))
            return
        self._capturing = True
        self._restore_after_capture = self._visible
        self._pending_export = (action, screen)
        token = self._next_capture_token()
        self._hide_ui()
        QTimer.singleShot(CAPTURE_DELAY_MS, lambda: self._finish_live_export(token))

    def _finish_live_export(self, token: int) -> None:
        if token != self._capture_token:
            return
        pending = self._pending_export
        self._pending_export = None
        try:
            if pending is None:
                return
            action, screen = pending
            pixmap = capture_screen(screen)
            if pixmap.isNull():
                self.message.emit(tr("Screen capture failed"))
                return
            self._perform_export(action, screen, pixmap)
        finally:
            self._capturing = False
            restore = self._restore_after_capture
            self._restore_after_capture = False
            if restore:
                self._reveal()

    def _export_frozen(self, action: str) -> None:
        screen = self._export_screen()
        overlay = self.overlay_for_screen(screen) if screen is not None else None
        background = overlay.frozen_background if overlay is not None else None
        if screen is None or background is None:
            self.message.emit(tr("Screen capture failed"))
            return
        self._perform_export(action, screen, background)

    def _perform_export(
        self,
        action: str,
        screen: QScreen,
        background: QPixmap,
    ) -> None:
        try:
            if action == "note":
                note = self._note_from_screen(screen, background)
                self.new_document()
                self._restore_after_capture = False
                self.message.emit(tr("Saved to notebook"))
                self.note_saved.emit(note.id)
                return
            rect = QRectF(screen.geometry())
            scale = max(1.0, float(screen.devicePixelRatio()))
            annotations = render_annotations(self.controller.document, rect, scale)
            image = compose(annotations, rect, background=background)
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setPixmap(QPixmap.fromImage(image))
                self.message.emit(tr("Copied to clipboard"))
        except Exception:
            logger.exception("Annotation export failed")
            self.message.emit(tr("Export failed"))

    def _note_from_screen(self, screen: QScreen, background: QPixmap) -> Note:
        if self.store is None:
            raise RuntimeError("Notebook store is not available")
        geometry = screen.geometry()
        origin = QPointF(geometry.topLeft())
        title = f"{tr('Screen annotation')} {datetime.now():%Y-%m-%d %H:%M}"
        note = Note.new(
            title,
            float(max(1, geometry.width())),
            float(max(1, geometry.height())),
        )
        area = QRectF(geometry)
        for stroke in self.controller.document.strokes:
            if not stroke.bounds().intersects(area):
                continue
            note.document.add(
                Stroke(
                    tool=stroke.tool,
                    color=QColor(stroke.color),
                    width=stroke.width,
                    points=[
                        QPointF(point.x() - origin.x(), point.y() - origin.y())
                        for point in stroke.points
                    ],
                    opacity=stroke.opacity,
                    text=stroke.text,
                    font_size=stroke.font_size,
                )
            )
        note.background = background.toImage()
        self.store.save(note, note_thumbnail(note))
        return note

    # ------------------------------------------------------------------ helpers
    def clear_document(self) -> None:
        self.controller.clear()

    def new_document(self) -> None:
        self.controller.document.clear()
        self.controller.undo_stack.clear()
        self._on_rebuilt()

    def has_content(self) -> bool:
        return self.controller.has_content()
