from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QIcon,
    QImage,
    QPainter,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QDialog,
    QFileDialog,
    QToolButton,
)

from desktop_notes.app import DesktopNotesApp
from desktop_notes.core.controller import CanvasController
from desktop_notes.core.model import Document
from desktop_notes.core.tools import Tool
from desktop_notes.services.notebook_store import NotebookStore
from desktop_notes.ui import pickers
from desktop_notes.ui.annotation import AnnotationSession
from desktop_notes.ui.help_dialog import HelpDialog
from desktop_notes.ui.icons import ICON_DIR, app_icon, icon, pixmap
from desktop_notes.ui.notebook_window import NotebookWindow
from desktop_notes.ui.overlay import OverlayWindow
from desktop_notes.ui.page_canvas import EditorToolbar, PageCanvas
from desktop_notes.ui.pickers import ColorPopup, LiveColorDialog, WidthPopup
from desktop_notes.ui.settings_dialog import SettingsDialog
from desktop_notes.ui.theme import apply_theme
from desktop_notes.ui.tool_panel import ToolPanel
from desktop_notes.ui.toolbar_window import ToolbarWindow

pytestmark = pytest.mark.usefixtures("qapp")


def draw(controller: CanvasController) -> None:
    controller.begin(QPointF(40, 40))
    controller.move(QPointF(80, 60))
    controller.move(QPointF(130, 100))
    controller.end(QPointF(160, 120))


def wheel(widget, notches: int = 1, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
    event = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(),
        QPoint(0, 120 * notches),
        Qt.MouseButton.NoButton,
        modifiers,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)


def test_icons_exist_and_render(qapp):
    for path in ICON_DIR.glob("*.svg"):
        assert pixmap(path.stem, "#FFFFFF", 16).width() == 32
    assert not icon("pen").isNull()
    assert not app_icon().isNull()


def brightest_pixel(pixmap: QPixmap) -> int:
    image = pixmap.toImage()
    peak = 0
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            if color.alpha():
                peak = max(peak, color.red(), color.green(), color.blue())
    return peak


def test_icon_active_state_uses_tint_not_white(qapp):
    active = icon("settings", "#202124", 18).pixmap(
        QSize(18, 18), QIcon.Mode.Active, QIcon.State.Off
    )
    assert brightest_pixel(active) < 128


def help_rows(tree) -> dict[str, str]:
    rows: dict[str, str] = {}
    for index in range(tree.topLevelItemCount()):
        group = tree.topLevelItem(index)
        for child_index in range(group.childCount()):
            child = group.child(child_index)
            rows[child.text(0)] = child.text(1)
    return rows


def test_help_dialog_lists_shortcuts(qapp, settings):
    dialog = HelpDialog(settings)
    assert dialog.windowTitle() == "Quick help"
    titles = [dialog.tabs.tabText(index) for index in range(dialog.tabs.count())]
    assert titles == ["Global", "Annotation", "Notebook"]

    global_rows = help_rows(dialog.global_tree)
    assert global_rows[settings.hotkeys()["annotate"]] == "Show or hide annotation"
    assert global_rows[settings.hotkeys()["freeze"]] == "Freeze the screen"

    annotation = help_rows(dialog.annotation_tree)
    for key in ("P", "H", "E", "L", "R", "O", "A", "T", "G", "Esc", "Wheel", "Shift+Wheel"):
        assert key in annotation
    assert annotation["Right-click eraser"] == "Switch normal / whole-stroke erasing"
    assert annotation["Ctrl+Y / Ctrl+Shift+Z"] == "Redo"

    notebook = help_rows(dialog.notebook_tree)
    assert notebook["F1"] == "Open quick help"
    assert notebook["Ctrl+Wheel"] == "Zoom the page"
    assert notebook["Shift+Wheel"] == "Scroll the page"
    dialog.deleteLater()


