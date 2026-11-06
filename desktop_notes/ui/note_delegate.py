"""OneNote-inspired page list rows."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPalette
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from desktop_notes.ui.icons import pixmap

ROW_HEIGHT = 72
THUMB_WIDTH = 58
THUMB_HEIGHT = 34


class NoteItemDelegate(QStyledItemDelegate):
    """Draw title, timestamp and a thumbnail in a calm two-line row."""

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(0, ROW_HEIGHT)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = option.rect.adjusted(0, 2, 0, -2)
        palette = option.palette
        dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
        accent = palette.color(QPalette.ColorRole.Highlight)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        if selected:
            background = QColor(accent)
            background.setAlpha(52 if dark else 34)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(QRectF(rect), 4, 4)
            painter.setBrush(accent)
            painter.drawRoundedRect(
                QRectF(rect.left() + 1, rect.top() + 8, 3, rect.height() - 16),
                1.5,
                1.5,
            )
        elif hovered:
            background = QColor(255, 255, 255, 12) if dark else QColor(0, 0, 0, 8)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(QRectF(rect), 4, 4)

        margin = 10
        thumb_rect = QRect(
            rect.right() - margin - THUMB_WIDTH,
            rect.center().y() - THUMB_HEIGHT // 2,
            THUMB_WIDTH,
            THUMB_HEIGHT,
        )
        self._paint_thumbnail(painter, index, thumb_rect, accent, dark)

        title, date = self._split_text(index.data(Qt.ItemDataRole.DisplayRole))
        left = rect.left() + 15
        right = thumb_rect.left() - 10
        width = max(20, right - left)

        title_font = QFont(option.font)
        title_font.setPointSizeF(max(9.5, option.font.pointSizeF() + 0.5))
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        title_rect = QRect(left, rect.top() + 11, width, 22)
        title = painter.fontMetrics().elidedText(
            title, Qt.TextElideMode.ElideRight, width
        )
        painter.drawText(
            title_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title,
        )

        date_font = QFont(option.font)
        date_font.setPointSizeF(max(8.5, option.font.pointSizeF() - 0.5))
        painter.setFont(date_font)
        painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(
            QRect(left, rect.top() + 37, width, 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            painter.fontMetrics().elidedText(
                date, Qt.TextElideMode.ElideRight, width
            ),
        )
        painter.restore()

    @staticmethod
    def _split_text(value: object) -> tuple[str, str]:
        text = str(value or "")
        title, _separator, date = text.partition("\n")
        return title, date

    def _paint_thumbnail(
        self,
        painter: QPainter,
        index: QModelIndex,
        rect: QRect,
        accent: QColor,
        dark: bool,
    ) -> None:
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        painter.save()
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), 3, 3)
        painter.setClipPath(path)
        if isinstance(icon, QIcon) and not icon.isNull():
            dpr = painter.device().devicePixelRatioF()
            painter.drawPixmap(rect, icon.pixmap(QSize(THUMB_WIDTH, THUMB_HEIGHT), dpr))
            if dark:
                painter.fillRect(rect, QColor(27, 26, 25, 58))
        else:
            placeholder = QColor(accent)
            placeholder.setAlpha(26)
            painter.fillRect(rect, placeholder)
            glyph = pixmap("notebook", accent, 26, painter.device().devicePixelRatioF())
            painter.drawPixmap(
                rect.center().x() - glyph.width() // (2 * glyph.devicePixelRatioF()),
                rect.center().y() - glyph.height() // (2 * glyph.devicePixelRatioF()),
                glyph,
            )
        painter.restore()

        border = QColor(255, 255, 255, 56) if dark else QColor(accent)
        if not dark:
            border.setAlpha(60)
        painter.setPen(border)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), 3, 3)
