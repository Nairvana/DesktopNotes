from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QIcon,
    QImage,
    QPainter,
    QPalette,
    QPixmap,
    QStandardItem,
    QStandardItemModel,
    QWheelEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QDialog,
    QFileDialog,
    QMenu,
    QStyleOptionViewItem,
    QToolButton,
)

from desktop_notes.app import DesktopNotesApp
from desktop_notes.core.controller import CanvasController
from desktop_notes.core.model import Document, Stroke
from desktop_notes.core.note import Note
from desktop_notes.core.tools import Tool
from desktop_notes.services.notebook_store import NotebookStore, note_thumbnail
from desktop_notes.ui import pickers
from desktop_notes.ui.annotation import AnnotationSession
from desktop_notes.ui.help_dialog import HelpDialog
from desktop_notes.ui.icons import ICON_DIR, app_icon, icon, pixmap
from desktop_notes.ui.note_delegate import ROW_HEIGHT, NoteItemDelegate
from desktop_notes.ui.notebook_window import NotebookWindow
from desktop_notes.ui.overlay import OverlayWindow
from desktop_notes.ui.page_canvas import MAX_ZOOM, EditorToolbar, PageCanvas
from desktop_notes.ui.pickers import ColorPopup, LiveColorDialog, WidthPopup
from desktop_notes.ui.settings_dialog import SettingsDialog
from desktop_notes.ui.theme import apply_theme
from desktop_notes.ui.tool_panel import ToolPanel
from desktop_notes.ui.toolbar_items import (
    DEFAULT_TOOLBAR_ORDER,
    ORDER_SETTING,
    TOOLBAR_ITEMS,
    parse_toolbar_order,
    serialize_toolbar_order,
)
from desktop_notes.ui.toolbar_window import MIN_TOOLBAR_SIZE, ToolbarWindow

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
    for key in (
        "P / B",
        "H",
        "E",
        "L",
        "R",
        "O",
        "A",
        "T",
        "G",
        "I",
        "Esc",
        "Wheel",
        "Shift+Wheel",
    ):
        assert key in annotation
    assert annotation["I"] == "Toggle click-through"
    assert annotation["Right-click eraser"] == "Switch normal / whole-stroke erasing"
    assert annotation["Ctrl+Y / Ctrl+Shift+Z"] == "Redo"
    assert annotation["Toolbar"] == "Save selected area and copy it"
    assert annotation["Drag toolbar edge"] == "Resize the toolbar"
    assert annotation["Double-click handle"] == "Reset the toolbar size"

    notebook = help_rows(dialog.notebook_tree)
    assert notebook["F1"] == "Open quick help"
    assert notebook["Ctrl+Wheel"] == "Zoom the page"
    assert notebook["Shift+Wheel"] == "Scroll the page"
    assert notebook["Right-click note"] == "Copy note to clipboard"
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
    for widget in (
        panel.undo_button,
        panel.redo_button,
        panel.clear_button,
        panel.select_button,
        panel.save_button,
        panel.freeze_button,
        panel.click_through_button,
        panel.notebook_button,
        panel.settings_button,
        panel.hide_button,
    ):
        assert panel.isAncestorOf(widget)
        assert widget.toolTip()
    assert panel.findChildren(QToolButton)
    assert panel.sizeHint().width() > 600
    assert not panel.resize_grip.isHidden()
    panel.deleteLater()

    toolbar = ToolbarWindow(controller, settings)
    assert toolbar.width() >= 240
    assert toolbar.width() <= 460
    assert toolbar.height() > 30
    toolbar.deleteLater()


def test_annotation_toolbar_reflows_when_narrow(qapp, settings):
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    toolbar.show_toolbar()
    qapp.processEvents()

    wide_height = toolbar.panel.heightForWidth(900)
    narrow_height = toolbar.panel.heightForWidth(260)
    assert narrow_height > wide_height

    toolbar.set_toolbar_size(260, save=False)
    qapp.processEvents()
    assert toolbar.width() == 260
    assert toolbar.height() == narrow_height

    panel = toolbar.panel
    rows = {
        button.geometry().top()
        for button in (panel.undo_button, panel.clear_button, panel.notebook_button)
    }
    assert len(rows) > 1
    assert panel._buttons[Tool.PEN].geometry().top() < panel.undo_button.geometry().top()
    toolbar.deleteLater()


def test_annotation_toolbar_auto_height_tracks_wrapping(qapp, settings):
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    toolbar.show_toolbar()
    qapp.processEvents()

    wide_height = toolbar.panel.heightForWidth(440)
    narrow_height = toolbar.panel.heightForWidth(240)
    assert narrow_height > wide_height

    toolbar._start_resize("r", QPoint(440, 10))
    toolbar._resize_to(QPoint(240, 10))
    toolbar._finish_resize()
    assert toolbar.width() == 240
    assert toolbar.height() == narrow_height

    toolbar._start_resize("r", QPoint(240, 10))
    toolbar._resize_to(QPoint(440, 10))
    toolbar._finish_resize()
    assert toolbar.width() == 440
    assert toolbar.height() == wide_height

    toolbar._start_resize("r", QPoint(440, 10))
    toolbar._resize_to(QPoint(440, 400))
    toolbar._finish_resize()
    assert toolbar.height() == wide_height
    toolbar.deleteLater()


def test_annotation_toolbar_ignores_stale_height(qapp, settings):
    settings.set("toolbar/width", 240)
    settings.set("toolbar/height", 265)
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    assert toolbar.width() == 240
    assert toolbar.height() == toolbar.panel.heightForWidth(240)
    toolbar.deleteLater()