def test_notebook_help_menu_opens_quick_help(qapp, paths, settings):
    store = NotebookStore(paths)
    store.ensure_welcome()
    window = NotebookWindow(store, settings, paths)
    assert window.quick_help_action in window.help_menu.actions()
    assert window.quick_help_action.shortcut().toString() == "F1"
    window._show_help()
    assert window._help_dialog is not None
    assert window._help_dialog.windowTitle() == "Quick help"
    window._help_dialog.close()
    window.deleteLater()


def test_annotation_popups_stay_above_overlays(qapp):
    for popup in (ColorPopup(), WidthPopup()):
        assert popup.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
        popup.deleteLater()


def test_live_color_dialog_is_topmost_and_non_native(qapp):
    dialog = LiveColorDialog(QColor("#E53935"))
    assert dialog.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert dialog.testOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
    dialog.deleteLater()


class FakeColorDialog(QObject):
    currentColorChanged = Signal(QColor)

    def __init__(self, initial, parent=None) -> None:
        super().__init__()
        self.result_code = QDialog.DialogCode.Rejected
        self.selected = QColor()
        self.deleted = False

    def exec(self):
        self.currentColorChanged.emit(QColor("#123456"))
        return self.result_code

    def selectedColor(self) -> QColor:
        return self.selected

    def deleteLater(self) -> None:
        self.deleted = True


def custom_color_popup(monkeypatch, fake, current=None):
    monkeypatch.setattr(pickers, "LiveColorDialog", lambda *_args, **_kwargs: fake)
    popup = ColorPopup()
    if current is not None:
        popup.set_current(QColor(current))
    colors: list[QColor] = []
    popup.color_selected.connect(colors.append)
    popup._more_colors()
    return popup, colors


def test_custom_color_previews_live_and_reverts_on_cancel(qapp, monkeypatch):
    fake = FakeColorDialog(QColor("#1E88E5"))
    popup, colors = custom_color_popup(monkeypatch, fake, "#1E88E5")
    assert [color.name() for color in colors] == ["#123456", "#1e88e5"]
    assert fake.deleted
    popup.deleteLater()


def test_custom_color_keeps_the_selected_color(qapp, monkeypatch):
    fake = FakeColorDialog(QColor("#E53935"))
    fake.result_code = QDialog.DialogCode.Accepted
    fake.selected = QColor("#0F9D58")
    popup, colors = custom_color_popup(monkeypatch, fake)
    assert colors[-1].name() == "#0f9d58"
    assert fake.deleted
    popup.deleteLater()


def test_settings_dialog_stays_on_top_during_annotation(qapp, paths, settings, monkeypatch):
    captured: dict[str, object] = {}

    class FakeSettingsDialog:
        data_folder_changed = False
        language_changed = False

        def __init__(self, *args, **kwargs) -> None:
            captured["parent"] = kwargs.get("parent")

        def setWindowFlag(self, flag, enabled=True) -> None:
            if flag == Qt.WindowType.WindowStaysOnTopHint and enabled:
                captured["topmost"] = True

        def adjustSize(self) -> None:
            pass

        def rect(self) -> QRect:
            return QRect(0, 0, 560, 480)

        def move(self, point) -> None:
            captured["center"] = point

        def exec(self):
            return QDialog.DialogCode.Rejected

        def deleteLater(self) -> None:
            pass

    monkeypatch.setattr("desktop_notes.app.SettingsDialog", FakeSettingsDialog)
    app_window = DesktopNotesApp(
        qapp,
        paths,
        settings,
        None,
        start_visible=True,
        self_test=True,
    )
    app_window.show_annotation()
    qapp.processEvents()
    app_window.show_settings()
    assert app_window.annotation.visible
    assert captured["parent"] is None
    assert captured["topmost"] is True
    assert "center" in captured
    app_window.shutdown()
    app_window.notebook.deleteLater()


