"""Application palette and stylesheets."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

FONT_FAMILY = "Segoe UI"
ACCENT = "#7719AA"
ACCENT_LIGHT = "#C9A7F5"

TOOLBAR_COLORS = {
    "panel": "rgba(35, 33, 39, 0.97)",
    "border": "rgba(255, 255, 255, 0.12)",
    "text": "#F3F2F1",
    "muted": "#B4B0BC",
    "hover": "rgba(255, 255, 255, 0.10)",
    "pressed": "rgba(255, 255, 255, 0.16)",
    "checked": "rgba(183, 140, 235, 0.28)",
    "checked_border": "rgba(201, 167, 245, 0.65)",
    "active": "#D9B8FF",
    "separator": "rgba(255, 255, 255, 0.14)",
    "danger": "#FF8A80",
}

LIGHT_COLORS = {
    "window": "#F6F5F3",
    "chrome": "#F3F2F1",
    "text": "#201F1E",
    "muted": "#605E5C",
    "base": "#FFFFFF",
    "alt": "#FAF9F8",
    "button": "#FFFFFF",
    "button_hover": "#EDEBE9",
    "border": "#E1DFDD",
    "accent": ACCENT,
    "accent_text": "#FFFFFF",
    "selection": "#F0E6F7",
    "danger": "#C42B1C",
    "danger_hover": "#A82215",
    "danger_text": "#FFFFFF",
}

DARK_COLORS = {
    "window": "#1B1A19",
    "chrome": "#252423",
    "text": "#F3F2F1",
    "muted": "#C8C6C4",
    "base": "#1F1E1D",
    "alt": "#292827",
    "button": "#2B2A29",
    "button_hover": "#323130",
    "border": "#3B3A39",
    "accent": ACCENT_LIGHT,
    "accent_text": "#1B1A19",
    "selection": "#3D2B4F",
    "danger": "#F1707B",
    "danger_hover": "#F58A93",
    "danger_text": "#1B1A19",
}


def system_is_dark() -> bool:
    try:
        hints = QGuiApplication.styleHints()
        return hints.colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return False


def resolve_theme(mode: str) -> str:
    if mode in {"light", "dark"}:
        return mode
    return "dark" if system_is_dark() else "light"


def _palette(colors: dict[str, str], dark: bool) -> QPalette:
    palette = QPalette()
    window = QColor(colors["window"])
    text = QColor(colors["text"])
    base = QColor(colors["base"])
    accent = QColor(colors["accent"])
    palette.setColor(QPalette.ColorRole.Window, window)
    palette.setColor(QPalette.ColorRole.WindowText, text)
    palette.setColor(QPalette.ColorRole.Base, base)
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(colors["alt"]))
    palette.setColor(QPalette.ColorRole.Text, text)
    palette.setColor(QPalette.ColorRole.Button, QColor(colors["button"]))
    palette.setColor(QPalette.ColorRole.ButtonText, text)
    palette.setColor(QPalette.ColorRole.ToolTipBase, base)
    palette.setColor(QPalette.ColorRole.ToolTipText, text)
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(colors["muted"]))
    palette.setColor(QPalette.ColorRole.Highlight, accent)
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(colors["accent_text"]))
    palette.setColor(QPalette.ColorRole.Link, accent)
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FF6B6B"))
    palette.setColor(QPalette.ColorRole.Mid, QColor(colors["border"]))
    palette.setColor(QPalette.ColorRole.Midlight, QColor(colors["alt"]))
    palette.setColor(QPalette.ColorRole.Dark, window.darker(115 if dark else 108))
    palette.setColor(QPalette.ColorRole.Shadow, QColor("#000000"))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(colors["muted"]))
    return palette


def _app_qss(colors: dict[str, str]) -> str:
    return f"""
    QWidget {{
        color: {colors['text']};
        selection-background-color: {colors['accent']};
        selection-color: {colors['accent_text']};
    }}
    QMainWindow, QDialog {{ background-color: {colors['window']}; }}
    QMenuBar {{
        background-color: {colors['chrome']};
        color: {colors['text']};
        border: none;
        padding: 3px 10px;
        spacing: 2px;
    }}
    QMenuBar::item {{
        background: transparent;
        padding: 6px 12px;
        border-radius: 4px;
    }}
    QMenuBar::item:selected {{ background-color: {colors['button_hover']}; }}
    QMenuBar::item:pressed {{
        background-color: {colors['selection']};
        color: {colors['accent']};
    }}
    QMenu {{
        background-color: {colors['base']};
        border: 1px solid {colors['border']};
        border-radius: 6px;
        padding: 4px;
    }}
    QMenu::item {{ padding: 6px 28px 6px 12px; border-radius: 4px; }}
    QMenu::item:selected {{
        background-color: {colors['selection']};
        color: {colors['text']};
    }}
    QMenu::separator {{ height: 1px; background: {colors['border']}; margin: 4px 8px; }}
    QToolTip {{
        background-color: {colors['base']};
        color: {colors['text']};
        border: 1px solid {colors['border']};
        border-radius: 4px;
        padding: 6px 9px;
    }}
    QPushButton {{
        background-color: {colors['button']};
        border: 1px solid {colors['border']};
        border-radius: 4px;
        padding: 6px 14px;
        min-height: 18px;
    }}
    QPushButton:hover {{ background-color: {colors['button_hover']}; }}
    QPushButton:pressed {{ background-color: {colors['alt']}; }}
    QPushButton:disabled {{ color: {colors['muted']}; }}
    QPushButton[primary="true"] {{
        background-color: {colors['accent']};
        color: {colors['accent_text']};
        border-color: transparent;
        font-weight: 600;
    }}
    QPushButton[primary="true"]:hover {{ background-color: {colors['accent']}; }}
    QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QKeySequenceEdit {{
        background-color: {colors['base']};
        border: 1px solid {colors['border']};
        border-radius: 4px;
        padding: 6px 9px;
        selection-background-color: {colors['selection']};
        selection-color: {colors['text']};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QKeySequenceEdit:focus {{
        border-color: {colors['accent']};
    }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QComboBox QAbstractItemView {{
        background-color: {colors['base']};
        border: 1px solid {colors['border']};
        border-radius: 4px;
        selection-background-color: {colors['selection']};
        selection-color: {colors['text']};
        outline: none;
    }}
    QListWidget, QTreeWidget, QTableWidget {{
        background-color: {colors['base']};
        border: 1px solid {colors['border']};
        border-radius: 6px;
        outline: none;
        padding: 3px;
    }}
    QListWidget::item, QTreeWidget::item {{
        border-radius: 4px;
        padding: 6px;
    }}
    QListWidget::item:selected, QTreeWidget::item:selected {{
        background-color: {colors['selection']};
        color: {colors['text']};
    }}
    QListWidget::item:hover, QTreeWidget::item:hover {{
        background-color: {colors['alt']};
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {colors['border']};
        border-radius: 3px;
        min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {colors['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {colors['border']};
        border-radius: 3px;
        min-width: 30px;
    }}
    QScrollBar::handle:horizontal:hover {{ background: {colors['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QTabWidget::pane {{
        border: 1px solid {colors['border']};
        border-radius: 6px;
        background: {colors['base']};
        top: -1px;
    }}
    QTabBar::tab {{
        background: transparent;
        padding: 7px 14px;
        margin-right: 2px;
        border-bottom: 2px solid transparent;
        color: {colors['muted']};
    }}
    QTabBar::tab:hover {{ color: {colors['text']}; }}
    QTabBar::tab:selected {{
        color: {colors['accent']};
        border-bottom-color: {colors['accent']};
        font-weight: 600;
    }}
    QSlider::groove:horizontal {{
        height: 4px;
        border-radius: 2px;
        background: {colors['border']};
    }}
    QSlider::sub-page:horizontal {{
        background: {colors['accent']};
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        background: {colors['base']};
        border: 2px solid {colors['accent']};
        width: 14px;
        height: 14px;
        margin: -6px 0;
        border-radius: 8px;
    }}
    QCheckBox {{ spacing: 8px; }}
    QGroupBox {{
        border: 1px solid {colors['border']};
        border-radius: 6px;
        margin-top: 12px;
        padding-top: 10px;
        background-color: {colors['base']};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 4px;
        color: {colors['muted']};
    }}
    QSplitter::handle {{ background: transparent; width: 1px; }}
    QScrollArea {{ border: none; background: {colors['window']}; }}
    QFrame#editorBar {{
        background-color: {colors['chrome']};
        border-bottom: 1px solid {colors['border']};
    }}
    QFrame#editorBar QToolButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 4px;
        padding: 3px;
    }}
    QFrame#editorBar QToolButton:hover {{ background-color: {colors['button_hover']}; }}
    QFrame#editorBar QToolButton:checked {{
        background-color: {colors['selection']};
        border-color: {colors['selection']};
    }}
    QFrame#editorBar QFrame#editorSeparator {{
        background-color: {colors['border']};
        max-width: 1px;
        min-width: 1px;
        margin: 8px 5px;
    }}
    QLabel#zoomLabel {{
        color: {colors['muted']};
        min-width: 42px;
        font-size: 11px;
    }}
    QWidget#libraryPane {{
        background-color: {colors['chrome']};
        border-right: 1px solid {colors['border']};
    }}
    QFrame#sectionStrip {{ background: transparent; border: none; }}
    QTabBar#sectionTabs {{ background: transparent; }}
    QTabBar#sectionTabs::tab {{
        background: transparent;
        border: none;
        border-top-left-radius: 5px;
        border-top-right-radius: 5px;
        padding: 5px 12px;
        margin-right: 2px;
        color: {colors['muted']};
    }}
    QTabBar#sectionTabs::tab:hover {{ background-color: {colors['button_hover']}; }}
    QTabBar#sectionTabs::tab:selected {{
        background-color: {colors['accent']};
        color: {colors['accent_text']};
        font-weight: 600;
    }}
    QTabBar#sectionTabs QToolButton {{
        background: transparent;
        border: none;
        color: {colors['muted']};
    }}
    QPushButton#addSectionButton {{
        background: transparent;
        border: none;
        border-radius: 4px;
        color: {colors['muted']};
        font-size: 15px;
        padding: 0;
    }}
    QPushButton#addSectionButton:hover {{ background-color: {colors['button_hover']}; }}
    QLabel#noteCount {{
        color: {colors['muted']};
        font-size: 11px;
    }}
    QLineEdit#searchBox {{
        background-color: {colors['base']};
        border: 1px solid {colors['border']};
        border-radius: 15px;
        padding: 5px 10px;
    }}
    QLineEdit#searchBox:focus {{ border-color: {colors['accent']}; }}
    QPushButton#addPageButton {{
        background: transparent;
        border: none;
        border-radius: 4px;
        color: {colors['accent']};
        font-weight: 600;
        text-align: left;
        padding: 8px 10px;
    }}
    QPushButton#addPageButton:hover {{ background-color: {colors['selection']}; }}
    QWidget#titleHeader {{
        background-color: {colors['base']};
        border-bottom: 1px solid {colors['border']};
    }}
    QLineEdit#noteTitle {{
        font-size: 22px;
        font-weight: 600;
        border: none;
        border-bottom: 1px solid transparent;
        border-radius: 0;
        background: transparent;
        padding: 2px 0;
    }}
    QLineEdit#noteTitle:focus {{ border-bottom: 1px solid {colors['accent']}; }}
    QLabel#pageDate {{ color: {colors['muted']}; font-size: 11px; }}
    QPushButton#annotateButton {{
        background-color: {colors['accent']};
        color: {colors['accent_text']};
        border: none;
        border-radius: 4px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QToolButton#settingsButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 4px;
        padding: 5px;
    }}
    QToolButton#settingsButton:hover {{ background-color: {colors['button_hover']}; }}
    QStatusBar {{
        background-color: {colors['chrome']};
        border-top: 1px solid {colors['border']};
        color: {colors['muted']};
    }}
    QStatusBar::item {{ border: none; }}
    QStatusBar QLabel {{ color: {colors['muted']}; font-size: 11px; padding: 2px 8px; }}
    QWidget#emptyPage {{ background-color: {colors['window']}; }}
    QLabel#emptyTitle {{ font-size: 24px; font-weight: 600; }}
    QLabel#emptyHint {{ color: {colors['muted']}; }}
    QListWidget#noteList {{
        background-color: {colors['base']};
        border: 1px solid {colors['border']};
        border-radius: 6px;
        padding: 2px;
    }}
    QListWidget#noteList::item {{
        background: transparent;
        padding: 0;
        border: none;
    }}
    QPushButton#deletePageButton {{
        background: transparent;
        border: none;
        border-radius: 4px;
        padding: 4px;
    }}
    QPushButton#deletePageButton:hover {{ background-color: {colors['button_hover']}; }}
    QFrame#dialogCard {{
        background-color: {colors['window']};
        border: 1px solid {colors['border']};
        border-radius: 12px;
    }}
    QFrame#dialogBadge_accent {{ background-color: {colors['accent']}; border-radius: 18px; }}
    QFrame#dialogBadge_danger {{ background-color: {colors['danger']}; border-radius: 18px; }}
    QLabel#dialogTitle {{ font-size: 15px; font-weight: 600; }}
    QLabel#dialogBody {{ font-size: 12px; }}
    QFrame#dialogDetails {{
        background-color: {colors['alt']};
        border: 1px solid {colors['border']};
        border-radius: 7px;
    }}
    QLabel#dialogDetail {{ color: {colors['muted']}; font-size: 11px; }}
    QLabel#dialogWarning {{ color: {colors['danger']}; font-size: 11px; }}
    QPushButton#dialogCancel, QPushButton#dialogPrimary, QPushButton#dangerButton {{
        border-radius: 6px;
        padding: 7px 18px;
        min-width: 64px;
    }}
    QPushButton#dialogCancel {{
        background-color: {colors['button']};
        border: 1px solid {colors['border']};
    }}
    QPushButton#dialogCancel:hover {{ background-color: {colors['button_hover']}; }}
    QPushButton#dialogPrimary {{
        background-color: {colors['accent']};
        color: {colors['accent_text']};
        border: 1px solid transparent;
        font-weight: 600;
    }}
    QPushButton#dangerButton {{
        background-color: {colors['danger']};
        color: {colors['danger_text']};
        border: 1px solid transparent;
        font-weight: 600;
    }}
    QPushButton#dangerButton:hover {{ background-color: {colors['danger_hover']}; }}
    """


def icon_color() -> QColor:
    return QApplication.palette().color(QPalette.ColorRole.WindowText)


def apply_theme(app: QApplication, mode: str = "system") -> str:
    resolved = resolve_theme(mode)
    dark = resolved == "dark"
    colors = DARK_COLORS if dark else LIGHT_COLORS
    app.setStyle("Fusion")
    app.setPalette(_palette(colors, dark))
    font = QFont(FONT_FAMILY, 10)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)
    app.setStyleSheet(_app_qss(colors))
    return resolved


def toolbar_qss() -> str:
    c = TOOLBAR_COLORS
    return f"""
    QFrame#toolPanel {{
        background-color: {c['panel']};
        border: 1px solid {c['border']};
        border-radius: 12px;
    }}
    QFrame#toolPanel QLabel {{ color: {c['text']}; background: transparent; }}
    QToolButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 2px;
        color: {c['text']};
    }}
    QToolButton:hover {{ background-color: {c['hover']}; }}
    QToolButton:pressed {{ background-color: {c['pressed']}; }}
    QToolButton:checked {{
        background-color: {c['checked']};
        border-color: {c['checked_border']};
    }}
    QToolButton:disabled {{ opacity: 0.4; }}
    QToolButton::menu-indicator {{ image: none; width: 0; }}
    QToolButton#gripButton {{ background: transparent; border: none; }}
    QToolButton#colorButton {{
        border: 1px solid {c['border']};
        border-radius: 8px;
    }}
    QToolButton#widthButton {{
        border: 1px solid {c['border']};
        border-radius: 6px;
        padding: 1px 5px;
        font-size: 10px;
        color: {c['text']};
    }}
    QToolButton#dangerButton:hover {{ background-color: rgba(242, 139, 130, 0.18); }}
    QFrame#toolSeparator {{
        background-color: {c['separator']};
        max-width: 1px;
        min-width: 1px;
        margin: 5px 2px;
    }}
    QMenu {{
        background-color: {c['panel']};
        border: 1px solid {c['border']};
        border-radius: 10px;
        padding: 6px;
        color: {c['text']};
    }}
    QMenu::item {{ padding: 7px 24px 7px 10px; border-radius: 6px; }}
    QMenu::item:selected {{ background-color: {c['hover']}; }}
    QMenu::separator {{ height: 1px; background: {c['separator']}; margin: 4px 8px; }}
    """


def popup_qss() -> str:
    c = TOOLBAR_COLORS
    return f"""
    QFrame#popupPanel {{
        background-color: {c['panel']};
        border: 1px solid {c['border']};
        border-radius: 12px;
    }}
    QLabel {{ color: {c['text']}; background: transparent; }}
    QLabel#mutedLabel {{ color: {c['muted']}; font-size: 11px; }}
    QPushButton {{
        color: {c['text']};
        background: transparent;
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 5px 8px;
    }}
    QPushButton:hover {{ background-color: {c['hover']}; }}
    QToolButton#swatchButton {{
        border: 1px solid {c['border']};
        border-radius: 7px;
        padding: 0;
    }}
    QToolButton#swatchButton:hover {{ border-color: {c['text']}; }}
    QToolButton#swatchButton:checked {{ border: 2px solid {c['text']}; }}
    QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {c['separator']}; }}
    QSlider::sub-page:horizontal {{ background: {c['checked_border']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{
        background: {c['text']};
        width: 14px;
        height: 14px;
        margin: -6px 0;
        border-radius: 8px;
    }}
    """