def test_annotation_toolbar_reload_order_refits_height(qapp, settings):
    settings.set("toolbar/width", 240)
    settings.set("toolbar/height", 265)
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    before = toolbar.height()
    assert before == toolbar.panel.heightForWidth(240)

    settings.set(ORDER_SETTING, serialize_toolbar_order(["pen", "eraser", "hide"]))
    toolbar.reload_order()
    assert toolbar.height() == max(
        toolbar.minimumHeight(), toolbar.panel.heightForWidth(240)
    )
    assert toolbar.height() < before
    toolbar.deleteLater()


def test_annotation_toolbar_edge_drag_resizes(qapp, settings):
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    toolbar.show_toolbar()
    qapp.processEvents()

    start = QPoint(toolbar.width() - 3, toolbar.height() // 2)
    finish = start - QPoint(100, 0)
    QTest.mousePress(toolbar.panel, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(toolbar.panel, finish)
    QTest.mouseRelease(toolbar.panel, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, finish)
    qapp.processEvents()
    assert toolbar.width() == 340
    assert toolbar.height() == toolbar.panel.heightForWidth(340)
    assert toolbar._resize_mode == ""

    QTest.mouseClick(
        toolbar.panel._buttons[Tool.ERASER],
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(15, 15),
    )
    qapp.processEvents()
    assert controller.tool is Tool.ERASER
    toolbar.deleteLater()


def test_toolbar_content_clears_the_resize_grip(qapp):
    controller = CanvasController(Document(800, 600))
    panel = ToolPanel(controller)
    panel.set_order(
        ["pen", "eraser", "color", "width", "clear", "click_through", "select", "save"]
    )
    panel.resize(240, panel.heightForWidth(240))
    panel.show()
    qapp.processEvents()
    grip = panel.resize_grip.geometry()
    for widget in panel._widgets.values():
        if widget.isVisible():
            assert not widget.geometry().intersects(grip)
    panel.deleteLater()


def test_hidden_active_tool_refits_toolbar(qapp, settings):
    settings.set(ORDER_SETTING, serialize_toolbar_order(["eraser", "hide"]))
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    toolbar.show_toolbar()
    qapp.processEvents()

    controller.set_tool(Tool.LINE)
    qapp.processEvents()
    assert not toolbar.panel._buttons[Tool.LINE].isHidden()
    assert toolbar.height() == max(
        toolbar.minimumHeight(), toolbar.panel.heightForWidth(toolbar.width())
    )
    toolbar.deleteLater()


def test_toolbar_panel_follows_window_resize(qapp, settings):
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    toolbar.show_toolbar()
    qapp.processEvents()

    toolbar.resize(300, 120)
    qapp.processEvents()
    assert toolbar.panel.size() == toolbar.size()
    narrow = toolbar.panel.save_button.geometry()

    toolbar.resize(600, 120)
    qapp.processEvents()
    assert toolbar.panel.size() == toolbar.size()
    assert toolbar.panel.save_button.geometry() != narrow
    assert toolbar.panel.resize_grip.geometry().right() < toolbar.panel.width()

    toolbar._apply_size(240)
    qapp.processEvents()
    assert toolbar.panel.size() == toolbar.size()
    grip = toolbar.panel.resize_grip.geometry()
    for widget in toolbar.panel._widgets.values():
        if widget.isVisible():
            assert not widget.geometry().intersects(grip)
    toolbar.deleteLater()


def test_annotation_toolbar_tools_shift_with_width(qapp, settings):
    settings.set(
        ORDER_SETTING,
        serialize_toolbar_order(
            ["pen", "eraser", "color", "width", "clear", "click_through", "select", "save"]
        ),
    )
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    toolbar.show_toolbar()
    qapp.processEvents()

    toolbar.set_toolbar_size(700, save=False)
    qapp.processEvents()
    wide_pen = toolbar.panel._widgets["pen"].geometry()
    wide_save = toolbar.panel._widgets["save"].geometry()
    wide_height = toolbar.height()
    assert wide_save.top() == wide_pen.top()

    toolbar.set_toolbar_size(280, save=False)
    qapp.processEvents()
    narrow_pen = toolbar.panel._widgets["pen"].geometry()
    narrow_save = toolbar.panel._widgets["save"].geometry()
    assert toolbar.height() > wide_height
    assert narrow_pen.x() != wide_pen.x()
    assert narrow_save.x() != wide_save.x()
    assert narrow_save.top() > narrow_pen.top()
    toolbar.deleteLater()


def test_annotation_toolbar_can_collapse_to_one_column(qapp, settings):
    settings.set(
        ORDER_SETTING,
        serialize_toolbar_order(
            ["pen", "eraser", "color", "width", "clear", "click_through", "select", "save"]
        ),
    )
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    toolbar.show_toolbar()
    qapp.processEvents()

    toolbar.set_toolbar_size(10, save=False)
    qapp.processEvents()
    assert toolbar.width() == MIN_TOOLBAR_SIZE.width()
    panel = toolbar.panel
    buttons = [panel._widgets[key] for key in panel.order if key in panel._widgets]
    tops = [button.geometry().top() for button in buttons]
    assert tops == sorted(tops)
    assert len(set(tops)) == len(tops)
    assert len({button.geometry().x() for button in buttons}) == 1
    assert toolbar.height() > 200

    grip = panel.resize_grip.geometry()
    for widget in panel._widgets.values():
        if widget.isVisible():
            assert not widget.geometry().intersects(grip)

    toolbar.set_toolbar_size(440, save=False)
    qapp.processEvents()
    assert toolbar.height() == max(
        MIN_TOOLBAR_SIZE.height(), panel.heightForWidth(440)
    )
    toolbar.deleteLater()


def test_annotation_toolbar_size_limits_and_persistence(qapp, settings):
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)

    toolbar.set_toolbar_size(10)
    assert toolbar.width() == MIN_TOOLBAR_SIZE.width()
    assert toolbar.height() == max(
        MIN_TOOLBAR_SIZE.height(),
        toolbar.panel.heightForWidth(MIN_TOOLBAR_SIZE.width()),
    )

    toolbar.set_toolbar_size(420)
    assert toolbar.width() == 420
    assert toolbar.height() == toolbar.panel.heightForWidth(420)
    toolbar._start_resize("r", QPoint(500, 500))
    toolbar._resize_to(QPoint(560, 530))
    toolbar._finish_resize()
    saved_width = toolbar.width()
    assert saved_width == 480
    assert toolbar.height() == toolbar.panel.heightForWidth(saved_width)
    assert settings.get_int("toolbar/width") == saved_width
    assert settings.get_int("toolbar/height") == toolbar.height()

    restored = ToolbarWindow(controller, settings)
    assert restored.width() == saved_width
    assert restored.height() == restored.panel.heightForWidth(saved_width)

    restored.reset_toolbar_size()
    assert restored.width() == 440
    assert restored.height() == restored.panel.heightForWidth(restored.width())

    toolbar.deleteLater()
    restored.deleteLater()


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
    assert 0.2 <= fitted <= MAX_ZOOM
    canvas.set_dot_grid(False)
    canvas.set_dot_grid(True)
    draw(controller)
    canvas.deleteLater()


def test_small_note_fits_beyond_manual_zoom(qapp, settings):
    controller = CanvasController(Document(400, 300))
    canvas = PageCanvas(controller)
    viewport = QSize(900, 700)
    fitted = canvas.zoom_to_fit(viewport)
    assert fitted > MAX_ZOOM
    assert canvas.zoom == fitted
    # The limiting pair of edges lands on the viewport border.
    assert abs(canvas.width() - viewport.width()) <= 1
    assert canvas.height() < viewport.height()
    # Manual zooming keeps its own, lower ceiling.
    assert canvas.set_zoom(canvas.zoom * 2) <= MAX_ZOOM
    assert canvas.zoom_to_fit(viewport) == fitted
    canvas.deleteLater()


def test_zoom_to_fit_touches_an_edge_pair(qapp, settings):
    viewport = QSize(1000, 640)
    for page in ((1920, 1080), (1080, 1920), (400, 300), (200, 900)):
        controller = CanvasController(Document(page[0], page[1]))
        canvas = PageCanvas(controller)
        canvas.zoom_to_fit(viewport)
        wide = abs(canvas.width() - viewport.width()) <= 1
        tall = abs(canvas.height() - viewport.height()) <= 1
        assert wide != tall
        canvas.deleteLater()


def test_notebook_small_note_fills_the_window(qapp, paths, settings):
    store = NotebookStore(paths)
    store.ensure_welcome()
    note = Note.new("small selection", 400.0, 300.0)
    store.save(note, note_thumbnail(note))
    window = NotebookWindow(store, settings, paths)
    window.show_window()
    window.resize(1200, 900)
    window.reload_library()
    qapp.processEvents()

    window.open_note(note.id)
    qapp.processEvents()
    window._fit_timer.stop()
    window._fit_page()
    viewport = window.scroll.viewport().size()
    assert window.canvas.zoom > MAX_ZOOM
    assert (
        window.canvas.width() >= viewport.width() - 2
        or window.canvas.height() >= viewport.height() - 2
    )
    assert window.editor_toolbar.zoom_label.text() == (
        f"{round(window.canvas.zoom * 100)}%"
    )

    # Enlarging the window keeps following it while fit mode is on.
    larger = window.canvas.zoom
    window.resize(1400, 940)
    qapp.processEvents()
    window._fit_page()
    assert window.canvas.zoom >= larger
    window.shutdown()
    window.deleteLater()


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
    window.activated.connect(lambda: restored.append(True))
    window.showNormal()
    qapp.processEvents()
    assert restored == [True]
    assert not window.isMinimized()
    window.shutdown()
    window.deleteLater()


def test_annotation_mode_keeps_taskbar_entry(qapp, paths, settings, monkeypatch):
    monkeypatch.setattr("desktop_notes.app.foreground_is_external", lambda: None)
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

    # Clicking the taskbar button restores the notebook and parks the desktop
    # toolbar instead of leaving annotation mode.
    app_window.notebook.showNormal()
    qapp.processEvents()
    assert app_window.annotation.visible
    assert app_window.annotation.suspended
    assert not app_window.annotation.toolbar.isVisible()
    overlays = app_window.annotation.overlays.values()
    assert not any(overlay.isVisible() for overlay in overlays)
    assert app_window.notebook.isVisible() and not app_window.notebook.isMinimized()

    # Another application coming forward brings the toolbar back.
    app_window._on_focus_window_changed(object())  # a window inside this app
    assert app_window.annotation.suspended
    app_window._on_focus_window_changed(None)  # no window of ours has focus
    qapp.processEvents()
    assert not app_window.annotation.suspended
    assert app_window.annotation.toolbar.isVisible()

    app_window.annotation.suspend()
    app_window._on_application_state_changed(Qt.ApplicationState.ApplicationActive)
    assert app_window.annotation.suspended
    app_window._on_application_state_changed(Qt.ApplicationState.ApplicationInactive)
    qapp.processEvents()
    assert not app_window.annotation.suspended

    # A native dialog owned by this process keeps the session parked.
    app_window.annotation.suspend()
    monkeypatch.setattr("desktop_notes.app.foreground_is_external", lambda: False)
    app_window._on_focus_window_changed(None)
    assert app_window.annotation.suspended
    monkeypatch.setattr("desktop_notes.app.foreground_is_external", lambda: True)
    app_window._on_focus_window_changed(None)
    qapp.processEvents()
    assert not app_window.annotation.suspended

    app_window.shutdown()
    app_window.notebook.deleteLater()


def test_settings_dialog_tabs_and_hotkeys(qapp, paths, settings):
    dialog = SettingsDialog(settings, paths, hotkey_rebinder=lambda _specs: [])
    assert dialog.tabs.count() == 4
    assert dialog.order_list.count() + dialog.available_list.count() == len(
        TOOLBAR_ITEMS
    )
    hotkeys, errors = dialog._collect_hotkeys()
    assert not errors
    assert set(hotkeys) == {"annotate", "freeze", "notebook"}
    dialog._reset_hotkeys()
    assert dialog.language_combo.count() == 3
    assert dialog.theme_combo.count() == 3
    assert dialog.start_minimized_check.text() == "Start minimized to tray"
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
    QTest.keyClick(toolbar, Qt.Key.Key_B)
    assert controller.tool is Tool.PEN
    QTest.keyClick(toolbar, Qt.Key.Key_E)
    assert controller.tool is Tool.ERASER

    toggles: list[bool] = []
    toolbar.click_through_toggle_requested.connect(lambda: toggles.append(True))
    QTest.keyClick(toolbar, Qt.Key.Key_I)
    assert toggles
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

    QTest.keyClick(session.toolbar, Qt.Key.Key_I)
    assert session.click_through
    QTest.keyClick(session.toolbar, Qt.Key.Key_I)
    assert not session.click_through
    QTest.keyClick(overlay, Qt.Key.Key_I)
    assert session.click_through
    QTest.keyClick(overlay, Qt.Key.Key_H)
    assert controller.tool is Tool.HIGHLIGHTER
    QTest.keyClick(overlay, Qt.Key.Key_B)
    assert controller.tool is Tool.PEN
    session.hide()
    qapp.processEvents()
    assert not session.visible
    session.toolbar.deleteLater()


def test_annotation_feedback_uses_on_screen_hint(qapp, settings):
    controller = CanvasController(Document(800, 600))
    session = AnnotationSession(controller, settings)
    emitted: list[str] = []
    session.message.connect(emitted.append)
    session.show()
    qapp.processEvents()

    session._say("Saved to notebook and copied to clipboard")
    qapp.processEvents()
    assert emitted == []
    assert session._hint is not None and session._hint.isVisible()
    assert session._hint.text == "Saved to notebook and copied to clipboard"
    assert session._hint.label.text()

    session.hide()
    qapp.processEvents()
    assert not session._hint.isVisible()
    session._say("Notebook unavailable")
    assert emitted == ["Notebook unavailable"]
    session._hint.deleteLater()
    session.toolbar.deleteLater()


def test_annotation_suspend_keeps_session_for_resume(qapp, settings):
    controller = CanvasController(Document(800, 600))
    session = AnnotationSession(controller, settings)
    session.show()
    qapp.processEvents()
    draw(controller)
    overlay = next(iter(session.overlays.values()))
    session.set_click_through(True)

    session.suspend()
    qapp.processEvents()
    assert session.visible and session.suspended
    assert not session.toolbar.isVisible()
    assert not overlay.isVisible()
    assert len(controller.document.strokes) == 1

    session.resume()
    qapp.processEvents()
    assert not session.suspended
    assert session.toolbar.isVisible()
    assert overlay.isVisible()
    assert session.click_through
    assert not overlay._renderer.cache.isNull()

    # An explicit hide drops the parked session as well as the windows.
    session.suspend()
    session.hide()
    qapp.processEvents()
    assert not session.visible
    assert not session.suspended
    assert not session.click_through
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
    clipboard = QApplication.clipboard()
    clipboard.clear()
    session._perform_export("note", screen, background)

    assert len(saved) == 1
    assert controller.document.is_empty()
    copied = clipboard.pixmap()
    assert not copied.isNull()
    assert copied.width() >= geometry.width()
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


def test_annotation_region_saves_note_and_clipboard(qapp, paths, settings):
    store = NotebookStore(paths)
    screen = QGuiApplication.primaryScreen()
    geometry = screen.geometry()
    controller = CanvasController(Document(geometry.width(), geometry.height()))
    session = AnnotationSession(controller, settings, store=store)
    draw(controller)

    rect = QRectF(geometry.x() + 20, geometry.y() + 20, 220, 160)
    background = QPixmap(geometry.size())
    background.fill(QColor("#334455"))
    clipboard = QApplication.clipboard()
    clipboard.clear()

    note = session._perform_region_export(screen, background, rect)
    assert note is not None
    assert not controller.document.is_empty()
    loaded = store.load(note.id)
    assert loaded.page_width == pytest.approx(220)
    assert loaded.page_height == pytest.approx(160)
    assert loaded.background is not None
    assert loaded.background.pixelColor(3, 3).name() == "#334455"
    assert loaded.document.strokes
    first = loaded.document.strokes[0].points[0]
    assert first.x() == pytest.approx(40 - rect.x())
    assert first.y() == pytest.approx(40 - rect.y())
    copied = clipboard.pixmap()
    assert not copied.isNull()
    assert copied.width() >= 200

    session.hide()
    session.toolbar.deleteLater()


def test_annotation_selection_saves_frozen_region(qapp, paths, settings):
    store = NotebookStore(paths)
    screen = QGuiApplication.primaryScreen()
    geometry = screen.geometry()
    controller = CanvasController(Document(geometry.width(), geometry.height()))
    session = AnnotationSession(controller, settings, store=store)
    session.show()
    qapp.processEvents()
    overlay = session.overlay_for_screen(screen)
    assert overlay is not None
    background = QPixmap(geometry.size())
    background.fill(QColor("#445566"))
    overlay.set_frozen_background(background)
    session._frozen = True

    session.begin_selection()
    assert session._selecting
    assert overlay.selection_mode
    assert not session.toolbar.isVisible()

    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(60, 50))
    QTest.mouseMove(overlay, QPoint(260, 210))
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(260, 210))
    qapp.processEvents()

    assert not session._selecting
    assert not overlay.selection_mode
    assert session.toolbar.isVisible()
    summaries = store.list_notes()
    assert len(summaries) == 1
    note = store.load(summaries[0].id)
    assert note.page_width == pytest.approx(200)
    assert note.page_height == pytest.approx(160)
    assert note.background is not None
    assert note.background.pixelColor(2, 2).name() == "#445566"
    session.hide()
    session.toolbar.deleteLater()