def test_annotation_toolbar_contains_every_action(qapp, settings):
    controller = CanvasController(Document(800, 600))
    panel = ToolPanel(controller)
    layout = panel.layout()
    for widget in (
        panel.undo_button,
        panel.redo_button,
        panel.clear_button,
        panel.copy_button,
        panel.save_button,
        panel.freeze_button,
        panel.click_through_button,
        panel.notebook_button,
        panel.settings_button,
        panel.hide_button,
    ):
        assert layout.indexOf(widget) >= 0
        assert widget.toolTip()
    assert panel.findChildren(QToolButton)
    assert panel.sizeHint().width() > 800
    panel.deleteLater()

    toolbar = ToolbarWindow(controller, settings)
    assert toolbar.width() >= 800
    assert toolbar.height() > 30
    toolbar.deleteLater()


def test_editor_toolbar_contains_right_side_actions(qapp, settings):
    controller = CanvasController(Document(1600, 900))
    toolbar = EditorToolbar(controller)
    layout = toolbar.layout()
    for widget in (
        toolbar.undo_button,
        toolbar.redo_button,
        toolbar.clear_button,
        toolbar.grid_button,
        toolbar.zoom_out_button,
        toolbar.zoom_in_button,
        toolbar.fit_button,
        toolbar.export_button,
    ):
        assert layout.indexOf(widget) >= 0
    assert layout.indexOf(toolbar.zoom_label) >= 0
    toolbar.deleteLater()


def test_page_canvas_zoom_and_render(qapp, settings):
    controller = CanvasController(Document(1600, 900))
    canvas = PageCanvas(controller)
    assert 0.2 <= canvas.zoom <= 1.5
    assert canvas.set_zoom(1.25) == pytest.approx(1.25)
    assert canvas.set_zoom(99.0) <= 1.5
    assert canvas.set_zoom(0.01) >= 0.2
    fitted = canvas.zoom_to_fit(QSize(900, 700))
    assert 0.2 <= fitted <= 1.5
    canvas.set_dot_grid(False)
    canvas.set_dot_grid(True)
    draw(controller)
    canvas.deleteLater()


def test_notebook_window_library_and_autosave(qapp, paths, settings):
    store = NotebookStore(paths)
    welcome = store.ensure_welcome()
    assert welcome is not None
    window = NotebookWindow(store, settings, paths)
    window.reload_library()
    assert window.note_list.count() == 1
    assert window._note is not None
    assert window.stack.currentIndex() == 0
    assert window.title_edit.text()

    controller = window._controller
    before = len(controller.document.strokes)
    draw(controller)
    assert len(controller.document.strokes) == before + 1
    window._dirty = True
    window._save_current()
    reloaded = store.load(window._note.id)
    assert len(reloaded.document.strokes) == before + 1
    window.shutdown()


def test_notebook_refits_page_after_resize(qapp, paths, settings):
    store = NotebookStore(paths)
    store.ensure_welcome()
    window = NotebookWindow(store, settings, paths)
    window.resize(1200, 820)
    window.show()
    window.reload_library()
    QTest.qWait(150)
    assert window._note is not None
    zoomed = window.canvas.zoom

    window.resize(900, 640)
    QTest.qWait(150)
    viewport = window.scroll.viewport().size()
    assert viewport.width() > 80
    assert window.canvas.zoom < zoomed
    assert window.canvas.page_rect.width() <= viewport.width()
    assert window.canvas.page_rect.height() <= viewport.height()

    window._zoom_by_factor(1.15)
    manual = window.canvas.zoom
    window.resize(1000, 700)
    QTest.qWait(150)
    assert window.canvas.zoom == pytest.approx(manual)
    window.shutdown()
    window.deleteLater()


def test_notebook_window_clamped_to_screen(qapp, paths, settings):
    store = NotebookStore(paths)
    store.ensure_welcome()
    window = NotebookWindow(store, settings, paths)
    window.resize(2000, 2000)
    window.move(-200, -200)
    window.show()
    window._clamp_to_screen()
    available = window.screen().availableGeometry()
    frame = window.frameGeometry()
    assert frame.left() >= available.left()
    assert frame.top() >= available.top()
    assert frame.right() <= available.right()
    assert frame.bottom() <= available.bottom()
    window.shutdown()
    window.deleteLater()


