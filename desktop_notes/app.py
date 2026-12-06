"""Application entry point and runtime wiring."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import logging
import os
import sys
import tempfile

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from desktop_notes.core.controller import CanvasController
from desktop_notes.core.model import Document
from desktop_notes.core.tools import Tool
from desktop_notes.i18n import tr
from desktop_notes.platform_win.foreground import foreground_is_external
from desktop_notes.platform_win.hotkeys import HotkeyError, HotkeyManager
from desktop_notes.platform_win.single_instance import SingleInstanceGuard
from desktop_notes.services.exporter import render_annotations
from desktop_notes.services.logging_setup import (
    install_excepthook,
    install_qt_message_handler,
    setup_logging,
)
from desktop_notes.services.notebook_store import NotebookStore
from desktop_notes.services.paths import AppPaths
from desktop_notes.services.settings import AppSettings
from desktop_notes.ui.annotation import AnnotationSession
from desktop_notes.ui.help_dialog import HelpDialog
from desktop_notes.ui.icons import app_icon
from desktop_notes.ui.notebook_window import NotebookWindow
from desktop_notes.ui.settings_dialog import SettingsDialog
from desktop_notes.ui.theme import apply_theme
from desktop_notes.ui.toolbar_items import TOOLBAR_ITEMS
from desktop_notes.ui.tray import TrayIcon
from desktop_notes.version import APP_ID, APP_NAME, ORG_NAME, __version__

logger = logging.getLogger("desktop_notes.app")

WIDTH_KEYS = ("pen", "highlighter", "eraser", "shape", "text", "laser")


def _tool_preferences(settings: AppSettings) -> tuple[QColor, dict[str, int], Tool, str]:
    color = QColor(str(settings.get("tool/color", "#E53935")))
    if not color.isValid():
        color = QColor("#E53935")
    widths = {
        key: settings.get_int(f"tool/{key}_width", 3)
        for key in WIDTH_KEYS
    }
    try:
        tool = Tool(str(settings.get("tool/last_tool", "pen")))
    except ValueError:
        tool = Tool.PEN
    eraser_mode = str(settings.get("tool/eraser_mode", "pixel"))
    if eraser_mode not in {"pixel", "stroke"}:
        eraser_mode = "pixel"
    return color, widths, tool, eraser_mode


def _save_tool_preferences(settings: AppSettings, controller: CanvasController) -> None:
    settings.set("tool/color", controller.color.name())
    settings.set("tool/last_tool", controller.tool.value)
    settings.set("tool/eraser_mode", controller.eraser_mode)
    for key, value in controller.widths.items():
        settings.set(f"tool/{key}_width", value)


def _virtual_desktop() -> tuple[float, float]:
    rect = QRect()
    for screen in QGuiApplication.screens():
        rect = rect.united(screen.geometry())
    if rect.isNull():
        return 1920.0, 1080.0
    return float(rect.width()), float(rect.height())


class DesktopNotesApp(QObject):
    """Owns every long-lived object and coordinates the two modes."""

    def __init__(
        self,
        app: QApplication,
        paths: AppPaths,
        settings: AppSettings,
        guard: SingleInstanceGuard | None = None,
        *,
        start_visible: bool = True,
        initial: str = "notebook",
        self_test: bool = False,
    ) -> None:
        super().__init__()
        self.app = app
        self.paths = paths
        self.settings = settings
        self.guard = guard
        self._self_test = self_test
        self._shutting_down = False
        self._settings_dialog: SettingsDialog | None = None

        self.store = NotebookStore(paths)
        if settings.get_bool("general/first_run", True):
            try:
                self.store.ensure_welcome()
            except Exception:
                logger.exception("Could not create the welcome note")
            settings.set("general/first_run", False)

        color, widths, tool, eraser_mode = _tool_preferences(settings)
        width, height = _virtual_desktop()
        self.annotation_controller = CanvasController(
            Document(width, height),
            color=color,
            widths=widths,
            tool=tool,
            eraser_mode=eraser_mode,
        )
        self.annotation_controller.tool_changed.connect(
            lambda _tool: self._persist_annotation_tool_state()
        )
        self.annotation_controller.color_changed.connect(
            lambda _color: self._persist_annotation_tool_state()
        )
        self.annotation_controller.width_changed.connect(
            lambda _width: self._persist_annotation_tool_state()
        )
        self.annotation_controller.eraser_mode_changed.connect(
            lambda _mode: self._persist_annotation_tool_state()
        )

        self.annotation = AnnotationSession(
            self.annotation_controller,
            settings,
            store=self.store,
        )
        self.annotation.message.connect(self._notify)
        self.annotation.note_saved.connect(self._on_annotation_saved)
        self.annotation.notebook_requested.connect(self.show_notebook)
        self.annotation.settings_requested.connect(self.show_settings)

        self.notebook = NotebookWindow(self.store, settings, paths)
        self.notebook.annotate_requested.connect(self.show_annotation)
        self.notebook.settings_requested.connect(self.show_settings)
        self.notebook.message.connect(self._notify)
        self.notebook.activated.connect(self._on_notebook_activated)
        self.notebook.quit_requested.connect(self.app.quit)
        self.annotation_controller.eraser_mode_changed.connect(
            self.notebook.set_eraser_mode
        )
        self.notebook.eraser_mode_changed.connect(
            self.annotation_controller.set_eraser_mode
        )

        self.tray = TrayIcon(app)
        self.tray.annotate_requested.connect(self.toggle_annotation)
        self.tray.freeze_requested.connect(self.show_freeze)
        self.tray.notebook_requested.connect(self.show_notebook)
        self.tray.settings_requested.connect(self.show_settings)
        self.tray.quit_requested.connect(self.app.quit)

        app.focusWindowChanged.connect(self._on_focus_window_changed)
        app.applicationStateChanged.connect(self._on_application_state_changed)

        self.hotkeys = HotkeyManager(app)
        self._register_hotkeys()

        self.notebook.reload_library()
        if guard is not None:
            guard.message_received.connect(self._on_instance_message)

        if initial == "annotate":
            self.show_annotation()
        elif initial == "freeze":
            self.show_freeze()
        elif start_visible:
            self.show_notebook()

    # ------------------------------------------------------------------ modes
    def show_notebook(self) -> None:
        if self.annotation.visible:
            self.annotation.suspend()
        self.notebook.show_window()

    def show_annotation(self) -> None:
        self.notebook.minimize_window()
        self.annotation.show()

    def show_freeze(self) -> None:
        self.notebook.minimize_window()
        self.annotation.show(freeze=True)

    def _on_notebook_activated(self) -> None:
        """Park the desktop toolbar whenever the notebook takes the foreground."""
        if self.annotation.visible:
            self.annotation.suspend()

    def _on_focus_window_changed(self, window: object) -> None:
        """Bring the parked annotation toolbar back over another application."""
        if window is not None:
            return
        self._resume_parked_toolbar()

    def _on_application_state_changed(self, state: object) -> None:
        if state == Qt.ApplicationState.ApplicationActive:
            return
        self._resume_parked_toolbar()

    def _resume_parked_toolbar(self) -> None:
        if not self.annotation.suspended:
            return
        if foreground_is_external() is False:
            # A window of ours is still in front (a native open/save dialog, for
            # instance); the session stays parked until another app takes over.
            return
        self.annotation.resume()

    def _on_annotation_saved(self, note_id: str) -> None:
        if self.annotation.visible:
            self.annotation.hide()
        self.notebook.show_window(select_id=note_id)

    def toggle_annotation(self) -> None:
        if self.annotation.suspended:
            self.annotation.resume()
        elif self.annotation.visible:
            self.annotation.hide()
        else:
            self.show_annotation()

    def toggle_freeze(self) -> None:
        if self.annotation.visible:
            self.annotation.toggle_freeze()
        else:
            self.show_freeze()

    # ------------------------------------------------------------------ hotkeys
    def _hotkey_actions(self):
        return {
            "annotate": self.toggle_annotation,
            "freeze": self.toggle_freeze,
            "notebook": self.show_notebook,
        }

    def _register_hotkeys(self) -> None:
        if not self.hotkeys.available:
            return
        callbacks = self._hotkey_actions()
        failures = self._register_hotkey_set(callbacks)
        if failures:
            logger.warning("Hotkeys busy on first try: %s", failures)
            # A shutting-down instance may still hold the combinations for a
            # moment, so try once more before bothering anyone.
            QTimer.singleShot(1500, lambda: self._retry_hotkeys(failures))

    def _register_hotkey_set(
        self, callbacks: dict[str, object]
    ) -> list[tuple[str, str]]:
        failures: list[tuple[str, str]] = []
        for name, sequence in self.settings.hotkeys().items():
            try:
                self.hotkeys.register(name, sequence, callbacks[name])
            except HotkeyError as exc:
                logger.info("Hotkey %s (%s) unavailable: %s", name, sequence, exc)
                failures.append((name, sequence))
        return failures

    def _retry_hotkeys(self, failures: list[tuple[str, str]]) -> None:
        callbacks = self._hotkey_actions()
        still_busy: list[str] = []
        for name, sequence in failures:
            try:
                self.hotkeys.register(name, sequence, callbacks[name])
            except HotkeyError:
                still_busy.append(sequence)
        if not still_busy:
            return
        logger.warning("Hotkeys still taken: %s", still_busy)
        self._notify(
            tr("Some global hotkeys are used by another app:")
            + "\n"
            + "、".join(still_busy)
            + "\n"
            + tr("Pick a different combination in Settings → Hotkeys.")
        )

    def _rebind_hotkeys(self, specs: dict[str, str]) -> list[str]:
        return self.hotkeys.rebind(specs, self._hotkey_actions())

    # ------------------------------------------------------------------ settings
    def show_settings(self) -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        self.notebook.flush()
        annotation_active = self.annotation.visible
        if annotation_active:
            parent = None
        elif self.notebook.isVisible() and not self.notebook.isMinimized():
            parent = self.notebook
        else:
            parent = None
        dialog = SettingsDialog(
            self.settings,
            self.paths,
            hotkey_rebinder=self._rebind_hotkeys,
            parent=parent,
        )
        if annotation_active:
            dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            if screen is not None:
                dialog.adjustSize()
                dialog.move(screen.availableGeometry().center() - dialog.rect().center())
        self._settings_dialog = dialog
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            self._settings_dialog = None
            dialog.deleteLater()
        if not accepted:
            return
        self.settings.apply_language()
        apply_theme(self.app, self.settings.theme())
        self._refresh_theme_icons()
        self.annotation.toolbar.reload_order()
        if dialog.data_folder_changed:
            self._notify(
                tr("Data folder changed. Restart Desktop Notes to use the new folder.")
            )
        if dialog.language_changed:
            self._notify(
                tr("Restart Desktop Notes to apply the new language everywhere.")
            )

    # ------------------------------------------------------------------ instance
    def _on_instance_message(self, command: str) -> None:
        if command == "annotate":
            self.show_annotation()
        elif command == "freeze":
            self.show_freeze()
        elif command == "settings":
            self.show_settings()
        elif command == "ping":
            logger.info("Another instance pinged the running app")
        else:
            self.show_notebook()

    # ------------------------------------------------------------------ helpers
    def _refresh_theme_icons(self) -> None:
        self.notebook.refresh_icons()
        self.tray.refresh_icons()

    def _notify(self, message: str, title: str = "") -> None:
        if not message:
            return
        logger.info("Message: %s", message)
        if not self._self_test:
            self.tray.notify(title or APP_NAME, message)

    def _persist_annotation_tool_state(self) -> None:
        _save_tool_preferences(self.settings, self.annotation_controller)

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        logger.info("Shutting down")
        try:
            self.notebook.shutdown()
        except Exception:
            logger.exception("Notebook shutdown failed")
        try:
            self._persist_annotation_tool_state()
            self.annotation.hide()
        except Exception:
            logger.exception("Annotation shutdown failed")
        self.hotkeys.shutdown()
        if self.guard is not None:
            self.guard.shutdown()
        self.tray.hide()
        self.settings.sync()


def create_application(argv: list[str]) -> QApplication:
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    with contextlib.suppress(AttributeError, TypeError):
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    if sys.platform == "win32":
        with contextlib.suppress(Exception):
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_icon())
    return app


def _parse_args(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(prog=APP_NAME)
    parser.add_argument("--silent", action="store_true", help="start hidden in the tray")
    parser.add_argument("--annotate", action="store_true", help="start in annotation mode")
    parser.add_argument("--freeze", action="store_true", help="start with a frozen screen")
    parser.add_argument("--notebook", action="store_true", help="open the notebook")
    parser.add_argument("--self-test", action="store_true", dest="self_test")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--version", action="store_true")
    args, qt_args = parser.parse_known_args(argv[1:])
    return args, [argv[0], *qt_args]


def _initial_mode(args: argparse.Namespace) -> str:
    if args.freeze:
        return "freeze"
    if args.annotate:
        return "annotate"
    return "notebook"


def _instance_message(args: argparse.Namespace) -> str:
    if args.silent:
        return "ping"
    return _initial_mode(args)


def _run_self_test(controller: DesktopNotesApp, app: QApplication, paths: AppPaths) -> int:
    failures: list[str] = []
    screenshots = paths.cache / "self-test"
    screenshots.mkdir(parents=True, exist_ok=True)

    def check(label: str, callback) -> None:
        try:
            value = callback()
            if value is False:
                raise AssertionError("returned False")
            print(f"[ok] {label}")
        except Exception as exc:
            failures.append(f"{label}: {exc}")
            logger.exception("Self-test failed: %s", label)

    def draw(controller_: CanvasController, origin: float = 120.0) -> None:
        controller_.set_tool(Tool.PEN)
        controller_.begin(QPointF(origin, origin))
        controller_.move(QPointF(origin + 40, origin + 40))
        controller_.move(QPointF(origin + 100, origin + 60))
        controller_.end(QPointF(origin + 120, origin + 80))

    check("welcome note", lambda: len(controller.store.list_notes()) > 0)

    note_id = controller.store.list_notes()[0].id

    def open_note() -> bool:
        controller.notebook.open_note(note_id)
        note = controller.notebook._note
        return note is not None and note.id == note_id

    check("open note", open_note)
    note_controller = controller.notebook._controller
    check("note controller", lambda: note_controller is not None)
    before = len(note_controller.document.strokes)

    def draw_note() -> bool:
        draw(note_controller)
        return len(note_controller.document.strokes) == before + 1

    check("draw stroke", draw_note)
    check(
        "undo redo",
        lambda: (
            note_controller.undo(),
            len(note_controller.document.strokes) == before,
            note_controller.redo(),
            len(note_controller.document.strokes) == before + 1,
        )[-1],
    )

    def save_note() -> bool:
        controller.notebook._dirty = True
        controller.notebook._save_current()
        return controller.store.load(note_id) is not None

    check("save and reload note", save_note)

    def grab_notebook() -> bool:
        controller.notebook.show_window()
        app.processEvents()
        pixmap = controller.notebook.grab()
        pixmap.save(str(screenshots / "notebook.png"))
        return not pixmap.isNull() and pixmap.width() > 400

    check("notebook screenshot", grab_notebook)

    annotation_controller = controller.annotation_controller
    annotation_before = len(annotation_controller.document.strokes)
    check(
        "annotation draw",
        lambda: (
            draw(annotation_controller, 160.0),
            len(annotation_controller.document.strokes) == annotation_before + 1,
        )[-1],
    )

    def grab_overlay() -> bool:
        controller.annotation.show()
        app.processEvents()
        overlay = next(iter(controller.annotation.overlays.values()), None)
        if overlay is None:
            return False
        pixmap = overlay.grab()
        pixmap.save(str(screenshots / "overlay.png"))
        return not pixmap.isNull()

    check("annotation overlay", grab_overlay)

    def grab_toolbar() -> bool:
        controller.annotation.toolbar.show_toolbar()
        app.processEvents()
        pixmap = controller.annotation.toolbar.grab()
        pixmap.save(str(screenshots / "toolbar.png"))
        return not pixmap.isNull() and pixmap.height() > 30

    check("annotation toolbar screenshot", grab_toolbar)

    def export_layer() -> bool:
        image = render_annotations(
            annotation_controller.document,
            QRectF(0, 0, 800, 600),
            1.0,
        )
        image.save(str(screenshots / "annotation-layer.png"))
        return not image.isNull() and image.width() == 800

    check("render export layer", export_layer)

    def save_annotation_note() -> bool:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return False
        draw(annotation_controller, 200.0)
        background = QPixmap(screen.geometry().size())
        background.fill(QColor("#F2F2F2"))
        saved: list[str] = []
        controller.annotation.note_saved.connect(saved.append)
        controller.annotation._perform_export("note", screen, background)
        app.processEvents()
        if len(saved) != 1:
            return False
        note = controller.store.load(saved[0])
        if note.background is None or not note.document.strokes:
            return False
        pixmap = controller.notebook.grab()
        pixmap.save(str(screenshots / "annotation-note.png"))
        return not pixmap.isNull()

    check("save annotation to notebook", save_annotation_note)

    def data_folder_migration() -> bool:
        dialog = SettingsDialog(
            controller.settings,
            controller.paths,
            hotkey_rebinder=controller._rebind_hotkeys,
        )
        target = paths.root.parent / "moved-data"
        moved = dialog._apply_data_folder(target)
        dialog.deleteLater()
        return moved and (target / "notebooks").is_dir() and (target / "settings.ini").is_file()

    check("data folder migration", data_folder_migration)

    def settings_dialog() -> bool:
        dialog = SettingsDialog(
            controller.settings,
            controller.paths,
            hotkey_rebinder=controller._rebind_hotkeys,
        )
        hotkeys, errors = dialog._collect_hotkeys()
        dialog.deleteLater()
        return (
            dialog.tabs.count() == 4
            and not errors
            and len(hotkeys) == 3
            and dialog.order_list.count() + dialog.available_list.count()
            == len(TOOLBAR_ITEMS)
        )

    check("settings dialog", settings_dialog)

    def help_dialog() -> bool:
        dialog = HelpDialog(controller.settings)
        dialog.show()
        app.processEvents()
        pixmap = dialog.grab()
        pixmap.save(str(screenshots / "quick-help.png"))
        tabs = dialog.tabs.count()
        dialog.close()
        dialog.deleteLater()
        return tabs == 3 and not pixmap.isNull() and pixmap.width() > 400

    check("quick help dialog", help_dialog)

    check("dark theme", lambda: apply_theme(app, "dark") in {"dark", "light"})
    check("system theme", lambda: apply_theme(app, controller.settings.theme()) in {"dark", "light"})

    controller.annotation.hide()
    controller.notebook.hide_window()
    controller.shutdown()
    app.processEvents()

    if failures:
        print("SELF-TEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        print(f"Screenshots: {screenshots}")
        return 1
    print(f"SELF-TEST OK - screenshots: {screenshots}")
    return 0


def run(argv: list[str] | None = None) -> int:
    argv = [str(item) for item in (sys.argv if argv is None else argv)]
    args, qt_argv = _parse_args(argv)
    if args.version:
        print(f"{APP_NAME} {__version__}")
        return 0

    if args.self_test:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ.setdefault("DESKTOP_NOTES_INSTANCE", f"DesktopNotesSelfTest-{os.getpid()}")
        test_dir = tempfile.mkdtemp(prefix="desktop-notes-selftest-")
        os.environ["DESKTOP_NOTES_DATA_DIR"] = test_dir

    app = create_application(qt_argv)
    paths = AppPaths()
    paths.ensure()
    log = setup_logging(paths.logs, debug=args.debug or args.self_test)
    install_qt_message_handler(log)
    install_excepthook(log)

    settings = AppSettings(paths.settings_file)
    settings.apply_language()
    apply_theme(app, settings.theme())

    first_run = settings.get_bool("general/first_run", True)
    guard: SingleInstanceGuard | None = None
    if not args.self_test:
        guard = SingleInstanceGuard()
        if not guard.acquire(_instance_message(args)):
            logger.info("Another instance is already running")
            return 0

    start_visible = not args.silent and (
        not settings.get_bool("general/start_minimized", False) or first_run
    )
    if args.self_test:
        start_visible = False

    try:
        controller = DesktopNotesApp(
            app,
            paths,
            settings,
            guard,
            start_visible=start_visible,
            initial=_initial_mode(args),
            self_test=args.self_test,
        )
    except Exception:
        logger.exception("Could not start Desktop Notes")
        interactive = (
            not args.silent
            and not args.self_test
            and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen"
        )
        if interactive:
            QMessageBox.critical(
                None,
                APP_NAME,
                f"Desktop Notes could not start.\n\n{tr('See the log for details:')}\n{paths.logs}",
            )
        return 1

    app.aboutToQuit.connect(controller.shutdown)

    if args.self_test:
        try:
            return _run_self_test(controller, app, paths)
        except Exception:
            logger.exception("Self-test crashed")
            return 1
    return app.exec()


__all__ = ["DesktopNotesApp", "create_application", "run"]