def test_selection_drag_updates_only_the_changed_region(qapp):
    controller = CanvasController(Document(800, 600))
    screen = QGuiApplication.primaryScreen()

    class RecordingOverlay(OverlayWindow):
        def __init__(self, *args):
            self.updates: list[tuple] = []
            super().__init__(*args)

        def update(self, *args):
            self.updates.append(args)
            super().update(*args)

    overlay = RecordingOverlay(screen, controller)
    overlay.show()
    qapp.processEvents()
    overlay.set_selection_mode(True)
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
    overlay.updates.clear()
    QTest.mouseMove(overlay, QPoint(140, 120))
    qapp.processEvents()

    rects = [args[0] for args in overlay.updates if args and isinstance(args[0], QRect)]
    assert rects
    assert rects[-1].width() < overlay.width() // 2
    assert rects[-1].height() < overlay.height() // 2
    overlay.deleteLater()


def test_capture_masked_overlay_ignores_input(qapp):
    controller = CanvasController(Document(800, 600))
    overlay = OverlayWindow(QGuiApplication.primaryScreen(), controller)
    overlay.show()
    overlay.set_capture_mask(QRectF(30, 30, 80, 60))
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(40, 40))
    QTest.mouseMove(overlay, QPoint(120, 90))
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(120, 90))
    assert controller.document.is_empty()
    assert not controller.drawing
    overlay.deleteLater()