def test_notebook_minimizes_for_annotation_and_restores(qapp, paths, settings):
    store = NotebookStore(paths)
    store.ensure_welcome()
    window = NotebookWindow(store, settings, paths)
    window.show_window()
    qapp.processEvents()
    assert window.isVisible() and not window.isMinimized()

    window.minimize_window()
    qapp.processEvents()
    assert window.isMinimized()

    restored: list[bool] = []
    window.restored.connect(lambda: restored.append(True))
    window.showNormal()
    qapp.processEvents()
    assert restored == [True]
    assert not window.isMinimized()
    window.shutdown()
    window.deleteLater()


def test_annotation_mode_keeps_taskbar_entry(qapp, paths, settings):
    app_window = DesktopNotesApp(
        qapp,
        paths,
        settings,
        None,
        start_visible=True,
        self_test=True,
    )
    qapp.processEvents()
    assert app_window.notebook.isVisible()

    app_window.show_annotation()
    qapp.processEvents()
    assert app_window.annotation.visible
    assert app_window.notebook.isMinimized()

    # Clicking the taskbar button restores the notebook and leaves annotation.
    app_window.notebook.showNormal()
    qapp.processEvents()
    assert not app_window.annotation.visible
    assert app_window.notebook.isVisible() and not app_window.notebook.isMinimized()

    app_window.shutdown()
    app_window.notebook.deleteLater()


def test_settings_dialog_tabs_and_hotkeys(qapp, paths, settings):
    dialog = SettingsDialog(settings, paths, hotkey_rebinder=lambda _specs: [])
    assert dialog.tabs.count() == 3
    hotkeys, errors = dialog._collect_hotkeys()
    assert not errors
    assert set(hotkeys) == {"annotate", "freeze", "notebook"}
    dialog._reset_hotkeys()
    assert dialog.language_combo.count() == 3
    assert dialog.theme_combo.count() == 3
    dialog.deleteLater()


