"""Application palette and stylesheets."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

FONT_FAMILY = "Segoe UI"
ACCENT = "#1A73E8"
ACCENT_LIGHT = "#8AB4F8"

TOOLBAR_COLORS = {
    "panel": "rgba(32, 33, 36, 0.96)",
    "border": "rgba(255, 255, 255, 0.10)",
    "text": "#E8EAED",
    "muted": "#9AA0A6",
    "hover": "rgba(255, 255, 255, 0.10)",
    "pressed": "rgba(255, 255, 255, 0.16)",
    "checked": "rgba(138, 180, 248, 0.26)",
    "checked_border": "rgba(138, 180, 248, 0.60)",
    "separator": "rgba(255, 255, 255, 0.14)",
    "danger": "#F28B82",
}

LIGHT_COLORS = {
    "window": "#F6F7F9",
    "text": "#202124",
    "muted": "#5F6368",
    "base": "#FFFFFF",
    "alt": "#F1F3F4",
    "button": "#FFFFFF",
    "button_hover": "#EDF1F7",
    "border": "#D8DCE2",
    "accent": ACCENT,
    "accent_text": "#FFFFFF",
    "selection": "#DCE7FB",
    "danger": "#D93025",
}

DARK_COLORS = {
    "window": "#1E1F22",
    "text": "#E8EAED",
    "muted": "#9AA0A6",
    "base": "#282A2D",
    "alt": "#303236",
    "button": "#2B2D31",
    "button_hover": "#373A3F",
    "border": "#3C4043",
    "accent": ACCENT_LIGHT,
    "accent_text": "#202124",
    "selection": "#2F4A72",
    "danger": "#F28B82",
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
    QToolTip {{
        background-color: {colors['base']};
        color: {colors['text']};
        border: 1px solid {colors['border']};
        padding: 6px 8px;
    }}
    QPushButton {{
        background-color: {colors['button']};
        border: 1px solid {colors['border']};
        border-radius: 7px;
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
        border-radius: 7px;
        padding: 5px 8px;
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QKeySequenceEdit:focus {{
        border-color: {colors['accent']};
    }}
    QComboBox QAbstractItemView {{
        background-color: {colors['base']};
        border: 1px solid {colors['border']};
        selection-background-color: {colors['selection']};
        selection-color: {colors['text']};
        outline: none;
    }}
    QListWidget, QTreeWidget, QTableWidget {{
        background-color: {colors['base']};
        border: 1px solid {colors['border']};
        border-radius: 8px;
        outline: none;
        padding: 4px;
    }}
    QListWidget::item, QTreeWidget::item {{
        border-radius: 6px;
        padding: 5px;
    }}
    QListWidget::item:selected, QTreeWidget::item:selected {{
        background-color: {colors['selection']};
        color: {colors['text']};
    }}
    QListWidget::item:hover, QTreeWidget::item:hover {{
        background-color: {colors['alt']};
    }}
    QMenu {{
        background-color: {colors['base']};
        border: 1px solid {colors['border']};
        border-radius: 8px;
        padding: 6px;
    }}
    QMenu::item {{
        padding: 7px 26px 7px 12px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{ background-color: {colors['selection']}; }}
    QMenu::separator {{
        height: 1px;
        background: {colors['border']};
        margin: 5px 8px;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 11px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {colors['border']};
        border-radius: 3px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {colors['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 11px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {colors['border']};
        border-radius: 3px;
        min-width: 28px;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QTabWidget::pane {{ border: 1px solid {colors['border']}; border-radius: 8px; }}
    QTabBar::tab {{
        background: transparent;
        padding: 7px 16px;
        margin-right: 2px;
        border-bottom: 2px solid transparent;
        color: {colors['muted']};
    }}
    QTabBar::tab:selected {{
        color: {colors['text']};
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
        border-radius: 8px;
        margin-top: 12px;
        padding-top: 10px;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 4px;
        color: {colors['muted']};
    }}
    QFrame#editorBar {{
        background-color: {colors['alt']};
        border-bottom: 1px solid {colors['border']};
    }}
    QFrame#editorBar QToolButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 4px;
    }}
    QFrame#editorBar QToolButton:hover {{ background-color: {colors['button_hover']}; }}
    QFrame#editorBar QToolButton:checked {{
        background-color: {colors['selection']};
        border-color: {colors['accent']};
    }}
    QFrame#editorBar QFrame#editorSeparator {{
        background-color: {colors['border']};
        max-width: 1px;
        min-width: 1px;
        margin: 7px 3px;
    }}
    QLabel#zoomLabel {{
        color: {colors['muted']};
        min-width: 38px;
    }}
    QLineEdit#noteTitle {{
        font-size: 20px;
        font-weight: 600;
        border: none;
        border-bottom: 1px solid transparent;
        border-radius: 0;
        background: transparent;
        padding: 8px 4px;
    }}
    QLineEdit#noteTitle:focus {{ border-bottom: 1px solid {colors['accent']}; }}
    QLabel#emptyTitle {{ font-size: 20px; font-weight: 600; }}
    QLabel#emptyHint {{ color: {colors['muted']}; }}
    QWidget#libraryPane {{
        background-color: {colors['alt']};
        border-right: 1px solid {colors['border']};
    }}
    QLabel#libraryTitle {{
        color: {colors['muted']};
        font-size: 11px;
        font-weight: 600;
    }}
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
        border-radius: 14px;
    }}
    QFrame#toolPanel QLabel {{ color: {c['text']}; background: transparent; }}
    QToolButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 4px;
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
        border-radius: 8px;
        padding: 2px 7px;
        font-size: 11px;
        color: {c['text']};
    }}
    QToolButton#dangerButton:hover {{ background-color: rgba(242, 139, 130, 0.18); }}
    QFrame#toolSeparator {{
        background-color: {c['separator']};
        max-width: 1px;
        min-width: 1px;
        margin: 8px 3px;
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