def test_capture_mask_clears_only_the_selection(qapp):
    controller = CanvasController(Document(800, 600))
    overlay = OverlayWindow(QGuiApplication.primaryScreen(), controller)
    background = QPixmap(overlay.size())
    background.fill(QColor("#7A8FA6"))
    overlay.set_frozen_background(background)
    overlay.show()
    qapp.processEvents()

    overlay.set_capture_mask(QRectF(100, 100, 200, 150))
    qapp.processEvents()
    image = overlay.grab().toImage()
    assert image.pixelColor(150, 150).alpha() <= 2
    assert image.pixelColor(500, 500).red() > 100

    overlay.set_capture_mask(None)
    qapp.processEvents()
    assert overlay.grab().toImage().pixelColor(150, 150).red() > 100
    overlay.deleteLater()


def test_live_selection_restores_ui_before_export(qapp, settings, monkeypatch):
    controller = CanvasController(Document(800, 600))
    session = AnnotationSession(controller, settings)
    session.show()
    qapp.processEvents()
    screen = QGuiApplication.primaryScreen()
    overlay = session.overlay_for_screen(screen)
    assert overlay is not None

    pixmap = QPixmap(screen.geometry().size())
    pixmap.fill(QColor("#445566"))
    monkeypatch.setattr(
        "desktop_notes.ui.annotation.capture_screen",
        lambda _screen: pixmap,
    )
    observed: list[tuple[bool, bool]] = []

    def fake_export(_action, _screen, _background, _rect=None):
        observed.append((overlay._capture_mask is not None, session.toolbar.isVisible()))

    monkeypatch.setattr(session, "_perform_export", fake_export)

    session.begin_selection()
    assert not session.toolbar.isVisible()
    session._finish_selection(
        screen,
        QRectF(screen.geometry().x() + 10, screen.geometry().y() + 10, 120, 90),
    )
    assert session._capturing
    assert overlay._capture_mask is not None
    assert overlay.isVisible()
    session._finish_live_export(session._capture_token)

    assert observed == [(False, True)]
    assert overlay._capture_mask is None
    assert session.toolbar.isVisible()
    assert not session._capturing
    session.hide()
    session.toolbar.deleteLater()


