"""Quick reference for global hotkeys and in-app shortcuts."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from desktop_notes.i18n import tr
from desktop_notes.services.settings import AppSettings

Section = tuple[str, list[tuple[str, str]]]


class HelpDialog(QDialog):
    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(tr("Quick help"))
        self.setModal(False)
        self.resize(700, 580)
        self.setMinimumSize(560, 440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)

        heading = QLabel(f"<h2 style='margin: 0 0 2px 0'>{tr('Quick help')}</h2>", self)
        layout.addWidget(heading)
        intro = QLabel(tr("Work faster with these shortcuts."), self)
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.tabs = QTabWidget(self)
        self.trees: dict[str, QTreeWidget] = {}

        hotkeys = settings.hotkeys()
        self.global_tree = self._add_tab(
            "global",
            tr("Global"),
            [
                (
                    tr("Global hotkeys"),
                    [
                        (hotkeys["annotate"], tr("Show or hide annotation")),
                        (hotkeys["freeze"], tr("Freeze the screen")),
                        (hotkeys["notebook"], tr("Open the notebook")),
                    ],
                )
            ],
            tr("Change these shortcuts in Settings → Hotkeys."),
        )
        self.annotation_tree = self._add_tab(
            "annotation",
            tr("Annotation"),
            [
                (
                    tr("Tools"),
                    [
                        ("P / B", tr("Pen")),
                        ("H", tr("Highlighter")),
                        ("E", tr("Eraser")),
                        ("L", tr("Line")),
                        ("R", tr("Rectangle")),
                        ("O", tr("Ellipse")),
                        ("A", tr("Arrow")),
                        ("T", tr("Text")),
                        ("G", tr("Laser")),
                    ],
                ),
                (
                    tr("Editing"),
                    [
                        ("Ctrl+Z", tr("Undo")),
                        ("Ctrl+Y / Ctrl+Shift+Z", tr("Redo")),
                        ("I", tr("Toggle click-through")),
                        ("Esc", tr("Hide the annotation layer")),
                    ],
                ),
                (
                    tr("Mouse"),
                    [
                        ("Wheel", tr("Adjust brush size")),
                        ("Shift+Wheel", tr("Adjust brush size faster")),
                        (
                            "Right-click eraser",
                            tr("Switch normal / whole-stroke erasing"),
                        ),
                        ("Toolbar", tr("Save selected area and copy it")),
                        (tr("Drag toolbar edge"), tr("Resize the toolbar")),
                        (tr("Double-click handle"), tr("Reset the toolbar size")),
                    ],
                ),
            ],
        )
        self.notebook_tree = self._add_tab(
            "notebook",
            tr("Notebook"),
            [
                (
                    tr("Notes"),
                    [
                        ("Ctrl+N", tr("New Note")),
                        ("Ctrl+F", tr("Search notes")),
                        ("Ctrl+W", tr("Close window")),
                        ("Esc", tr("Hide the notebook window")),
                        ("Right-click note", tr("Copy note to clipboard")),
                    ],
                ),
                (
                    tr("Editing"),
                    [
                        ("Ctrl+Z", tr("Undo")),
                        ("Ctrl+Y / Ctrl+Shift+Z", tr("Redo")),
                        ("Right-click eraser", tr("Switch normal / whole-stroke erasing")),
                    ],
                ),
                (
                    tr("View"),
                    [
                        ("Ctrl+= / Ctrl++", tr("Zoom in")),
                        ("Ctrl+-", tr("Zoom out")),
                        ("Ctrl+0", tr("Fit")),
                        ("Ctrl+Wheel", tr("Zoom the page")),
                        ("Shift+Wheel", tr("Scroll the page")),
                        ("Wheel", tr("Adjust brush size")),
                    ],
                ),
                (tr("Help"), [("F1", tr("Open quick help"))]),
            ],
            tr("Tip: press F1 in the notebook window to reopen this help."),
        )
        layout.addWidget(self.tabs, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_button = buttons.button(QDialogButtonBox.StandardButton.Close)
        close_button.setText(tr("Close"))
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _add_tab(
        self,
        key: str,
        title: str,
        sections: list[Section],
        hint: str | None = None,
    ) -> QTreeWidget:
        tree = self._build_tree(sections)
        self.trees[key] = tree
        page = QWidget(self)
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(10, 10, 10, 10)
        page_layout.setSpacing(8)
        page_layout.addWidget(tree, 1)
        if hint:
            label = QLabel(hint, page)
            label.setWordWrap(True)
            page_layout.addWidget(label)
        self.tabs.addTab(page, title)
        return tree

    def _build_tree(self, sections: list[Section]) -> QTreeWidget:
        tree = QTreeWidget(self)
        tree.setColumnCount(2)
        tree.setHeaderLabels([tr("Shortcut"), tr("Action")])
        tree.setRootIsDecorated(False)
        tree.setIndentation(14)
        tree.setUniformRowHeights(True)
        tree.setAlternatingRowColors(True)
        tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tree.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        header = tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(True)

        fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        for title, rows in sections:
            group = QTreeWidgetItem([title])
            group.setFirstColumnSpanned(True)
            group.setFlags(Qt.ItemFlag.ItemIsEnabled)
            font = QFont(group.font(0))
            font.setBold(True)
            group.setFont(0, font)
            tree.addTopLevelItem(group)
            for key, action in rows:
                child = QTreeWidgetItem([key, action])
                child.setFont(0, fixed)
                child.setFlags(Qt.ItemFlag.ItemIsEnabled)
                group.addChild(child)
            group.setExpanded(True)
        return tree
