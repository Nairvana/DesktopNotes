"""Notebook mode: note library, page editor and autosave."""

from __future__ import annotations

import json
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
    QTabBar,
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
from desktop_notes.ui.dialogs import ask_confirmation, ask_text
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
        self._group: str = str(self.settings.get("notebook/group", "") or "")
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
        strip_rows = QVBoxLayout(section_strip)
        strip_rows.setContentsMargins(0, 2, 0, 0)
        strip_rows.setSpacing(3)
        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(0, 0, 0, 0)
        tab_row.setSpacing(4)
        self.section_tabs = QTabBar(section_strip)
        self.section_tabs.setObjectName("sectionTabs")
        self.section_tabs.setDrawBase(False)
        self.section_tabs.setExpanding(False)
        self.section_tabs.setUsesScrollButtons(True)
        self.section_tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.section_tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.section_tabs.customContextMenuRequested.connect(self._section_menu)
        self.section_tabs.currentChanged.connect(self._on_section_tab)
        tab_row.addWidget(self.section_tabs, 0)
        self.add_section_button = QPushButton("+", section_strip)
        self.add_section_button.setObjectName("addSectionButton")
        self.add_section_button.setFixedSize(22, 22)
        self.add_section_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_section_button.setToolTip(tr("New group"))
        self.add_section_button.clicked.connect(lambda: self._new_group())
        tab_row.addWidget(self.add_section_button, 0, Qt.AlignmentFlag.AlignBottom)
        tab_row.addStretch(1)
        strip_rows.addLayout(tab_row)
        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(2, 0, 2, 0)
        meta_row.addStretch(1)
        self.count_label = QLabel("", section_strip)
        self.count_label.setObjectName("noteCount")
        meta_row.addWidget(self.count_label)
        strip_rows.addLayout(meta_row)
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
        self.note_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.note_list.currentItemChanged.connect(self._on_item_changed)
        self.note_list.itemSelectionChanged.connect(self._on_selection_changed)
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
        self.delete_button.clicked.connect(self.delete_selected)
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
        self.delete_action.triggered.connect(self.delete_selected)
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
        group = self._active_group()
        visible = 0
        for summary in notes:
            self._summaries[summary.id] = summary
            if summary.group != group:
                continue
            visible += 1
            item = QListWidgetItem(self.note_list)
            self._apply_item(item, summary)
            item.setData(Qt.ItemDataRole.UserRole, summary.id)
        self._refresh_sections()
        self.count_label.setText(f"{visible} {tr('notes in library')}")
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

    # ------------------------------------------------------------------ groups
    def _all_groups(self) -> list[str]:
        """Registered groups plus any group a note still carries."""
        names = set(self._registered_groups()) | set(self.store.groups())
        ordered = sorted((name for name in names if name), key=str.casefold)
        return [""] + ordered

    def _registered_groups(self) -> list[str]:
        raw = str(self.settings.get("notebook/groups", "") or "")
        if not raw:
            return []
        try:
            items = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return []
        if not isinstance(items, list):
            return []
        return [str(name).strip() for name in items if str(name).strip()]

    def _save_registered_groups(self, names: list[str]) -> None:
        unique = list(dict.fromkeys(name for name in names if name))
        self.settings.set("notebook/groups", json.dumps(unique, ensure_ascii=False))

    def _register_group(self, name: str) -> None:
        if name:
            self._save_registered_groups(self._registered_groups() + [name])

    def _group_label(self, name: str) -> str:
        return name or tr("Notes")

    def _active_group(self) -> str:
        if self._group != "" and self._group not in self._all_groups():
            self._group = ""
        return self._group

    def _switch_group(self, name: str) -> None:
        self._flush_save()
        self._group = name
        self.settings.set("notebook/group", name)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.reload_library()

    def _refresh_sections(self) -> None:
        names = self._all_groups()
        self.section_tabs.blockSignals(True)
        while self.section_tabs.count():
            self.section_tabs.removeTab(0)
        for name in names:
            index = self.section_tabs.addTab(self._group_label(name))
            self.section_tabs.setTabData(index, name)
        if self._group in names:
            self.section_tabs.setCurrentIndex(names.index(self._group))
        self.section_tabs.blockSignals(False)

    def section_names(self) -> list[str]:
        return [str(self.section_tabs.tabData(i) or "") for i in range(self.section_tabs.count())]

    def current_section(self) -> str:
        index = self.section_tabs.currentIndex()
        return str(self.section_tabs.tabData(index) or "") if index >= 0 else ""

    def _on_section_tab(self, index: int) -> None:
        if self._loading or index < 0:
            return
        name = str(self.section_tabs.tabData(index) or "")
        if name != self._group:
            self._switch_group(name)

    def _section_menu(self, pos: object) -> None:
        index = self.section_tabs.tabAt(pos)
        if index < 0:
            return
        name = str(self.section_tabs.tabData(index) or "")
        menu = QMenu(self)
        rename = menu.addAction(tr("Rename group…"))
        rename.triggered.connect(lambda: self._rename_group(name))
        if name:
            menu.addSeparator()
            remove = menu.addAction(tr("Delete group"))
            remove.triggered.connect(lambda: self._delete_group(name))
        menu.exec_(self.section_tabs.mapToGlobal(pos))

    def _new_group(self, assign: bool = False) -> None:
        name = ask_text(
            self,
            title=tr("New group"),
            message=tr("Notes will be collected under this group."),
            placeholder=tr("Group name"),
            confirm_text=tr("Create"),
        )
        if not name:
            return
        if name in self._all_groups():
            self.status_label.setText(tr("That group already exists."))
            return
        self._register_group(name)
        if assign and self.note_list.selectedItems():
            self._assign_to_group(name)
        else:
            self._switch_group(name)

    def _rename_group(self, name: str) -> None:
        if not name:
            return
        new_name = ask_text(
            self,
            title=tr("Rename group"),
            message=tr("All notes in this group move with the new name."),
            text=name,
            confirm_text=tr("Rename"),
        )
        if not new_name or new_name == name:
            return
        if new_name in self._all_groups():
            self.status_label.setText(tr("That group already exists."))
            return
        ids = [summary.id for summary in self.store.list_notes() if summary.group == name]
        self.store.assign_group(ids, new_name)
        registered = [new_name if item == name else item for item in self._registered_groups()]
        if name not in registered and new_name not in registered:
            registered.append(new_name)
        self._save_registered_groups(registered)
        if self._group == name:
            self._group = new_name
            self.settings.set("notebook/group", new_name)
        if self._note is not None and self._note.group == name:
            self._note.group = new_name
        self.reload_library()

    def _delete_group(self, name: str) -> None:
        if not name:
            return
        count = sum(1 for summary in self.store.list_notes() if summary.group == name)
        accepted = ask_confirmation(
            self,
            title=tr("Delete group"),
            message=f"{tr('Delete the group')}「{name}」?",
            warning=f"{count} {tr('notes will move back to the default group')}",
            confirm_text=tr("Delete group"),
            danger=True,
            icon_name="folder",
        )
        if not accepted:
            return
        ids = [summary.id for summary in self.store.list_notes() if summary.group == name]
        self.store.assign_group(ids, "")
        self._save_registered_groups(
            [item for item in self._registered_groups() if item != name]
        )
        if self._group == name:
            self._group = ""
            self.settings.set("notebook/group", "")
        if self._note is not None and self._note.group == name:
            self._note.group = ""
        self.reload_library()
        self.status_label.setText(tr("Group deleted."))

    def _assign_to_group(self, group: str) -> None:
        ids = self.selected_ids()
        if not ids:
            return
        self._flush_save()
        moved = self.store.assign_group(ids, group)
        if group:
            self._register_group(group)
        if self._note is not None and self._note.id in ids:
            self._note.group = group
        self.reload_library()
        self.status_label.setText(
            f"{tr('Appended')} {moved} {tr('notes in library')} → {self._group_label(group)}"
        )

    def selected_ids(self) -> list[str]:
        return [
            str(item.data(Qt.ItemDataRole.UserRole) or "")
            for item in self.note_list.selectedItems()
        ]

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
        if not item.isSelected():
            self.note_list.clearSelection()
            self.note_list.setCurrentItem(item)
        ids = self.selected_ids()
        if not ids:
            return
        single = len(ids) == 1
        menu = QMenu(self)
        if single:
            note_id = ids[0]
            open_action = menu.addAction(tr("Open note"))
            open_action.triggered.connect(lambda: self.open_note(note_id))
            copy_action = menu.addAction(tr("Copy to clipboard"))
            copy_action.triggered.connect(self.copy_current_note)
            menu.addSeparator()
        group_menu = menu.addMenu(tr("Append to group"))
        for name in self._all_groups():
            action = group_menu.addAction(self._group_label(name))
            action.setCheckable(True)
            action.setChecked(name == self._group)
            action.triggered.connect(lambda _checked=False, g=name: self._assign_to_group(g))
        group_menu.addSeparator()
        new_group = group_menu.addAction(tr("New group…"))
        new_group.triggered.connect(lambda: self._new_group(assign=True))
        if self._group:
            out = group_menu.addAction(tr("Move out of group"))
            out.triggered.connect(lambda: self._assign_to_group(""))
        menu.addSeparator()
        label = tr("Delete note") if single else f"{tr('Delete')} {len(ids)} {tr('notes in library')}"
        delete_action = menu.addAction(label)
        delete_action.triggered.connect(self.delete_selected)
        menu.exec_(self.note_list.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ notes
    def _on_item_changed(self, current: QListWidgetItem | None, _previous: object) -> None:
        if self._loading or current is None:
            return
        # Ctrl/Shift selection should not swap the page under the user.
        if len(self.note_list.selectedItems()) > 1:
            return
        note_id = str(current.data(Qt.ItemDataRole.UserRole) or "")
        if note_id:
            self.open_note(note_id)

    def _on_selection_changed(self) -> None:
        count = len(self.note_list.selectedItems())
        self.delete_button.setEnabled(count > 0)
        if count > 1:
            self.status_label.setText(f"{tr('Selected')} {count} {tr('notes in library')}")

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
        if self._group:
            self.store.assign_group([note.id], self._group)
            note.group = self._group
        self._note = None
        self._dirty = False
        self.reload_library(select_id=note.id)
        self.title_edit.setFocus()
        self.title_edit.selectAll()

    def delete_selected(self) -> None:
        ids = self.selected_ids()
        if not ids and self._note is not None:
            ids = [self._note.id]
        summaries = [self._summaries[i] for i in ids if i in self._summaries]
        if not summaries:
            return
        titles = [summary.title for summary in summaries]
        details = titles[:6]
        if len(titles) > 6:
            details.append(f"… +{len(titles) - 6}")
        if len(summaries) == 1:
            title = tr("Delete note")
            message = tr("Delete this note?")
        else:
            title = f"{tr('Delete')} {len(summaries)} {tr('notes in library')}"
            message = tr("Delete the selected notes?")
        accepted = ask_confirmation(
            self,
            title=title,
            message=message,
            details=details,
            warning=tr("Moved to the trash folder; they cannot be restored in the app."),
            confirm_text=tr("Delete"),
        )
        if not accepted:
            return
        self._save_timer.stop()
        self._dirty = False
        removed_current = self._note is not None and self._note.id in ids
        for summary in summaries:
            self.store.delete_file(summary.path)
        if removed_current:
            self._note = None
            self._show_empty()
        self.reload_library()
        self.status_label.setText(f"{tr('Deleted')} {len(summaries)} {tr('notes in library')}")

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
        self.delete_button.setEnabled(bool(self.note_list.selectedItems()))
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