def test_annotation_selection_can_be_cancelled(qapp, settings):
    controller = CanvasController(Document(800, 600))
    session = AnnotationSession(controller, settings)
    session.show()
    qapp.processEvents()
    overlay = session.overlay_for_screen(QGuiApplication.primaryScreen())
    assert overlay is not None

    session.begin_selection()
    QTest.mousePress(overlay, Qt.MouseButton.RightButton, pos=QPoint(80, 80))
    qapp.processEvents()
    assert not session._selecting
    assert not overlay.selection_mode
    session.hide()
    session.toolbar.deleteLater()


def test_selection_restores_click_through(qapp, settings):
    controller = CanvasController(Document(800, 600))
    session = AnnotationSession(controller, settings)
    session.show()
    qapp.processEvents()
    session.set_click_through(True)
    assert session.click_through

    session.begin_selection()
    # The overlays need the mouse while the region is dragged.
    assert not session.click_through
    assert session._click_through_paused

    session.cancel_selection()
    assert session.click_through
    assert not session._click_through_paused
    assert session.overlay_for_screen(QGuiApplication.primaryScreen())._click_through
    session.hide()
    session.toolbar.deleteLater()


def test_selection_export_keeps_click_through(qapp, settings, monkeypatch):
    controller = CanvasController(Document(800, 600))
    session = AnnotationSession(controller, settings)
    session.show()
    qapp.processEvents()
    screen = QGuiApplication.primaryScreen()
    pixmap = QPixmap(screen.geometry().size())
    pixmap.fill(QColor("#334455"))
    monkeypatch.setattr(
        "desktop_notes.ui.annotation.capture_screen",
        lambda _screen: pixmap,
    )
    monkeypatch.setattr(session, "_perform_export", lambda *_args, **_kwargs: None)
    session.set_click_through(True)
    session.begin_selection()
    session._finish_selection(
        screen,
        QRectF(screen.geometry().x() + 20, screen.geometry().y() + 20, 140, 100),
    )
    session._finish_live_export(session._capture_token)
    qapp.processEvents()
    assert session.click_through
    assert not session._click_through_paused
    session.hide()
    session.toolbar.deleteLater()