def test_blank_overlay_remains_hit_testable(qapp, settings):
    controller = CanvasController(Document(800, 600))
    overlay = OverlayWindow(QGuiApplication.primaryScreen(), controller)
    image = QImage(overlay.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    overlay.render(painter, QPoint(0, 0))
    painter.end()
    assert image.pixelColor(4, 4).alpha() > 0
    assert overlay.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    overlay.deleteLater()


def test_toolbar_tool_shortcuts(qapp, settings):
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    toolbar.show_toolbar()
    qapp.processEvents()
    QTest.keyClick(toolbar, Qt.Key.Key_H)
    assert controller.tool is Tool.HIGHLIGHTER
    QTest.keyClick(toolbar, Qt.Key.Key_G)
    assert controller.tool is Tool.LASER
    toolbar.deleteLater()


def test_annotation_session_overlay_and_undo(qapp, settings):
    controller = CanvasController(Document(800, 600))
    session = AnnotationSession(controller, settings)
    assert len(session.overlays) == len(QGuiApplication.screens())
    session.show()
    qapp.processEvents()
    assert session.visible
    assert session.toolbar.isVisible()

    draw(controller)
    overlay = next(iter(session.overlays.values()))
    assert len(controller.document.strokes) == 1
    assert not overlay._renderer.cache.isNull()

    controller.undo()
    assert controller.document.strokes == []
    session.hide()
    qapp.processEvents()
    assert not session.visible
    session.toolbar.deleteLater()


def test_eraser_right_click_toggles_mode(qapp):
    controller = CanvasController(Document(800, 600))
    panel = ToolPanel(controller)
    assert panel.eraser_button is not None
    QTest.mouseClick(panel.eraser_button, Qt.MouseButton.RightButton)
    assert controller.eraser_mode == "stroke"
    assert "whole stroke" in panel.eraser_button.toolTip()
    QTest.mouseClick(panel.eraser_button, Qt.MouseButton.RightButton)
    assert controller.eraser_mode == "pixel"
    assert "normal" in panel.eraser_button.toolTip()
    panel.deleteLater()


def test_wheel_adjusts_brush_width(qapp):
    controller = CanvasController(Document(400, 200))
    canvas = PageCanvas(controller)
    start = controller.width
    wheel(canvas)
    assert controller.width == start + 1
    wheel(canvas, -1)
    assert controller.width == start

    controller.set_tool(Tool.ERASER)
    eraser = controller.width
    wheel(canvas)
    assert controller.width == eraser + 2

    zoom_events: list[float] = []
    canvas.zoom_requested.connect(zoom_events.append)
    before = controller.width
    wheel(canvas, modifiers=Qt.KeyboardModifier.ControlModifier)
    assert controller.width == before
    assert zoom_events

    overlay = OverlayWindow(QGuiApplication.primaryScreen(), controller)
    controller.set_tool(Tool.PEN)
    before = controller.width
    wheel(overlay)
    assert controller.width == before + 1
    overlay.deleteLater()
    canvas.deleteLater()


def test_theme_switching(qapp):
    assert apply_theme(qapp, "dark") == "dark"
    assert apply_theme(qapp, "light") == "light"
    assert apply_theme(qapp, "system") in {"dark", "light"}


def test_theme_switch_refreshes_notebook_icons(qapp, paths, settings):
    apply_theme(qapp, "dark")
    store = NotebookStore(paths)
    note = store.ensure_welcome()
    window = NotebookWindow(store, settings, paths)
    window.show()
    window.open_note(note.id)
    qapp.processEvents()
    dark_tone = window.settings_button.icon().pixmap(
        QSize(18, 18), QIcon.Mode.Normal, QIcon.State.Off
    )
    assert brightest_pixel(dark_tone) > 180

    apply_theme(qapp, "light")
    window.refresh_icons()
    light_tone = window.settings_button.icon().pixmap(
        QSize(18, 18), QIcon.Mode.Normal, QIcon.State.Off
    )
    assert brightest_pixel(light_tone) < 128
    assert "255, 255, 255" not in window.editor_toolbar.color_button.styleSheet()
    window.shutdown()
    window.deleteLater()


def test_settings_theme_change_refreshes_app_icons(qapp, paths, settings, monkeypatch):
    apply_theme(qapp, "dark")
    settings.set("general/theme", "dark")

    class FakeSettingsDialog:
        data_folder_changed = False
        language_changed = False

        def __init__(self, *args, **kwargs) -> None:
            settings.set("general/theme", "light")

        def exec(self):
            return QDialog.DialogCode.Accepted

        def deleteLater(self) -> None:
            pass

    monkeypatch.setattr("desktop_notes.app.SettingsDialog", FakeSettingsDialog)
    app_window = DesktopNotesApp(
        qapp,
        paths,
        settings,
        None,
        start_visible=True,
        self_test=True,
    )
    qapp.processEvents()
    dark_tone = app_window.notebook.settings_button.icon().pixmap(
        QSize(18, 18), QIcon.Mode.Normal, QIcon.State.Off
    )
    assert brightest_pixel(dark_tone) > 180

    app_window.show_settings()
    light_tone = app_window.notebook.settings_button.icon().pixmap(
        QSize(18, 18), QIcon.Mode.Normal, QIcon.State.Off
    )
    assert app_window.settings.theme() == "light"
    assert brightest_pixel(light_tone) < 128
    app_window.shutdown()
    app_window.notebook.deleteLater()


def test_entry_point_self_test(tmp_path):
    project = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run(
        [sys.executable, str(project / "main.py"), "--self-test"],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SELF-TEST OK" in result.stdout


def test_page_canvas_renders_note_background(qapp):
    controller = CanvasController(Document(400, 200))
    canvas = PageCanvas(controller)
    background = QImage(400, 200, QImage.Format.Format_ARGB32_Premultiplied)
    background.fill(QColor("#123456"))
    canvas.set_background(background)

    image = QImage(canvas.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    canvas.render(painter, QPoint(0, 0))
    painter.end()

    center = canvas.page_rect.center().toPoint()
    assert image.pixelColor(center).name() == "#123456"
    canvas.deleteLater()


def test_annotation_save_creates_note_with_background(qapp, paths, settings):
    store = NotebookStore(paths)
    screen = QGuiApplication.primaryScreen()
    geometry = screen.geometry()
    controller = CanvasController(Document(geometry.width(), geometry.height()))
    session = AnnotationSession(controller, settings, store=store)
    draw(controller)

    background = QPixmap(geometry.size())
    background.fill(QColor("#334455"))
    saved: list[str] = []
    session.note_saved.connect(saved.append)
    session._perform_export("note", screen, background)

    assert len(saved) == 1
    assert controller.document.is_empty()
    note = store.load(saved[0])
    assert note.background is not None
    assert note.background.pixelColor(3, 3).name() == "#334455"
    assert len(note.document.strokes) == 1
    origin = geometry.topLeft()
    first = note.document.strokes[0].points[0]
    assert first.x() == pytest.approx(40 - origin.x())
    assert first.y() == pytest.approx(40 - origin.y())

    session.hide()
    session.toolbar.deleteLater()


def test_annotation_save_opens_the_new_note(qapp, paths, settings):
    app_window = DesktopNotesApp(
        qapp,
        paths,
        settings,
        None,
        start_visible=True,
        self_test=True,
    )
    qapp.processEvents()
    screen = QGuiApplication.primaryScreen()
    draw(app_window.annotation_controller)
    background = QPixmap(screen.geometry().size())
    background.fill(QColor("#445566"))

    app_window.annotation._perform_export("note", screen, background)
    qapp.processEvents()

    note = app_window.notebook._note
    assert note is not None
    assert note.background is not None
    assert note.background.pixelColor(2, 2).name() == "#445566"
    assert note.document.strokes
    assert not app_window.annotation.visible

    app_window.shutdown()
    app_window.notebook.deleteLater()


def test_settings_choose_data_folder(qapp, paths, settings, tmp_path, monkeypatch):
    settings.set("general/theme", "system")
    settings.sync()
    target = tmp_path / "new-data"
    target.mkdir()
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        staticmethod(lambda *args, **kwargs: str(target)),
    )

    dialog = SettingsDialog(settings, paths, hotkey_rebinder=lambda _specs: [])
    dialog._choose_data_folder()
    assert dialog.folder_edit.text() == str(target.resolve())
    assert not dialog.data_dir_hint.isHidden()
    assert dialog._apply_data_folder(target)
    assert dialog.data_folder_changed
    assert (target / "notebooks").is_dir()
    assert (target / "settings.ini").exists()
    assert paths.bootstrap is None
    dialog.deleteLater()


def test_frozen_annotation_saves_overlay_capture(qapp, paths, settings):
    store = NotebookStore(paths)
    screen = QGuiApplication.primaryScreen()
    geometry = screen.geometry()
    controller = CanvasController(Document(geometry.width(), geometry.height()))
    session = AnnotationSession(controller, settings, store=store)
    draw(controller)
    overlay = session.overlay_for_screen(screen)
    assert overlay is not None
    background = QPixmap(geometry.size())
    background.fill(QColor("#556677"))
    overlay.set_frozen_background(background)
    session._frozen = True

    saved: list[str] = []
    session.note_saved.connect(saved.append)
    session.save_to_notebook()
    assert len(saved) == 1
    note = store.load(saved[0])
    assert note.background is not None
    assert note.background.pixelColor(5, 5).name() == "#556677"
    assert controller.document.is_empty()

    session.hide()
    session.toolbar.deleteLater()
