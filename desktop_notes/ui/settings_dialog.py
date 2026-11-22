"""Settings dialog for general preferences, hotkeys and about info."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QMimeData, QSize, Qt, QUrl, Signal, qVersion
from PySide6.QtGui import QDesktopServices, QDrag, QDropEvent, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from desktop_notes.i18n import tr
from desktop_notes.platform_win.autostart import is_enabled as autostart_enabled
from desktop_notes.platform_win.autostart import set_enabled as set_autostart
from desktop_notes.platform_win.hotkeys import HotkeyError, parse_hotkey
from desktop_notes.services.paths import (
    AppPaths,
    bundled_root,
    copy_settings,
    migrate_data,
)
from desktop_notes.services.settings import DEFAULTS, AppSettings
from desktop_notes.ui.icons import icon
from desktop_notes.ui.theme import icon_color
from desktop_notes.ui.toolbar_items import (
    DEFAULT_TOOLBAR_ORDER,
    ITEMS_BY_KEY,
    ORDER_SETTING,
    parse_toolbar_order,
    serialize_toolbar_order,
)
from desktop_notes.version import __version__

HOTKEY_FIELDS = (
    ("annotate", "Annotation hotkey"),
    ("freeze", "Freeze hotkey"),
    ("notebook", "Notebook hotkey"),
)

NOTICE_PATH = bundled_root() / "docs" / "THIRD_PARTY_NOTICES.md"
TOOLBAR_ITEM_MIME = "application/x-desktop-notes-toolbar-item"


def _toolbar_item(key: str) -> QListWidgetItem:
    spec = ITEMS_BY_KEY[key]
    item = QListWidgetItem(tr(spec.label))
    item.setData(Qt.ItemDataRole.UserRole, key)
    if spec.icon:
        item.setIcon(icon(spec.icon, icon_color(), 16))
    item.setToolTip(tr(spec.label))
    return item


class ComponentList(QListWidget):
    """List that accepts dragged toolbar components from either area."""

    dropped = Signal(str, int)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        allow_reorder: bool = True,
    ) -> None:
        super().__init__(parent)
        self.allow_reorder = allow_reorder
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setIconSize(QSize(18, 18))

    def key(self, row: int) -> str:
        item = self.item(row)
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else ""

    def find_key(self, key: str) -> int:
        for row in range(self.count()):
            if self.key(row) == key:
                return row
        return -1

    def startDrag(self, supported_actions: object) -> None:
        item = self.currentItem()
        if item is None:
            return
        key = str(item.data(Qt.ItemDataRole.UserRole))
        mime = QMimeData()
        mime.setData(TOOLBAR_ITEM_MIME, key.encode("utf-8"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        icon = item.icon()
        if not icon.isNull():
            drag.setPixmap(icon.pixmap(20, 20))
        drag.exec(Qt.DropAction.MoveAction)

    def dragEnterEvent(self, event: object) -> None:
        if event.mimeData().hasFormat(TOOLBAR_ITEM_MIME):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: object) -> None:
        if event.mimeData().hasFormat(TOOLBAR_ITEM_MIME):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if not event.mimeData().hasFormat(TOOLBAR_ITEM_MIME):
            super().dropEvent(event)
            return
        if event.source() is self and not self.allow_reorder:
            event.ignore()
            return
        key = bytes(event.mimeData().data(TOOLBAR_ITEM_MIME)).decode("utf-8")
        if key not in ITEMS_BY_KEY:
            event.ignore()
            return
        row = self._drop_row(event)
        event.acceptProposedAction()
        self.dropped.emit(key, row)

    def _drop_row(self, event: QDropEvent) -> int:
        position = event.position().toPoint()
        index = self.indexAt(position)
        if index.isValid():
            rect = self.visualRect(index)
            row = index.row() + (1 if position.y() > rect.center().y() else 0)
        else:
            row = self.count()
        return max(0, min(self.count(), row))


class SettingsDialog(QDialog):
    def __init__(
        self,
        settings: AppSettings,
        paths: AppPaths,
        hotkey_rebinder: Callable[[dict[str, str]], list[str]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.paths = paths
        self._rebinder = hotkey_rebinder
        self.language_changed = False
        self.data_folder_changed = False
        self._pending_data_dir: Path | None = None

        self.setWindowTitle(tr("Settings"))
        self.setModal(True)
        self.setMinimumWidth(660)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(12)

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_general_tab(), tr("General"))
        self.tabs.addTab(self._build_toolbar_tab(), tr("Toolbar"))
        self.tabs.addTab(self._build_hotkeys_tab(), tr("Hotkeys"))
        self.tabs.addTab(self._build_about_tab(), tr("About"))
        layout.addWidget(self.tabs, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        save_button.setText(tr("Save settings"))
        save_button.setProperty("primary", True)
        save_button.style().unpolish(save_button)
        save_button.style().polish(save_button)
        cancel_button = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel_button.setText(tr("Cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._load()

    # ------------------------------------------------------------------ tabs
    def _build_general_tab(self) -> QWidget:
        page = QWidget(self)
        form = QFormLayout(page)
        form.setContentsMargins(18, 18, 18, 18)
        form.setSpacing(12)

        self.language_combo = QComboBox(page)
        self.language_combo.addItem(tr("Automatic"), "auto")
        self.language_combo.addItem(tr("Chinese"), "zh")
        self.language_combo.addItem(tr("English"), "en")
        form.addRow(tr("Language"), self.language_combo)

        self.theme_combo = QComboBox(page)
        self.theme_combo.addItem(tr("System"), "system")
        self.theme_combo.addItem(tr("Light"), "light")
        self.theme_combo.addItem(tr("Dark"), "dark")
        form.addRow(tr("Theme"), self.theme_combo)

        self.autostart_check = QCheckBox(tr("Start Desktop Notes automatically"), page)
        if sys.platform != "win32":
            self.autostart_check.setEnabled(False)
        form.addRow("", self.autostart_check)

        self.start_minimized_check = QCheckBox(tr("Start minimized to tray"), page)
        form.addRow("", self.start_minimized_check)

        folder_row = QHBoxLayout()
        self.folder_edit = QLineEdit(page)
        self.folder_edit.setReadOnly(True)
        self.folder_edit.setText(str(self.paths.root))
        self.folder_edit.setCursorPosition(0)
        folder_row.addWidget(self.folder_edit, 1)
        change_button = QPushButton(tr("Change..."), page)
        change_button.clicked.connect(self._choose_data_folder)
        folder_row.addWidget(change_button)
        open_button = QPushButton(tr("Open folder"), page)
        open_button.clicked.connect(self._open_data_folder)
        folder_row.addWidget(open_button)
        form.addRow(tr("Data folder"), folder_row)

        self.data_dir_hint = QLabel(tr("The new data folder is used after restart."), page)
        self.data_dir_hint.setStyleSheet("color: #5F6368; font-size: 11px;")
        self.data_dir_hint.setWordWrap(True)
        self.data_dir_hint.hide()
        form.addRow("", self.data_dir_hint)

        if self.paths.portable:
            portable = QLabel(tr("Portable mode"), page)
            portable.setStyleSheet("color: #5F6368; font-size: 11px;")
            form.addRow("", portable)

        return page

    def _build_toolbar_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        intro = QLabel(
            tr(
                "Drag components between the two areas to add or remove them. "
                "Drag within the sequence to reorder; double-click also works."
            ),
            page,
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        columns = QHBoxLayout()
        columns.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(QLabel(tr("Available"), page))
        self.available_list = ComponentList(page, allow_reorder=False)
        self.available_list.setMinimumHeight(300)
        left.addWidget(self.available_list, 1)
        columns.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(6)
        right.addWidget(QLabel(tr("Toolbar sequence"), page))
        self.order_list = ComponentList(page, allow_reorder=True)
        self.order_list.setMinimumHeight(300)
        right.addWidget(self.order_list, 1)
        columns.addLayout(right, 1)

        layout.addLayout(columns, 1)

        actions = QHBoxLayout()
        self.order_count = QLabel("", page)
        actions.addWidget(self.order_count)
        actions.addStretch(1)
        reset = QPushButton(tr("Restore defaults"), page)
        reset.clicked.connect(self._reset_order)
        actions.addWidget(reset)
        layout.addLayout(actions)

        hint = QLabel(
            tr(
                "Only affects the desktop annotation toolbar. An empty sequence "
                "leaves just the drag handle."
            ),
            page,
        )
        hint.setStyleSheet("color: #5F6368; font-size: 11px;")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.available_list.itemDoubleClicked.connect(self._add_to_sequence)
        self.order_list.itemDoubleClicked.connect(self._remove_from_sequence)
        self.available_list.dropped.connect(
            lambda key, row: self._move_key(key, self.available_list, row)
        )
        self.order_list.dropped.connect(
            lambda key, row: self._move_key(key, self.order_list, row)
        )
        return page

    def _load_toolbar_order(self) -> None:
        order = parse_toolbar_order(str(self.settings.get(ORDER_SETTING, "")))
        enabled = set(order)
        self.order_list.clear()
        self.available_list.clear()
        for key in order:
            self.order_list.addItem(_toolbar_item(key))
        for key in DEFAULT_TOOLBAR_ORDER:
            if key not in enabled:
                self.available_list.addItem(_toolbar_item(key))
        self._update_order_count()

    def _toolbar_order(self) -> list[str]:
        return [self.order_list.key(row) for row in range(self.order_list.count())]

    def _add_to_sequence(self, item: QListWidgetItem) -> None:
        key = item.data(Qt.ItemDataRole.UserRole)
        if key:
            self._move_key(str(key), self.order_list, self.order_list.count())

    def _remove_from_sequence(self, item: QListWidgetItem) -> None:
        key = item.data(Qt.ItemDataRole.UserRole)
        if key:
            self._move_key(
                str(key),
                self.available_list,
                self._available_row(str(key)),
            )

    def _available_row(self, key: str) -> int:
        default_positions = {
            value: index for index, value in enumerate(DEFAULT_TOOLBAR_ORDER)
        }
        position = default_positions.get(key, len(default_positions))
        row = 0
        for index in range(self.available_list.count()):
            other = self.available_list.key(index)
            if default_positions.get(other, len(default_positions)) < position:
                row = index + 1
        return row

    def _move_key(self, key: str, target: ComponentList, row: int) -> None:
        source = target
        source_row = target.find_key(key)
        if source_row < 0:
            source = (
                self.order_list
                if target is self.available_list
                else self.available_list
            )
            source_row = source.find_key(key)
        if source_row < 0:
            return
        if source is target:
            if not target.allow_reorder:
                return
            if row > source_row:
                row -= 1
            if row == source_row:
                return
            item = target.takeItem(source_row)
            target.insertItem(row, item)
            target.setCurrentRow(row)
        else:
            if target.find_key(key) >= 0:
                return
            row = max(0, min(target.count(), row))
            item = source.takeItem(source_row)
            target.insertItem(row, item)
            target.setCurrentRow(row)
        self._update_order_count()

    def _reset_order(self) -> None:
        self.order_list.clear()
        self.available_list.clear()
        for key in DEFAULT_TOOLBAR_ORDER:
            self.order_list.addItem(_toolbar_item(key))
        self._update_order_count()

    def _update_order_count(self) -> None:
        count = self.order_list.count()
        self.order_count.setText(f"{count} {tr('components')}")

    def _store_order(self) -> None:
        self.settings.set(
            ORDER_SETTING,
            serialize_toolbar_order(self._toolbar_order()),
        )

    def _build_hotkeys_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(12)
        self.hotkey_edits: dict[str, QKeySequenceEdit] = {}
        for name, label in HOTKEY_FIELDS:
            edit = QKeySequenceEdit(page)
            edit.setClearButtonEnabled(True)
            self.hotkey_edits[name] = edit
            form.addRow(tr(label), edit)
        layout.addLayout(form)

        hint = QLabel(tr("Hotkeys must contain Ctrl, Alt, Shift or Win."), page)
        hint.setStyleSheet("color: #5F6368;")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        reset = QPushButton(tr("Reset hotkeys"), page)
        reset.clicked.connect(self._reset_hotkeys)
        layout.addWidget(reset, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        return page

    def _build_about_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel(f"<h2>Desktop Notes {__version__}</h2>", page)
        layout.addWidget(title)
        description = QLabel(tr("A free dual-mode desktop annotation and notebook app."), page)
        description.setWordWrap(True)
        layout.addWidget(description)
        privacy = QLabel(
            tr("Built with Python and Qt. No telemetry, no account, no ads."),
            page,
        )
        privacy.setWordWrap(True)
        layout.addWidget(privacy)
        license_label = QLabel(tr("Free to use. Source code is proprietary."), page)
        license_label.setWordWrap(True)
        layout.addWidget(license_label)
        version = QLabel(f"{tr('Version')}: {__version__}    Qt: {qVersion()}", page)
        version.setStyleSheet("color: #5F6368;")
        layout.addWidget(version)

        buttons = QHBoxLayout()
        notices = QPushButton(tr("Third-party notices"), page)
        notices.clicked.connect(self._show_notices)
        buttons.addWidget(notices)
        data_folder = QPushButton(tr("Open data folder"), page)
        data_folder.clicked.connect(self._open_data_folder)
        buttons.addWidget(data_folder)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------------ state
    def _load(self) -> None:
        language = str(self.settings.get("general/language", "auto"))
        index = self.language_combo.findData(language)
        self.language_combo.setCurrentIndex(max(0, index))
        theme = self.settings.theme()
        index = self.theme_combo.findData(theme)
        self.theme_combo.setCurrentIndex(max(0, index))
        self.autostart_check.setChecked(autostart_enabled())
        self.start_minimized_check.setChecked(
            self.settings.get_bool("general/start_minimized", False)
        )
        hotkeys = self.settings.hotkeys()
        for name, _label in HOTKEY_FIELDS:
            self.hotkey_edits[name].setKeySequence(QKeySequence(hotkeys.get(name, "")))
        self._load_toolbar_order()

    def _reset_hotkeys(self) -> None:
        for name, _label in HOTKEY_FIELDS:
            self.hotkey_edits[name].setKeySequence(
                QKeySequence(str(DEFAULTS[f"hotkeys/{name}"]))
            )

    def _collect_hotkeys(self) -> tuple[dict[str, str], list[str]]:
        values: dict[str, str] = {}
        errors: list[str] = []
        seen: set[str] = set()
        for name, _label in HOTKEY_FIELDS:
            sequence = self.hotkey_edits[name].keySequence().toString(
                QKeySequence.SequenceFormat.PortableText
            )
            try:
                spec = parse_hotkey(sequence)
            except HotkeyError as exc:
                errors.append(f"{tr(_label)}: {exc}")
                continue
            if spec.text in seen:
                errors.append(tr("Hotkeys must be unique."))
                continue
            seen.add(spec.text)
            values[name] = spec.text
        return values, errors

    def accept(self) -> None:
        hotkeys, errors = self._collect_hotkeys()
        if errors:
            QMessageBox.warning(self, tr("Hotkey unavailable"), "\n".join(errors))
            return
        rebinder_errors = self._rebinder(hotkeys) if self._rebinder else []
        if rebinder_errors:
            QMessageBox.warning(
                self,
                tr("Hotkey unavailable"),
                f"{tr('The following hotkey could not be registered:')}\n"
                + "\n".join(rebinder_errors),
            )
            return

        language = str(self.language_combo.currentData())
        theme = str(self.theme_combo.currentData())
        previous_language = str(self.settings.get("general/language", "auto"))
        self.language_changed = language != previous_language

        autostart_wanted = self.autostart_check.isChecked()
        autostart_ok = True
        if sys.platform == "win32":
            autostart_ok = set_autostart(autostart_wanted)
        if not autostart_ok:
            QMessageBox.warning(
                self,
                tr("Settings"),
                tr("Could not update autostart setting"),
            )
            self.autostart_check.setChecked(autostart_enabled())

        self.settings.set("general/language", language)
        self.settings.set("general/theme", theme)
        self.settings.set("general/start_minimized", self.start_minimized_check.isChecked())
        self.settings.set("general/autostart", bool(autostart_ok and autostart_wanted))
        for name, value in hotkeys.items():
            self.settings.set(f"hotkeys/{name}", value)
        self._store_order()
        self.settings.sync()
        if self._pending_data_dir is not None and not self._apply_data_folder(
            self._pending_data_dir
        ):
            return
        super().accept()

    # ------------------------------------------------------------------ data folder
    def _choose_data_folder(self) -> None:
        start = self._pending_data_dir or self.paths.root
        folder = QFileDialog.getExistingDirectory(
            self,
            tr("Choose data folder"),
            str(start),
        )
        if not folder:
            return
        target = Path(folder).resolve()
        try:
            current = self.paths.root.resolve()
        except OSError:
            current = self.paths.root
        if target == current:
            self._pending_data_dir = None
            self.folder_edit.setText(str(self.paths.root))
            self.folder_edit.setCursorPosition(0)
            self.data_dir_hint.hide()
            return
        if current in target.parents:
            QMessageBox.warning(
                self,
                tr("Settings"),
                tr("Choose a folder outside the current data folder."),
            )
            return
        self._pending_data_dir = target
        self.folder_edit.setText(str(target))
        self.folder_edit.setCursorPosition(0)
        self.data_dir_hint.show()

    def _apply_data_folder(self, target: Path) -> bool:
        try:
            migrate_data(self.paths, target)
            copy_settings(self.paths, target)
            self.paths.save_data_override(target)
        except OSError as exc:
            QMessageBox.warning(self, tr("Could not change data folder"), str(exc))
            return False
        self.data_folder_changed = True
        self._pending_data_dir = None
        self.folder_edit.setText(str(target))
        self.folder_edit.setCursorPosition(0)
        self.data_dir_hint.hide()
        return True

    # ------------------------------------------------------------------ actions
    def _open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.paths.root)))

    def _show_notices(self) -> None:
        if NOTICE_PATH.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(NOTICE_PATH)))
            return
        QMessageBox.information(
            self,
            tr("Third-party notices"),
            "Qt for Python (PySide6), Qt 6 - LGPLv3.\n"
            "Python - PSF License.\n"
            "PyInstaller - GPLv2 with bootloader exception.\n"
            "Inno Setup - Inno Setup License.",
        )