def test_notebook_context_menu_copies_note(qapp, paths, settings, monkeypatch):
    store = NotebookStore(paths)
    store.ensure_welcome()
    window = NotebookWindow(store, settings, paths)
    window.show()
    window.reload_library()
    qapp.processEvents()

    menus: list[QMenu] = []
    monkeypatch.setattr(QMenu, "exec_", lambda menu, *args, **kwargs: menus.append(menu))
    item = window.note_list.item(0)
    assert item is not None
    window._list_menu(window.note_list.visualItemRect(item).center())
    assert menus
    actions = {action.text(): action for action in menus[0].actions()}
    assert "Copy to clipboard" in actions

    QApplication.clipboard().clear()
    actions["Copy to clipboard"].trigger()
    qapp.processEvents()
    copied = QApplication.clipboard().pixmap()
    assert not copied.isNull()
    assert copied.width() > 300
    assert window.status_label.text() == "Copied to clipboard"
    window.shutdown()
    window.deleteLater()


def test_note_group_roundtrip_and_manifest_update(qapp, paths):
    store = NotebookStore(paths)
    note = store.create("Grouped")
    assert store.load(note.id).group == ""
    store.assign_group([note.id], "Physics")
    loaded = store.load(note.id)
    assert loaded.group == "Physics"
    assert loaded.title == "Grouped"
    before = loaded.modified
    store.assign_group([note.id], "Math")
    again = store.load(note.id)
    assert again.group == "Math"
    # Regrouping must not reorder the library by modifying the timestamp.
    assert again.modified == before


def test_multi_selection_keeps_the_open_page(qapp, paths, settings):
    store = NotebookStore(paths)
    store.create("Alpha")
    second = store.create("Beta")
    store.create("Gamma")
    window = NotebookWindow(store, settings, paths)
    window.show()
    window.reload_library()
    qapp.processEvents()
    window.open_note(second.id)
    qapp.processEvents()

    window.note_list.selectAll()
    qapp.processEvents()

    assert len(window.selected_ids()) == 3
    assert window._note is not None and window._note.id == second.id
    assert window.status_label.text().startswith("Selected 3")
    window.shutdown()
    window.deleteLater()


def test_multi_select_delete_moves_every_selected_note_to_trash(
    qapp, paths, settings, monkeypatch
):
    store = NotebookStore(paths)
    for name in ("Alpha", "Beta", "Gamma"):
        store.create(name)
    window = NotebookWindow(store, settings, paths)
    window.show()
    window.reload_library()
    qapp.processEvents()
    monkeypatch.setattr(
        "desktop_notes.ui.notebook_window.ask_confirmation", lambda *a, **k: True
    )
    for row in range(2):
        window.note_list.item(row).setSelected(True)
    window.delete_selected()
    qapp.processEvents()

    assert len(store.list_notes()) == 1
    assert len(list(paths.trash.glob("*.dnb"))) == 2
    assert window.status_label.text().startswith("Deleted 2")
    window.shutdown()
    window.deleteLater()


def test_append_selected_notes_to_group(qapp, paths, settings):
    store = NotebookStore(paths)
    store.create("Alpha")
    store.create("Beta")
    window = NotebookWindow(store, settings, paths)
    window.show()
    window.reload_library()
    qapp.processEvents()

    for row in range(2):
        window.note_list.item(row).setSelected(True)
    window._assign_to_group("Algorithms")
    qapp.processEvents()

    grouped = [summary for summary in store.list_notes() if summary.group == "Algorithms"]
    assert len(grouped) == 2
    assert "Algorithms" in window.section_names()
    assert window.note_list.count() == 0

    window._switch_group("Algorithms")
    qapp.processEvents()
    assert window.note_list.count() == 2
    assert window.current_section() == "Algorithms"
    window.shutdown()
    window.deleteLater()


def test_new_group_prompt_creates_and_switches(qapp, paths, settings, monkeypatch):
    store = NotebookStore(paths)
    store.ensure_welcome()
    window = NotebookWindow(store, settings, paths)
    window.show()
    window.reload_library()
    qapp.processEvents()
    monkeypatch.setattr(
        "desktop_notes.ui.notebook_window.ask_text", lambda *a, **k: "Ideas"
    )
    window._new_group()
    qapp.processEvents()

    assert window._group == "Ideas"
    assert window.current_section() == "Ideas"
    assert window.note_list.count() == 0

    window._switch_group("")
    qapp.processEvents()
    assert window.note_list.count() == 1
    window.shutdown()
    window.deleteLater()


def test_confirm_dialog_builds_themed_card(qapp):
    from desktop_notes.ui.dialogs import ConfirmDialog

    dialog = ConfirmDialog(
        None,
        title="Delete 2 notes",
        message="Delete the selected notes?",
        details=["Alpha", "Beta"],
        warning="Moved to the trash folder.",
        confirm_text="Delete",
    )
    dialog.show()
    qapp.processEvents()
    assert dialog.card.objectName() == "dialogCard"
    assert dialog.confirm_button.objectName() == "dangerButton"
    dialog.close()
    dialog.deleteLater()


def test_notebook_close_requests_quit(qapp, paths, settings):
    store = NotebookStore(paths)
    store.ensure_welcome()
    window = NotebookWindow(store, settings, paths)
    window.show()
    qapp.processEvents()
    quits: list[bool] = []
    window.quit_requested.connect(lambda: quits.append(True))

    window.close()
    qapp.processEvents()
    assert quits == [True]
    assert not window.isVisible()
    window.shutdown()
    window.deleteLater()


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


