"""Notebook mode: note library, page editor and autosave."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, QUrl, Signal, qVersion
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QIcon,
    QKeySequence,
    QPainter,
    QPalette,
    QPixmap,
    QResizeEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from desktop_notes.core.controller import CanvasController
from desktop_notes.core.model import Document
from desktop_notes.core.note import Note
from desktop_notes.core.serializer import DocumentError
from desktop_notes.core.tools import Tool
from desktop_notes.i18n import tr
from desktop_notes.services.exporter import render_document, save_pdf, save_png
from desktop_notes.services.notebook_store import (
    PAPER_COLOR,
    NotebookStore,
    NoteSummary,
    note_thumbnail,
)
from desktop_notes.services.paths import AppPaths
from desktop_notes.services.settings import AppSettings
from desktop_notes.ui.help_dialog import HelpDialog
from desktop_notes.ui.icons import app_icon, icon, pixmap
from desktop_notes.ui.note_delegate import ROW_HEIGHT, NoteItemDelegate
from desktop_notes.ui.page_canvas import EditorToolbar, PageCanvas
from desktop_notes.ui.pickers import TextDialog
from desktop_notes.ui.theme import icon_color
from desktop_notes.version import __version__

logger = logging.getLogger("desktop_notes.notebook")

AUTOSAVE_MS = 1200
WIDTH_KEYS = ("pen", "highlighter", "eraser", "shape", "text", "laser")


class NotebookWindow(QMainWindow):
    annotate_requested = Signal()
    settings_requested = Signal()
    message = Signal(str)
    activated = Signal()
    eraser_mode_changed = Signal(str)
    quit_requested = Signal()

    def __init__(
        self,
        store: NotebookStore,
        settings: AppSettings,
        paths: AppPaths,
    ) -> None:
        super().__init__()
        self.store = store
        self.settings = settings
        self.paths = paths
        self._note: Note | None = None
        self._controller: CanvasController | None = None
        self._dirty = False
        self._loading = False
        self._summaries: dict[str, NoteSummary] = {}
        self._fit_to_window = True
        self._maximized = False
        self._was_minimized = False
        self._help_dialog: HelpDialog | None = None
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.setInterval(80)
        self._fit_timer.timeout.connect(self._fit_page_if_needed)

        self.setWindowTitle("Desktop Notes")
        self.setWindowIcon(app_icon())
        self._build_ui()
        self._build_menu()
        self._restore_ui_state()
        self._maximized = bool(self.windowState() & Qt.WindowState.WindowMaximized)
        self._escape_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._escape_shortcut.activated.connect(self.hide_window)

        self._dummy = self._make_controller(Document(1920, 1080))
        self.canvas = PageCanvas(self._dummy)
        self.canvas.zoom_requested.connect(self._zoom_by_factor)
        self.canvas.escape_requested.connect(self.hide_window)
        self.scroll.setWidget(self.canvas)
        self._controller = self._dummy
        self._build_editor_toolbar(self._dummy)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(AUTOSAVE_MS)
        self._save_timer.timeout.connect(self._save_current)
        self._show_empty()

    # ------------------------------------------------------------------ UI build
    def _build_ui(self) -> None:
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)
        self.setCentralWidget(self.splitter)

        library = QWidget(self)
        library.setObjectName("libraryPane")
        library.setMinimumWidth(238)
        library.setMaximumWidth(350)
        lib_layout = QVBoxLayout(library)
        lib_layout.setContentsMargins(12, 10, 12, 10)
        lib_layout.setSpacing(8)

        section_strip = QFrame(library)
        section_strip.setObjectName("sectionStrip")
        section_layout = QHBoxLayout(section_strip)
        section_layout.setContentsMargins(0, 2, 0, 0)
        section_layout.setSpacing(8)
        self.section_tab = QLabel(tr("Notes"), section_strip)
        self.section_tab.setObjectName("sectionTab")
        section_layout.addWidget(self.section_tab, 0, Qt.AlignmentFlag.AlignBottom)
        section_layout.addStretch(1)
        self.count_label = QLabel("", section_strip)
        self.count_label.setObjectName("noteCount")
        section_layout.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignBottom)
        lib_layout.addWidget(section_strip)

        self.search = QLineEdit(library)
        self.search.setObjectName("searchBox")
        self.search.setPlaceholderText(tr("Search notes"))
        self.search.setClearButtonEnabled(True)
        self.search_action = self.search.addAction(
            icon("search", icon_color(), 16), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._filter_library)
        lib_layout.addWidget(self.search)

        self.note_list = QListWidget(library)
        self.note_list.setObjectName("noteList")
        self.note_list.setIconSize(QSize(58, 34))
        self.note_list.setSpacing(0)
        self.note_list.setUniformItemSizes(True)
        self.note_list.setMouseTracking(True)
        self.note_list.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.note_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.note_list.setItemDelegate(NoteItemDelegate(self.note_list))
        self.note_list.currentItemChanged.connect(self._on_item_changed)
        self.note_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.note_list.customContextMenuRequested.connect(self._list_menu)
        lib_layout.addWidget(self.note_list, 1)

        actions = QHBoxLayout()
        actions.setSpacing(4)
        self.new_button = QPushButton(icon("plus", icon_color(), 16), tr("New Note"), library)
        self.new_button.setObjectName("addPageButton")
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.clicked.connect(self.new_note)
        actions.addWidget(self.new_button, 1)
        self.delete_button = QPushButton(library)
        self.delete_button.setObjectName("deletePageButton")
        self.delete_button.setIcon(icon("trash", icon_color(), 17))
        self.delete_button.setToolTip(tr("Delete note"))
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.setFixedSize(34, 34)
        self.delete_button.clicked.connect(self.delete_current)
        actions.addWidget(self.delete_button)
        lib_layout.addLayout(actions)

        self.splitter.addWidget(library)

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self._build_editor_page())
        self.stack.addWidget(self._build_empty_page())
        self.splitter.addWidget(self.stack)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([270, 900])

        self.statusBar().setSizeGripEnabled(False)
        self.status_label = QLabel(tr("Ready"), self)
        self.statusBar().addPermanentWidget(self.status_label)

    def _build_editor_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.toolbar_host = QVBoxLayout()
        self.toolbar_host.setContentsMargins(0, 0, 0, 0)
        self.toolbar_host.setSpacing(0)
        layout.addLayout(self.toolbar_host)

        title_row = QWidget(page)
        title_row.setObjectName("titleHeader")
        title_layout = QHBoxLayout(title_row)
        title_layout.setContentsMargins(22, 12, 18, 10)
        title_layout.setSpacing(10)

        title_column = QVBoxLayout()
        title_column.setContentsMargins(0, 0, 0, 0)
        title_column.setSpacing(2)
        self.title_edit = QLineEdit(title_row)
        self.title_edit.setObjectName("noteTitle")
        self.title_edit.setPlaceholderText(tr("Note title"))
        self.title_edit.textEdited.connect(self._on_title_edited)
        title_column.addWidget(self.title_edit)
        self.modified_label = QLabel("", title_row)
        self.modified_label.setObjectName("pageDate")
        title_column.addWidget(self.modified_label)
        title_layout.addLayout(title_column, 1)

        self.annotate_button = QPushButton(
            icon("screen", self._accent_text_color(), 17),
            tr("Annotate"),
            title_row,
        )
        self.annotate_button.setObjectName("annotateButton")
        self.annotate_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.annotate_button.setToolTip(tr("Annotate desktop"))
        self.annotate_button.clicked.connect(lambda: self.annotate_requested.emit())
        title_layout.addWidget(self.annotate_button)

        self.settings_button = QToolButton(title_row)
        self.settings_button.setObjectName("settingsButton")
        self.settings_button.setIcon(icon("settings", icon_color(), 18))
        self.settings_button.setIconSize(QSize(18, 18))
        self.settings_button.setFixedSize(32, 32)
        self.settings_button.setToolTip(tr("Settings"))
        self.settings_button.setAutoRaise(True)
        self.settings_button.clicked.connect(lambda: self.settings_requested.emit())
        title_layout.addWidget(self.settings_button)
        layout.addWidget(title_row)

        self.scroll = QScrollArea(page)
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.viewport().setAutoFillBackground(True)
        layout.addWidget(self.scroll, 1)
        return page

    def _build_empty_page(self) -> QWidget:
        page = QWidget(self)
        page.setObjectName("emptyPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(10)
        layout.addStretch(1)

        self.empty_badge = QLabel(page)
        self.empty_badge.setPixmap(self._empty_badge())
        self.empty_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_badge)
        layout.addSpacing(6)

        self.empty_title = QLabel(tr("No notes yet"), page)
        self.empty_title.setObjectName("emptyTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_title)

        hint = QLabel(tr("Create a note to start writing or drawing."), page)
        hint.setObjectName("emptyHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        button = QPushButton(icon("plus", icon_color(), 16), tr("New Note"), page)
        button.setProperty("primary", True)
        button.setFixedWidth(150)
        button.clicked.connect(self.new_note)
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.empty_new_button = button
        layout.addStretch(2)
        return page

    def _build_editor_toolbar(self, controller: CanvasController) -> None:
        self.editor_toolbar = EditorToolbar(controller, self)
        self.editor_toolbar.export_requested.connect(self._export_note)
        self.editor_toolbar.zoom_in_requested.connect(lambda: self._zoom_by_factor(1.15))
        self.editor_toolbar.zoom_out_requested.connect(lambda: self._zoom_by_factor(1 / 1.15))
        self.editor_toolbar.fit_requested.connect(self._fit_page)
        self.editor_toolbar.grid_toggled.connect(self._set_grid)
        self.toolbar_host.addWidget(self.editor_toolbar)
        self.editor_toolbar.set_zoom_label(self.canvas.zoom if hasattr(self, "canvas") else 1.0)
        self._set_grid(self.settings.get_bool("editor/dot_grid", True))

    def refresh_icons(self) -> None:
        tone = icon_color()
        accent = self.palette().color(QPalette.ColorRole.Highlight).name()
        accent_text = self._accent_text_color()
        self.search_action.setIcon(icon("search", tone, 16))
        self.new_button.setIcon(icon("plus", accent, 16))
        self.delete_button.setIcon(icon("trash", tone, 17))
        self.annotate_button.setIcon(icon("screen", accent_text, 17))
        self.settings_button.setIcon(icon("settings", tone, 18))
        self.empty_new_button.setIcon(icon("plus", accent_text, 16))
        self.empty_badge.setPixmap(self._empty_badge())
        self.note_list.viewport().update()
        self.editor_toolbar.refresh_icons()
        if hasattr(self, "canvas"):
            self.canvas.refresh_theme()

    def _accent_text_color(self) -> str:
        return self.palette().color(QPalette.ColorRole.HighlightedText).name()

    def _empty_badge(self) -> QPixmap:
        dpr = self.devicePixelRatioF()
        size = 108
        badge = QPixmap(int(size * dpr), int(size * dpr))
        badge.setDevicePixelRatio(dpr)
        badge.fill(Qt.GlobalColor.transparent)
        painter = QPainter(badge)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        accent = self.palette().color(QPalette.ColorRole.Highlight)
        soft = QColor(accent)
        soft.setAlpha(34)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(soft)
        painter.drawEllipse(QRectF(0, 0, size, size))
        glyph_size = 50
        glyph = pixmap("notebook", accent, glyph_size, dpr)
        painter.drawPixmap(
            (size - glyph_size) // 2,
            (size - glyph_size) // 2,
            glyph,
        )
        painter.end()
        return badge

    @staticmethod
    def _format_note_date(value: datetime) -> str:
        return value.strftime("%Y-%m-%d %H:%M")

    # ------------------------------------------------------------------ menu
    def _build_menu(self) -> None:
        self.file_menu = self.menuBar().addMenu(tr("File"))
        self.new_action = QAction(tr("New Note"), self)
        self.new_action.setShortcut(QKeySequence.StandardKey.New)
        self.new_action.triggered.connect(self.new_note)
        self.file_menu.addAction(self.new_action)

        self.export_png_action = QAction(tr("Export PNG"), self)
        self.export_png_action.triggered.connect(lambda: self._export_note("png"))
        self.file_menu.addAction(self.export_png_action)
        self.export_pdf_action = QAction(tr("Export PDF"), self)
        self.export_pdf_action.triggered.connect(lambda: self._export_note("pdf"))
        self.file_menu.addAction(self.export_pdf_action)
        self.file_menu.addSeparator()

        annotate_action = QAction(tr("Annotation mode"), self)
        annotate_action.triggered.connect(lambda: self.annotate_requested.emit())
        self.file_menu.addAction(annotate_action)
        settings_action = QAction(tr("Settings"), self)
        settings_action.triggered.connect(lambda: self.settings_requested.emit())
        self.file_menu.addAction(settings_action)
        self.file_menu.addSeparator()

        close_action = QAction(tr("Close window"), self)
        close_action.setShortcut(QKeySequence("Ctrl+W"))
        close_action.triggered.connect(self.close)
        self.file_menu.addAction(close_action)
        quit_action = QAction(tr("Quit"), self)
        quit_action.triggered.connect(lambda: QApplication.instance().quit())
        self.file_menu.addAction(quit_action)

        self.edit_menu = self.menuBar().addMenu(tr("Edit"))
        self.undo_action = QAction(tr("Undo"), self)
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        self.undo_action.triggered.connect(self._undo)
        self.edit_menu.addAction(self.undo_action)
        self.redo_action = QAction(tr("Redo"), self)
        self.redo_action.setShortcuts([QKeySequence.StandardKey.Redo, QKeySequence("Ctrl+Y")])
        self.redo_action.triggered.connect(self._redo)
        self.edit_menu.addAction(self.redo_action)
        self.edit_menu.addSeparator()
        self.clear_action = QAction(tr("Clear"), self)
        self.clear_action.triggered.connect(self._clear_canvas)
        self.edit_menu.addAction(self.clear_action)
        self.delete_action = QAction(tr("Delete note"), self)
        self.delete_action.triggered.connect(self.delete_current)
        self.edit_menu.addAction(self.delete_action)
        self.edit_menu.addSeparator()
        search_action = QAction(tr("Search notes"), self)
        search_action.setShortcut(QKeySequence.StandardKey.Find)
        search_action.triggered.connect(self._focus_search)
        self.edit_menu.addAction(search_action)

        self.view_menu = self.menuBar().addMenu(tr("View"))
        zoom_in = QAction(tr("Zoom in"), self)
        zoom_in.setShortcuts([QKeySequence("Ctrl+="), QKeySequence("Ctrl++")])
        zoom_in.triggered.connect(lambda: self._zoom_by_factor(1.15))
        self.view_menu.addAction(zoom_in)
        zoom_out = QAction(tr("Zoom out"), self)
        zoom_out.setShortcut(QKeySequence("Ctrl+-"))
        zoom_out.triggered.connect(lambda: self._zoom_by_factor(1 / 1.15))
        self.view_menu.addAction(zoom_out)
        fit = QAction(tr("Fit"), self)
        fit.setShortcut(QKeySequence("Ctrl+0"))
        fit.triggered.connect(self._fit_page)
        self.view_menu.addAction(fit)
        self.view_menu.addSeparator()
        self.grid_action = QAction(tr("Show grid"), self)
        self.grid_action.setCheckable(True)
        self.grid_action.setChecked(self.settings.get_bool("editor/dot_grid", True))
        self.grid_action.toggled.connect(self._set_grid)
        self.view_menu.addAction(self.grid_action)

        self.help_menu = self.menuBar().addMenu(tr("Help"))
        self.quick_help_action = QAction(tr("Quick help"), self)
        self.quick_help_action.setShortcut(QKeySequence("F1"))
        self.quick_help_action.triggered.connect(self._show_help)
        self.help_menu.addAction(self.quick_help_action)
        self.help_menu.addSeparator()
        about = QAction(tr("About Desktop Notes"), self)
        about.triggered.connect(self._show_about)
        self.help_menu.addAction(about)
        data_folder = QAction(tr("Open data folder"), self)
        data_folder.triggered.connect(self._open_data_folder)
        self.help_menu.addAction(data_folder)
        about_qt = QAction("About Qt", self)
        about_qt.triggered.connect(lambda: QMessageBox.aboutQt(self))
        self.help_menu.addAction(about_qt)

        self._update_actions()

    # ------------------------------------------------------------------ geometry
    def _restore_ui_state(self) -> None:
        geometry = self.settings.geometry("notebook/geometry")
        if not geometry.isEmpty():
            self.restoreGeometry(geometry)
        else:
            self.resize(1180, 760)
            screen = QApplication.primaryScreen()
            if screen is not None:
                area = screen.availableGeometry()
                self.move(
                    area.center().x() - self.width() // 2,
                    area.center().y() - self.height() // 2,
                )
        splitter_state = self.settings.geometry("notebook/splitter")
        if not splitter_state.isEmpty():
            self.splitter.restoreState(splitter_state)

    def _save_ui_state(self) -> None:
        self.settings.set_geometry("notebook/geometry", self.saveGeometry())
        self.settings.set_geometry("notebook/splitter", self.splitter.saveState())
        self.settings.set("notebook/last_id", self._note.id if self._note else "")
        self.settings.sync()

    # ------------------------------------------------------------------ library
    def reload_library(self, select_id: str | None = None) -> None:
        self._loading = True
        self.note_list.clear()
        self._summaries.clear()
        notes = self.store.list_notes()
        for summary in notes:
            self._summaries[summary.id] = summary
            item = QListWidgetItem(self.note_list)
            self._apply_item(item, summary)
            item.setData(Qt.ItemDataRole.UserRole, summary.id)
        self.count_label.setText(f"{len(notes)} {tr('notes in library')}")
        self._loading = False

        target = select_id
        if target is None:
            target = self._note.id if self._note else str(self.settings.get("notebook/last_id") or "")
        item = self._find_item(target) if target else None
        if item is None and self.note_list.count() > 0:
            item = self.note_list.item(0)
        if item is not None:
            self.note_list.setCurrentItem(item)
        else:
            self._show_empty()
        self._filter_library(self.search.text())

    def _apply_item(self, item: QListWidgetItem, summary: NoteSummary) -> None:
        item.setText(self._item_text(summary.title, summary.modified))
        item.setSizeHint(QSize(0, ROW_HEIGHT))
        if summary.thumbnail is not None and not summary.thumbnail.isNull():
            item.setIcon(QIcon(QPixmap.fromImage(summary.thumbnail)))
        tooltip = summary.title
        if summary.error:
            tooltip = f"{summary.title}\n{summary.error}"
        item.setToolTip(tooltip)

    @staticmethod
    def _item_text(title: str, modified: datetime) -> str:
        return f"{title}\n{modified.strftime('%Y-%m-%d %H:%M')}"

    def _find_item(self, note_id: str) -> QListWidgetItem | None:
        for row in range(self.note_list.count()):
            item = self.note_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == note_id:
                return item
        return None

    def _filter_library(self, text: str) -> None:
        query = text.strip().casefold()
        for row in range(self.note_list.count()):
            item = self.note_list.item(row)
            note_id = item.data(Qt.ItemDataRole.UserRole)
            summary = self._summaries.get(note_id)
            title = summary.title if summary else item.text()
            item.setHidden(bool(query) and query not in title.casefold())

    def _focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def _list_menu(self, pos: object) -> None:
        item = self.note_list.itemAt(pos)
        if item is None:
            return
        self.note_list.setCurrentItem(item)
        note_id = item.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        open_action = menu.addAction(tr("Open note"))
        open_action.triggered.connect(lambda: self.open_note(str(note_id)))
        copy_action = menu.addAction(tr("Copy to clipboard"))
        copy_action.triggered.connect(self.copy_current_note)
        menu.addSeparator()
        delete_action = menu.addAction(tr("Delete note"))
        delete_action.triggered.connect(self.delete_current)
        menu.exec_(self.note_list.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ notes
    def _on_item_changed(self, current: QListWidgetItem | None, _previous: object) -> None:
        if self._loading or current is None:
            return
        note_id = str(current.data(Qt.ItemDataRole.UserRole) or "")
        if note_id:
            self.open_note(note_id)

    def open_note(self, note_id: str) -> None:
        if self._note is not None and self._note.id == note_id:
            return
        self._flush_save()
        try:
            note = self.store.load(note_id)
        except DocumentError as exc:
            logger.warning("Could not open note %s: %s", note_id, exc)
            QMessageBox.warning(self, tr("Failed to open note"), str(exc))
            self.status_label.setText(tr("Failed to open note"))
            return
        self._adopt_note(note)
        self.stack.setCurrentIndex(0)
        self._update_actions()
        QTimer.singleShot(0, self._fit_page)

    def _adopt_note(self, note: Note) -> None:
        self._note = note
        self._dirty = False
        self._fit_to_window = True
        if self._controller is not None and self._controller is not self._dummy:
            self._controller.deleteLater()
        controller = self._make_controller(note.document)
        self._controller = controller
        self.canvas.set_controller(controller)
        self.canvas.set_background(note.background)
        self.editor_toolbar.set_controller(controller)
        self.title_edit.setText(note.title)
        self.modified_label.setText(self._format_note_date(note.modified))
        self.setWindowTitle(f"{note.title} - Desktop Notes")
        self.settings.set("notebook/last_id", note.id)
        self.status_label.setText(tr("All changes saved"))
        self._sync_undo_actions()
        self.canvas.setFocus()
        if note.document.is_empty():
            self.status_label.setText(tr("This note is empty."))
        self._update_actions()

    def new_note(self) -> None:
        self._flush_save()
        note = self.store.create(tr("Untitled note"))
        self._note = None
        self._dirty = False
        self.reload_library(select_id=note.id)
        self.title_edit.setFocus()
        self.title_edit.selectAll()

    def delete_current(self) -> None:
        note = self._note
        if note is None:
            return
        answer = QMessageBox.question(
            self,
            tr("Delete note"),
            f"{tr('Delete this note?')}\n\n{tr('This cannot be undone.')}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._save_timer.stop()
        self._dirty = False
        self.store.delete(note)
        self._note = None
        self._show_empty()
        self.reload_library()
        self.status_label.setText(tr("Note moved to trash."))

    def _show_empty(self) -> None:
        self.stack.setCurrentIndex(1)
        self.title_edit.clear()
        self.modified_label.clear()
        self.setWindowTitle("Desktop Notes")
        self._note = None
        self._dirty = False
        self.settings.set("notebook/last_id", "")
        if self._controller is not self._dummy and self._controller is not None:
            old = self._controller
            self.canvas.set_controller(self._dummy)
            self.canvas.set_background(None)
            self.editor_toolbar.set_controller(self._dummy)
            self._controller = self._dummy
            old.deleteLater()
        self._update_actions()
        self.status_label.setText(tr("Ready"))

    # ------------------------------------------------------------------ save
    def _make_controller(self, document: Document) -> CanvasController:
        color = QColor(str(self.settings.get("tool/color", "#E53935")))
        if not color.isValid():
            color = QColor("#E53935")
        widths = {
            key: self.settings.get_int(f"tool/{key}_width", 3)
            for key in WIDTH_KEYS
        }
        try:
            tool = Tool(str(self.settings.get("tool/last_tool", "pen")))
        except ValueError:
            tool = Tool.PEN
        if tool is Tool.LASER:
            tool = Tool.PEN
        eraser_mode = str(self.settings.get("tool/eraser_mode", "pixel"))
        controller = CanvasController(
            document,
            color=color,
            widths=widths,
            tool=tool,
            eraser_mode=eraser_mode,
        )
        controller.modified.connect(self._mark_dirty)
        controller.text_requested.connect(self._insert_text)
        controller.tool_changed.connect(self._persist_tool_state)
        controller.color_changed.connect(self._persist_tool_state)
        controller.width_changed.connect(lambda _width: self._persist_tool_state())
        controller.eraser_mode_changed.connect(self._on_eraser_mode_changed)
        controller.undo_stack.canUndoChanged.connect(lambda _ok: self._sync_undo_actions())
        controller.undo_stack.canRedoChanged.connect(lambda _ok: self._sync_undo_actions())
        return controller

    def _persist_tool_state(self, *_args: object) -> None:
        controller = self._controller
        if controller is None:
            return
        try:
            self.settings.set("tool/color", controller.color.name())
            self.settings.set("tool/last_tool", controller.tool.value)
            self.settings.set("tool/eraser_mode", controller.eraser_mode)
            widths = controller.widths
        except RuntimeError:
            return
        for key, value in widths.items():
            self.settings.set(f"tool/{key}_width", value)

    def _on_eraser_mode_changed(self, mode: str) -> None:
        self.settings.set("tool/eraser_mode", mode)
        sender = self.sender()
        for controller in (self._dummy, self._controller):
            if controller is not None and controller is not sender:
                controller.set_eraser_mode(mode)
        self.eraser_mode_changed.emit(mode)

    def set_eraser_mode(self, mode: str) -> None:
        for controller in (self._dummy, self._controller):
            if controller is not None:
                controller.set_eraser_mode(mode)

    def _mark_dirty(self) -> None:
        if self._note is None:
            return
        self._dirty = True
        self.status_label.setText(tr("Saving..."))
        self._save_timer.start()

    def _on_title_edited(self, text: str) -> None:
        if self._note is None:
            return
        self._note.title = text
        self.setWindowTitle(f"{text or tr('Untitled note')} - Desktop Notes")
        item = self._find_item(self._note.id)
        if item is not None:
            modified = self._note.modified
            item.setText(self._item_text(text or tr("Untitled note"), modified))
        self._mark_dirty()

    def _save_current(self) -> None:
        self._save_timer.stop()
        note = self._note
        if note is None or not self._dirty:
            return
        note.title = self.title_edit.text().strip() or tr("Untitled note")
        if not self.title_edit.text().strip():
            self.title_edit.setText(note.title)
        self.modified_label.setText(self._format_note_date(note.modified))
        self.setWindowTitle(f"{note.title} - Desktop Notes")
        try:
            thumbnail = note_thumbnail(note)
            self.store.save(note, thumbnail)
            note.thumbnail = thumbnail
            self.modified_label.setText(self._format_note_date(note.modified))
            self._dirty = False
            self.status_label.setText(tr("All changes saved"))
            item = self._find_item(note.id)
            if item is not None:
                item.setText(self._item_text(note.title, note.modified))
                item.setIcon(QIcon(QPixmap.fromImage(thumbnail)))
            self._persist_tool_state()
        except Exception as exc:
            logger.exception("Could not save note")
            self.status_label.setText(tr("Could not save note"))
            self.message.emit(f"{tr('Could not save note')}: {exc}")

    def _flush_save(self) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
        if self._dirty:
            self._save_current()

    def flush(self) -> None:
        """Persist pending edits before the data folder is copied elsewhere."""
        self._flush_save()

    # ------------------------------------------------------------------ editor actions
    def _insert_text(self, point: object) -> None:
        if self._controller is None or self._note is None:
            return
        dialog = TextDialog(self, color=self._controller.color)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._controller.add_text(point, dialog.text())  # type: ignore[arg-type]
        dialog.deleteLater()
        self.canvas.setFocus()

    def _undo(self) -> None:
        if self._controller is not None:
            self._controller.undo()

    def _redo(self) -> None:
        if self._controller is not None:
            self._controller.redo()

    def _clear_canvas(self) -> None:
        if self._controller is not None and self._note is not None:
            self._controller.clear()

    def _sync_undo_actions(self) -> None:
        controller = self._controller
        has_note = self._note is not None
        try:
            can_undo = bool(controller and controller.undo_stack.canUndo())
            can_redo = bool(controller and controller.undo_stack.canRedo())
        except RuntimeError:
            return
        self.undo_action.setEnabled(has_note and can_undo)
        self.redo_action.setEnabled(has_note and can_redo)

    def _update_actions(self) -> None:
        has_note = self._note is not None
        for action in (
            self.export_png_action,
            self.export_pdf_action,
            self.delete_action,
            self.clear_action,
        ):
            action.setEnabled(has_note)
        self.delete_button.setEnabled(has_note)
        self._sync_undo_actions()

    # ------------------------------------------------------------------ zoom & grid
    def _zoom_by_factor(self, factor: float) -> None:
        if self._note is None:
            return
        self._fit_to_window = False
        canvas = self.canvas
        hbar = self.scroll.horizontalScrollBar()
        vbar = self.scroll.verticalScrollBar()
        h_ratio = (hbar.value() + self.scroll.viewport().width() / 2) / max(1, canvas.width())
        v_ratio = (vbar.value() + self.scroll.viewport().height() / 2) / max(1, canvas.height())
        zoom = canvas.set_zoom(canvas.zoom * factor)
        self.editor_toolbar.set_zoom_label(zoom)
        self.settings.set("editor/zoom", zoom)

        def restore() -> None:
            hbar.setValue(int(h_ratio * canvas.width() - self.scroll.viewport().width() / 2))
            vbar.setValue(int(v_ratio * canvas.height() - self.scroll.viewport().height() / 2))

        QTimer.singleShot(0, restore)

    def _fit_page_if_needed(self) -> None:
        if self._fit_to_window and self._note is not None and self.isVisible():
            self._fit_page()

    def _fit_page(self) -> None:
        if self._note is None:
            return
        self._fit_to_window = True
        size = self.scroll.viewport().size()
        if size.width() <= 80 or size.height() <= 80:
            return
        zoom = self.canvas.zoom_to_fit(size)
        self.editor_toolbar.set_zoom_label(zoom)
        self.settings.set("editor/zoom", zoom)
        self.scroll.horizontalScrollBar().setValue(0)
        self.scroll.verticalScrollBar().setValue(0)

    def _set_grid(self, checked: bool) -> None:
        if hasattr(self, "canvas"):
            self.canvas.set_dot_grid(checked)
        self.settings.set("editor/dot_grid", checked)
        if hasattr(self, "grid_action") and self.grid_action.isChecked() != checked:
            self.grid_action.blockSignals(True)
            self.grid_action.setChecked(checked)
            self.grid_action.blockSignals(False)
        if hasattr(self, "editor_toolbar"):
            self.editor_toolbar.set_grid_checked(checked)

    # ------------------------------------------------------------------ export
    def copy_current_note(self) -> None:
        note = self._note
        if note is None:
            self.status_label.setText(tr("No note selected"))
            return
        rect = QRectF(0, 0, note.page_width, note.page_height)
        has_background = note.background is not None and not note.background.isNull()
        paper = None if has_background else PAPER_COLOR
        try:
            image = render_document(
                note.document,
                rect,
                scale=2.0,
                paper=paper,
                background=note.background,
            )
            clipboard = QApplication.clipboard()
            if clipboard is None:
                return
            clipboard.setPixmap(QPixmap.fromImage(image))
            self.status_label.setText(tr("Copied to clipboard"))
        except Exception:
            logger.exception("Could not copy note to clipboard")
            self.status_label.setText(tr("Export failed"))

    def _export_note(self, fmt: str) -> None:
        note = self._note
        if note is None:
            return
        suffix = "pdf" if fmt == "pdf" else "png"
        title = re.sub(r'[\\/:*?"<>|]+', "_", note.title).strip() or "note"
        folder = Path(self.settings.last_export_dir()) if self.settings.last_export_dir() else Path.home()
        if not folder.is_dir():
            folder = Path.home()
        default = folder / f"{title}.{suffix}"
        filters = "PNG (*.png)" if suffix == "png" else "PDF (*.pdf)"
        filename, _selected = QFileDialog.getSaveFileName(
            self, tr("Export PNG") if suffix == "png" else tr("Export PDF"), str(default), filters
        )
        if not filename:
            return
        target = Path(filename)
        if target.suffix.lower() != f".{suffix}":
            target = target.with_suffix(f".{suffix}")
        rect = QRectF(0, 0, note.page_width, note.page_height)
        has_background = note.background is not None and not note.background.isNull()
        paper = None if has_background else PAPER_COLOR
        try:
            if suffix == "pdf":
                save_pdf(
                    target,
                    note.document,
                    rect,
                    scale=2.0,
                    paper=paper,
                    background=note.background,
                )
            else:
                save_png(
                    target,
                    note.document,
                    rect,
                    scale=2.0,
                    paper=paper,
                    background=note.background,
                )
            self.settings.set_last_export_dir(str(target.parent))
            self.status_label.setText(tr("Saved"))
        except Exception as exc:
            logger.exception("Note export failed")
            self.status_label.setText(tr("Export failed"))
            self.message.emit(f"{tr('Export failed')}: {exc}")

    # ------------------------------------------------------------------ window
    def show_window(self, select_id: str | None = None) -> None:
        self.reload_library(select_id=select_id)
        if self._maximized:
            self.showMaximized()
        else:
            self.showNormal()
            self._clamp_to_screen()
        self.raise_()
        self.activateWindow()
        if self._note is not None:
            self.canvas.setFocus()
            if self._fit_to_window:
                self._fit_timer.start()

    def hide_window(self) -> None:
        self._maximized = self.isMaximized()
        self._flush_save()
        self._save_ui_state()
        self.hide()

    def minimize_window(self) -> None:
        """Keep the taskbar button while annotation overlays are active."""
        self._flush_save()
        if self.isMinimized():
            return
        if self.isVisible():
            self._maximized = self.isMaximized()
        self._save_ui_state()
        self.showMinimized()
        self._was_minimized = True

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            if self.isActiveWindow():
                self.activated.emit()
            return
        if event.type() != QEvent.Type.WindowStateChange:
            return
        minimized = self.isMinimized()
        if self._was_minimized and not minimized:
            self.activated.emit()
        self._was_minimized = minimized

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._fit_to_window and self._note is not None:
            self._fit_timer.start()

    def _clamp_to_screen(self) -> None:
        """Keep the restored window inside the current work area.

        Saved geometry can be taller than the screen once the taskbar, a
        different monitor or a changed DPI scale is taken into account; the
        note page would then be cut off at the bottom.
        """
        if self.isMaximized() or self.isFullScreen():
            return
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        border_w = max(0, frame.width() - self.width())
        border_h = max(0, frame.height() - self.height())
        max_w = max(320, available.width() - border_w)
        max_h = max(240, available.height() - border_h)
        if self.width() > max_w or self.height() > max_h:
            self.resize(min(self.width(), max_w), min(self.height(), max_h))
            frame = self.frameGeometry()
        x = min(max(frame.left(), available.left()), available.right() - frame.width() + 1)
        y = min(max(frame.top(), available.top()), available.bottom() - frame.height() + 1)
        if (x, y) != (frame.left(), frame.top()):
            self.move(x, y)

    def closeEvent(self, event: object) -> None:
        self._flush_save()
        self.quit_requested.emit()
        event.accept()

    def shutdown(self) -> None:
        self._flush_save()
        self._save_ui_state()
        self.settings.sync()

    def _show_help(self) -> None:
        if self._help_dialog is None:
            self._help_dialog = HelpDialog(self.settings, self)
        self._help_dialog.show()
        self._help_dialog.raise_()
        self._help_dialog.activateWindow()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            tr("About Desktop Notes"),
            f"<h3>Desktop Notes {__version__}</h3>"
            f"<p>{tr('A free dual-mode desktop annotation and notebook app.')}</p>"
            f"<p>{tr('Built with Python and Qt. No telemetry, no account, no ads.')}</p>"
            f"<p>{tr('Free to use. Source code is proprietary.')}</p>"
            f"<p>Qt {qVersion()}</p>",
        )

    def _open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.paths.root)))
