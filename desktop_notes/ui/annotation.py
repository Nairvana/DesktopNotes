"""Coordinates overlays, toolbar, freeze capture and saving to the notebook."""

from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import QObject, QPointF, QRectF, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QImage, QPixmap, QScreen
from PySide6.QtWidgets import QApplication, QDialog

from desktop_notes.core.controller import CanvasController
from desktop_notes.core.model import Stroke
from desktop_notes.core.note import Note
from desktop_notes.i18n import tr
from desktop_notes.platform_win.screenshot import capture_screen
from desktop_notes.services.exporter import compose, render_annotations
from desktop_notes.services.notebook_store import NotebookStore, note_thumbnail
from desktop_notes.services.settings import AppSettings
from desktop_notes.ui.hint import HintPill
from desktop_notes.ui.overlay import OverlayWindow
from desktop_notes.ui.pickers import TextDialog
from desktop_notes.ui.toolbar_window import ToolbarWindow

logger = logging.getLogger("desktop_notes.annotation")

FREEZE_DELAY_MS = 180
CAPTURE_DELAY_MS = 60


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
        self._suspended = False
        self._frozen = False
        self._click_through = False
        self._click_through_paused = False
        self._selecting = False
        self._capturing = False
        self._capture_token = 0
        self._pending_export: tuple[str, QScreen, QRectF | None] | None = None
        self._restore_after_capture = False
        self._active_screen: QScreen | None = None

        self._hint: HintPill | None = None
        self.toolbar = ToolbarWindow(controller, settings)
        self.toolbar.hide_requested.connect(self._on_hide_requested)
        self.toolbar.click_through_toggle_requested.connect(self.toggle_click_through)
        self.toolbar.panel.selection_requested.connect(self.begin_selection)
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

    # ------------------------------------------------------------------ feedback
    def _say(self, text: str) -> None:
        """Keep routine feedback on screen instead of in a tray notification."""
        if self._visible and not self._suspended:
            hint = self._hint
            if hint is None:
                hint = self._hint = HintPill()
            hint.flash(text, self.toolbar)
            return
        if text:
            self.message.emit(text)

    def _dismiss_hint(self) -> None:
        if self._hint is not None:
            self._hint.dismiss()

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
                overlay.selection_completed.connect(
                    lambda rect, source=overlay: self._finish_selection(source.screen, rect)
                )
                overlay.selection_cancelled.connect(self.cancel_selection)
                overlay.click_through_toggle_requested.connect(
                    self.toggle_click_through
                )
                self.overlays[key] = overlay
            else:
                overlay.update_screen(screen)
            overlay.set_toolbar(self.toolbar)
        if self._visible and self._frozen:
            if not self._capturing and not self._suspended:
                self._frozen = False
                self._start_freeze(reveal=True)
            return
        if self._visible and not self._suspended:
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
    def suspended(self) -> bool:
        """The session is alive but its windows are parked behind another app."""
        return self._suspended

    @property
    def frozen(self) -> bool:
        return self._frozen

    @property
    def click_through(self) -> bool:
        return self._click_through

    def show(self, freeze: bool = False) -> None:
        if self._suspended:
            self.resume()
            if freeze and not self._frozen:
                self.set_frozen(True)
            return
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
        self._suspended = False
        self._click_through_paused = False
        if self._selecting:
            self._exit_selection(show_toolbar=False)
        self._cancel_capture()
        was_visible = self._visible
        self.controller.finish_current()
        self._hide_ui()
        self._reset_modes()
        self._visible = False
        if was_visible:
            self.visibility_changed.emit(False)

    def suspend(self) -> None:
        """Hide the desktop windows but keep strokes, tools and modes for a resume."""
        if not self._visible or self._suspended:
            return
        if self._selecting:
            self._exit_selection(show_toolbar=False)
        self._cancel_capture()
        self.controller.finish_current()
        self._hide_ui()
        self._suspended = True

    def resume(self) -> None:
        if not self._suspended:
            return
        self._suspended = False
        self._reveal()

    def toggle(self) -> None:
        if self._suspended:
            self.resume()
        elif self._visible:
            self.hide()
        else:
            self.show()

    def toggle_freeze(self) -> None:
        if self._suspended:
            self.resume()
        elif not self._visible:
            self.show(freeze=True)
        else:
            self.set_frozen(not self._frozen)

    def _reset_modes(self) -> None:
        self._frozen = False
        self._selecting = False
        self._click_through_paused = False
        self.toolbar.panel.set_frozen(False)
        self._click_through = False
        self.toolbar.panel.set_click_through(False)
        for overlay in self.overlays.values():
            overlay.set_selection_mode(False)
            overlay.set_click_through(False)
            overlay.clear_frozen_background()

    def _reveal(self) -> None:
        was_visible = self._visible
        self._suspended = False
        self._clear_capture_masks()
        for overlay in self.overlays.values():
            if not overlay.isVisible():
                overlay.show()
            overlay.raise_()
        self.toolbar.show_toolbar()
        self._apply_click_through()
        self._visible = True
        if not was_visible:
            self.visibility_changed.emit(True)

    def _hide_ui(self) -> None:
        self._dismiss_hint()
        for overlay in self.overlays.values():
            overlay.hide()
        self.toolbar.hide_toolbar()

    # ------------------------------------------------------------------ selection
    def _on_hide_requested(self) -> None:
        if self._selecting:
            self.cancel_selection()
        else:
            self.hide()

    def begin_selection(self) -> None:
        if not self._visible or self._suspended or self._capturing or self._selecting:
            return
        if self._click_through:
            # The overlays need the mouse while the region is dragged; the
            # saved flag puts click-through back when the selection ends.
            self._click_through_paused = True
            self.set_click_through(False)
        self.controller.finish_current()
        self._selecting = True
        self.toolbar.hide_toolbar()
        for overlay in self.overlays.values():
            overlay.set_selection_mode(True)
        active = self._selection_overlay()
        if active is not None:
            active.grabKeyboard()
        self._say(tr("Drag to select an area - right-click or Esc to cancel"))

    def cancel_selection(self) -> None:
        if not self._selecting:
            return
        self._exit_selection(show_toolbar=True)
        self._say(tr("Selection cancelled"))

    def _exit_selection(self, *, show_toolbar: bool) -> None:
        self._selecting = False
        for overlay in self.overlays.values():
            overlay.set_selection_mode(False)
        can_show = self._visible and not self._suspended and not self._capturing
        if show_toolbar and can_show:
            self.toolbar.show_toolbar()
        self._resume_click_through()

    def _selection_overlay(self) -> OverlayWindow | None:
        screen = self._export_screen()
        return self.overlay_for_screen(screen) if screen is not None else None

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
                self._say(
                    tr("Frozen screen - draw, copy or save to the notebook, then press Esc")
                )
            else:
                self._frozen = False
                self.toolbar.panel.set_frozen(False)
                self._say(tr("Screen capture failed"))
        finally:
            self._capturing = False
            restore = self._restore_after_capture
            self._restore_after_capture = False
            if restore:
                self._reveal()

    # ------------------------------------------------------------------ click-through
    def set_click_through(self, enabled: bool, *, notify: bool = True) -> None:
        self._click_through = enabled
        self.toolbar.panel.set_click_through(enabled)
        self._apply_click_through()
        if not notify:
            return
        self._say(
            tr("Click-through is on. Use the toolbar or hotkey to turn it off.")
            if enabled
            else tr("Click-through disabled")
        )

    def _resume_click_through(self) -> None:
        """Put click-through back after a selection temporarily needed the mouse."""
        if not self._click_through_paused:
            return
        self._click_through_paused = False
        self.set_click_through(True, notify=False)

    def toggle_click_through(self) -> None:
        self._click_through_paused = False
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
        self._clear_capture_masks()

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
    def save_to_notebook(self) -> None:
        if self.store is None:
            self._say(tr("Notebook unavailable"))
            return
        if self._frozen:
            self._export_frozen("note")
            return
        self._start_live_export("note")

    def _finish_selection(self, screen: QScreen, rect: object) -> None:
        if not self._selecting:
            return
        area = QRectF(rect).intersected(QRectF(screen.geometry()))
        if area.width() < 4 or area.height() < 4:
            self._exit_selection(show_toolbar=True)
            self._say(tr("Selection is too small"))
            return
        if self._frozen:
            overlay = self.overlay_for_screen(screen)
            background = overlay.frozen_background if overlay is not None else None
            self._exit_selection(show_toolbar=True)
            if background is None:
                self._say(tr("Screen capture failed"))
                return
            self._perform_region_export(screen, background, area)
            return
        self._exit_selection(show_toolbar=False)
        self._hide_capture_surfaces(screen, area)
        self._start_live_export("region", screen, area, surfaces_hidden=True)

    def _hide_capture_surfaces(self, screen: QScreen, area: QRectF) -> None:
        overlay = self.overlay_for_screen(screen)
        if overlay is not None:
            geometry = screen.geometry()
            overlay.set_capture_mask(
                QRectF(
                    area.x() - geometry.x(),
                    area.y() - geometry.y(),
                    area.width(),
                    area.height(),
                )
            )
            overlay.repaint()
        else:
            for item in self.overlays.values():
                item.hide()
        if self.toolbar.isVisible() and self.toolbar.frameGeometry().intersects(
            area.toAlignedRect()
        ):
            self.toolbar.hide_toolbar()

    def _reveal_capture_surfaces(self, screen: QScreen) -> None:
        overlay = self.overlay_for_screen(screen)
        if overlay is not None:
            overlay.set_capture_mask(None)
            overlay.repaint()
            if not overlay.isVisible():
                overlay.show()
                overlay.raise_()
        if not self.toolbar.isVisible():
            self.toolbar.show_toolbar()
        self._apply_click_through()

    def _clear_capture_masks(self) -> None:
        for overlay in self.overlays.values():
            overlay.set_capture_mask(None)

    def _start_live_export(
        self,
        action: str,
        screen: QScreen | None = None,
        rect: QRectF | None = None,
        *,
        surfaces_hidden: bool = False,
    ) -> None:
        if self._capturing:
            if surfaces_hidden:
                self._clear_capture_masks()
                if not self.toolbar.isVisible():
                    self.toolbar.show_toolbar()
            return
        screen = screen or self._export_screen()
        if screen is None:
            self._say(tr("No screen available"))
            return
        self._capturing = True
        self._restore_after_capture = self._visible
        self._pending_export = (action, screen, rect)
        token = self._next_capture_token()
        if not surfaces_hidden:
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
            action, screen, rect = pending
            pixmap = capture_screen(screen)
            if pixmap.isNull():
                self._say(tr("Screen capture failed"))
                return
            if action == "region" and self._restore_after_capture:
                self._restore_after_capture = False
                self._reveal_capture_surfaces(screen)
            self._perform_export(action, screen, pixmap, rect)
        finally:
            self._capturing = False
            restore = self._restore_after_capture
            self._restore_after_capture = False
            if restore:
                self._reveal()

    def _export_frozen(self, action: str, rect: QRectF | None = None) -> None:
        screen = self._export_screen()
        overlay = self.overlay_for_screen(screen) if screen is not None else None
        background = overlay.frozen_background if overlay is not None else None
        if screen is None or background is None:
            self._say(tr("Screen capture failed"))
            return
        self._perform_export(action, screen, background, rect)

    def _perform_export(
        self,
        action: str,
        screen: QScreen,
        background: QPixmap,
        rect: QRectF | None = None,
    ) -> None:
        try:
            if action == "region":
                if rect is not None:
                    self._perform_region_export(screen, background, rect)
                return
            if action == "note":
                rect = QRectF(screen.geometry())
                scale = max(1.0, float(screen.devicePixelRatio()))
                annotations = render_annotations(self.controller.document, rect, scale)
                image = compose(annotations, rect, background=background)
                note = self._note_from_screen(screen, background)
                clipboard = QApplication.clipboard()
                if clipboard is not None:
                    clipboard.setPixmap(QPixmap.fromImage(image))
                self.new_document()
                self._restore_after_capture = False
                self._say(tr("Saved to notebook and copied to clipboard"))
                self.note_saved.emit(note.id)
        except Exception:
            logger.exception("Annotation export failed")
            self._say(tr("Export failed"))

    def _perform_region_export(
        self,
        screen: QScreen,
        background: QPixmap,
        rect: QRectF,
    ) -> Note | None:
        try:
            area = rect.intersected(QRectF(screen.geometry()))
            if area.width() < 1 or area.height() < 1:
                return None
            scale = max(1.0, float(screen.devicePixelRatio()))
            annotations = render_annotations(self.controller.document, area, scale)
            cropped = self._crop_background(background, screen, area)
            image = compose(annotations, area, background=cropped)
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setPixmap(QPixmap.fromImage(image))
            note = None
            if self.store is not None:
                note = self._note_from_region(screen, background, area)
                self._say(
                    tr("Saved selection to notebook and copied to clipboard")
                )
            else:
                self._say(tr("Copied selection to clipboard"))
            return note
        except Exception:
            logger.exception("Annotation region export failed")
            self._say(tr("Export failed"))
            return None

    def _crop_background(
        self,
        background: QPixmap,
        screen: QScreen,
        rect: QRectF,
    ) -> QImage:
        image = background.toImage()
        geometry = screen.geometry()
        scale_x = image.width() / max(1, geometry.width())
        scale_y = image.height() / max(1, geometry.height())
        local = QRectF(
            rect.x() - geometry.x(),
            rect.y() - geometry.y(),
            rect.width(),
            rect.height(),
        )
        crop = QRectF(
            local.x() * scale_x,
            local.y() * scale_y,
            local.width() * scale_x,
            local.height() * scale_y,
        ).toAlignedRect()
        return image.copy(crop.intersected(image.rect()))

    def _note_from_region(
        self,
        screen: QScreen,
        background: QPixmap,
        rect: QRectF,
    ) -> Note:
        if self.store is None:
            raise RuntimeError("Notebook store is not available")
        title = f"{tr('Screen selection')} {datetime.now():%Y-%m-%d %H:%M}"
        note = Note.new(
            title,
            float(max(1, round(rect.width()))),
            float(max(1, round(rect.height()))),
        )
        for stroke in self.controller.document.strokes:
            if not stroke.bounds().intersects(rect):
                continue
            note.document.add(
                Stroke(
                    tool=stroke.tool,
                    color=QColor(stroke.color),
                    width=stroke.width,
                    points=[
                        QPointF(point.x() - rect.x(), point.y() - rect.y())
                        for point in stroke.points
                    ],
                    opacity=stroke.opacity,
                    text=stroke.text,
                    font_size=stroke.font_size,
                )
            )
        note.background = self._crop_background(background, screen, rect)
        self.store.save(note, note_thumbnail(note))
        return note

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