def test_note_list_uses_page_row_delegate(qapp, paths, settings):
    store = NotebookStore(paths)
    store.ensure_welcome()
    window = NotebookWindow(store, settings, paths)
    window.reload_library()
    window.show()
    QTest.qWait(80)
    assert isinstance(window.note_list.itemDelegate(), NoteItemDelegate)
    assert window.note_list.uniformItemSizes()
    assert window.note_list.spacing() == 0
    assert window.note_list.sizeHintForRow(0) == ROW_HEIGHT
    assert window.section_names() == [""]
    assert window.current_section() == ""
    assert window.search.objectName() == "searchBox"
    assert window.count_label.text() == "1 notes in library"
    window.shutdown()


def test_note_delegate_dims_thumbnails_in_dark_palette(qapp):
    delegate = NoteItemDelegate()
    image = QImage(240, 72, QImage.Format.Format_ARGB32)
    image.fill(QColor("#1B1A19"))
    thumbnail = QPixmap(58, 34)
    thumbnail.fill(QColor("#FFFFFF"))
    model = QStandardItemModel()
    item = QStandardItem("Planning\n2026-11-06 10:00")
    item.setIcon(QIcon(thumbnail))
    model.appendRow(item)

    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, 240, 72)
    option.palette.setColor(QPalette.ColorRole.Window, QColor("#1B1A19"))
    option.palette.setColor(QPalette.ColorRole.Text, QColor("#F3F2F1"))
    option.palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#C8C6C4"))
    option.palette.setColor(QPalette.ColorRole.Highlight, QColor("#C9A7F5"))
    painter = QPainter(image)
    delegate.paint(painter, option, model.index(0, 0))
    painter.end()

    pixel = image.pixelColor(200, 36)
    assert 150 < pixel.lightness() < 235


def test_empty_state_shows_accent_badge(qapp, paths, settings):
    store = NotebookStore(paths)
    window = NotebookWindow(store, settings, paths)
    window._show_empty()
    assert window.stack.currentIndex() == 1
    badge = window.empty_badge.pixmap()
    assert not badge.isNull()
    assert badge.width() >= 100
    assert window.empty_new_button.property("primary") is True
    window.shutdown()


def test_page_canvas_switches_to_dark_paper_and_light_ink(qapp):
    apply_theme(qapp, "light")
    document = Document(600, 400)
    document.add(
        Stroke(
            tool=Tool.TEXT,
            color=QColor("#111111"),
            width=3,
            points=[QPointF(40, 40)],
            text="Dark mode",
            font_size=48,
        )
    )
    controller = CanvasController(document)
    canvas = PageCanvas(controller)
    canvas.resize(canvas.size())
    image = QImage(canvas.size(), QImage.Format.Format_ARGB32)
    canvas.render(image)
    light_paper = image.pixelColor(canvas.width() // 2, canvas.height() - 50)
    assert light_paper.lightness() > 240

    apply_theme(qapp, "dark")
    canvas.refresh_theme()
    image = QImage(canvas.size(), QImage.Format.Format_ARGB32)
    canvas.render(image)
    dark_paper = image.pixelColor(canvas.width() // 2, canvas.height() - 50)
    assert dark_paper.lightness() < 70

    text_area = [
        image.pixelColor(x, y)
        for x in range(50, 220)
        for y in range(50, 90)
    ]
    assert any(color.lightness() > 150 for color in text_area), "text ink stayed dark"

    canvas.deleteLater()
    apply_theme(qapp, "light")


def test_background_notes_keep_original_ink_in_dark_mode(qapp):
    apply_theme(qapp, "dark")
    controller = CanvasController(Document(600, 400))
    canvas = PageCanvas(controller)
    background = QImage(600, 400, QImage.Format.Format_ARGB32)
    background.fill(QColor("#F3F2F1"))
    canvas.set_background(background)
    assert canvas._renderer is not None
    assert canvas._renderer.ink_mapper is None

    canvas.set_background(None)
    assert canvas._renderer is not None
    assert canvas._renderer.ink_mapper is not None

    canvas.deleteLater()
    apply_theme(qapp, "light")


def test_annotation_toolbar_tracks_tool_and_color_state(qapp, settings):
    controller = CanvasController(Document(800, 600))
    toolbar = ToolbarWindow(controller, settings)
    toolbar.show_toolbar()
    qapp.processEvents()
    panel = toolbar.panel

    controller.set_tool(Tool.RECT)
    assert panel._buttons[Tool.RECT].isChecked()
    assert sum(button.isChecked() for button in panel._buttons.values()) == 1
    assert not panel._buttons[Tool.PEN].isChecked()

    controller.set_tool(Tool.ERASER)
    assert panel._buttons[Tool.ERASER].isChecked()
    assert panel.eraser_button is not None
    assert not panel.eraser_button.stroke_mode
    controller.toggle_eraser_mode()
    assert panel.eraser_button.stroke_mode

    controller.set_color(QColor("#1E88E5"))
    assert "#1e88e5" in panel.color_button.styleSheet().lower()

    toolbar.hide()
    controller.set_tool(Tool.LASER)
    toolbar.show_toolbar()
    qapp.processEvents()
    assert panel._buttons[Tool.LASER].isChecked()
    assert sum(button.isChecked() for button in panel._buttons.values()) == 1

    toolbar.deleteLater()


def test_page_canvas_pen_shortcut_alias(qapp):
    controller = CanvasController(Document(800, 600))
    canvas = PageCanvas(controller)
    canvas.show()
    canvas.setFocus()
    qapp.processEvents()
    QTest.keyClick(canvas, Qt.Key.Key_H)
    assert controller.tool is Tool.HIGHLIGHTER
    QTest.keyClick(canvas, Qt.Key.Key_B)
    assert controller.tool is Tool.PEN
    QTest.keyClick(canvas, Qt.Key.Key_E)
    assert controller.tool is Tool.ERASER
    canvas.deleteLater()


def test_toolbar_order_parsing_and_serialization():
    assert parse_toolbar_order("") == list(DEFAULT_TOOLBAR_ORDER)
    assert parse_toolbar_order(None) == list(DEFAULT_TOOLBAR_ORDER)
    assert parse_toolbar_order("[]") == []
    custom = ["eraser", "pen", "hide"]
    assert parse_toolbar_order(serialize_toolbar_order(custom)) == custom
    assert parse_toolbar_order("pen,pen,unknown") == ["pen"]


def test_toolbar_panel_applies_custom_order_and_removal(qapp):
    controller = CanvasController(Document(800, 600))
    panel = ToolPanel(controller)
    panel.set_order(["eraser", "pen", "hide"])
    assert panel.order == ("eraser", "pen", "hide")
    assert not panel._buttons[Tool.ERASER].isHidden()
    assert not panel._buttons[Tool.PEN].isHidden()
    assert panel._buttons[Tool.HIGHLIGHTER].isHidden()
    assert not panel.hide_button.isHidden()
    assert panel.color_button.isHidden()

    panel.show()
    panel.resize(440, panel.heightForWidth(440))
    qapp.processEvents()
    assert (
        panel._buttons[Tool.ERASER].geometry().x()
        < panel._buttons[Tool.PEN].geometry().x()
    )

    panel.set_order([])
    assert panel.order == ()
    assert not panel._buttons[Tool.PEN].isHidden()
    assert panel._buttons[Tool.PEN].isChecked()
    assert all(
        widget.isHidden()
        for key, widget in panel._widgets.items()
        if key != "pen"
    )
    panel.deleteLater()


def test_hidden_active_tool_stays_visible_as_indicator(qapp):
    controller = CanvasController(Document(800, 600))
    panel = ToolPanel(controller)
    panel.set_order(["eraser", "hide"])
    controller.set_tool(Tool.ERASER)
    qapp.processEvents()
    assert not panel._buttons[Tool.ERASER].isHidden()
    assert panel._buttons[Tool.PEN].isHidden()

    controller.set_tool(Tool.LINE)
    qapp.processEvents()
    assert panel._buttons[Tool.PEN].isHidden()
    assert not panel._buttons[Tool.LINE].isHidden()
    assert panel._buttons[Tool.LINE].isChecked()
    assert sum(button.isChecked() for button in panel._buttons.values()) == 1

    controller.set_tool(Tool.ERASER)
    qapp.processEvents()
    assert panel._buttons[Tool.LINE].isHidden()
    assert panel._buttons[Tool.ERASER].isChecked()
    panel.deleteLater()


def test_toolbar_window_loads_and_reloads_custom_order(qapp, settings):
    controller = CanvasController(Document(800, 600))
    settings.set(ORDER_SETTING, serialize_toolbar_order(["eraser", "pen", "hide"]))
    toolbar = ToolbarWindow(controller, settings)
    assert toolbar.panel.order == ("eraser", "pen", "hide")

    settings.set(ORDER_SETTING, serialize_toolbar_order(["notebook", "redo"]))
    toolbar.reload_order()
    assert toolbar.panel.order == ("notebook", "redo")
    assert not toolbar.panel.notebook_button.isHidden()
    assert not toolbar.panel._buttons[Tool.PEN].isHidden()
    assert toolbar.panel._buttons[Tool.PEN].isChecked()
    assert "not in toolbar" in toolbar.panel._buttons[Tool.PEN].toolTip()
    assert toolbar.panel._buttons[Tool.LINE].isHidden()
    toolbar.deleteLater()


def test_settings_toolbar_components_move_and_persist(qapp, paths, settings):
    controller = CanvasController(Document(800, 600))
    dialog = SettingsDialog(settings, paths, hotkey_rebinder=lambda _specs: [])
    assert dialog.order_list.count() == len(DEFAULT_TOOLBAR_ORDER)
    assert dialog.available_list.count() == 0
    assert dialog.order_list.allow_reorder
    assert not dialog.available_list.allow_reorder
    assert dialog.available_list.dragEnabled()
    assert dialog.available_list.acceptDrops()

    pen_item = dialog.order_list.item(dialog.order_list.find_key("pen"))
    dialog._remove_from_sequence(pen_item)
    assert dialog.available_list.find_key("pen") >= 0
    assert "pen" not in dialog._toolbar_order()

    available_pen = dialog.available_list.item(dialog.available_list.find_key("pen"))
    dialog._add_to_sequence(available_pen)
    assert dialog._toolbar_order()[-1] == "pen"
    dialog._move_key("pen", dialog.order_list, 0)
    assert dialog._toolbar_order()[0] == "pen"

    dialog._store_order()
    settings.sync()
    toolbar = ToolbarWindow(controller, settings)
    assert toolbar.panel.order == tuple(dialog._toolbar_order())

    highlighter = dialog.order_list.item(dialog.order_list.find_key("highlighter"))
    dialog._remove_from_sequence(highlighter)
    dialog._store_order()
    settings.sync()
    toolbar.reload_order()
    assert toolbar.panel.order == tuple(dialog._toolbar_order())
    assert toolbar.panel._buttons[Tool.HIGHLIGHTER].isHidden()

    dialog.order_list.clear()
    dialog._store_order()
    settings.sync()
    toolbar.reload_order()
    assert toolbar.panel.order == ()
    assert parse_toolbar_order(str(settings.get(ORDER_SETTING, ""))) == []

    dialog._reset_order()
    assert dialog._toolbar_order() == list(DEFAULT_TOOLBAR_ORDER)
    assert dialog.available_list.count() == 0
    dialog.deleteLater()
    toolbar.deleteLater()
