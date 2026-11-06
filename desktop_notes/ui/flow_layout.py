"""A compact flow layout that wraps widgets onto new rows."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget


class FlowLayout(QLayout):
    def __init__(
        self,
        parent: QWidget | None = None,
        hspacing: int = 2,
        vspacing: int = 2,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._hspacing = hspacing
        self._vspacing = vspacing
        self.setContentsMargins(0, 0, 0, 0)

    # ------------------------------------------------------------------ items
    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    # ------------------------------------------------------------------ sizes
    def sizeHint(self) -> QSize:
        margins = self.contentsMargins()
        width = margins.left() + margins.right()
        height = 0
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            hint = item.sizeHint()
            if width > margins.left() + margins.right():
                width += self._hspacing
            width += hint.width()
            height = max(height, hint.height())
        return QSize(width, height + margins.top() + margins.bottom())

    def minimumSize(self) -> QSize:
        margins = self.contentsMargins()
        size = QSize()
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            size = size.expandedTo(item.minimumSize())
        return size + QSize(
            margins.left() + margins.right(),
            margins.top() + margins.bottom(),
        )

    def heightForWidth(self, width: int) -> int:
        return self._layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._layout(rect, test_only=False)

    # ------------------------------------------------------------------ layout
    def _layout(self, rect: QRect, *, test_only: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(
            margins.left(),
            margins.top(),
            -margins.right(),
            -margins.bottom(),
        )
        entries: list[tuple[QLayoutItem, QSize, bool]] = []
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            entries.append(
                (item, item.sizeHint(), self._is_separator(widget))
            )
        if not entries:
            return margins.top() + margins.bottom()

        rows: list[list[tuple[QLayoutItem, QSize, bool]]] = []
        row: list[tuple[QLayoutItem, QSize, bool]] = []
        row_width = 0
        for item, hint, separator in entries:
            spacing = self._hspacing if row else 0
            if row and row_width + spacing + hint.width() > area.width():
                rows.append(row)
                row = []
                row_width = 0
                spacing = 0
            row.append((item, hint, separator))
            row_width += spacing + hint.width()
        if row:
            rows.append(row)

        rows = [self._trim_separators(value) for value in rows]
        rows = [value for value in rows if value]

        content_height = 0
        for row in rows:
            content_height += max(hint.height() for _item, hint, _sep in row)
        content_height += self._vspacing * max(0, len(rows) - 1)
        if test_only:
            return content_height + margins.top() + margins.bottom()

        y = area.y()
        if area.height() > content_height:
            y += (area.height() - content_height) // 2
        for row in rows:
            row_height = max(hint.height() for _item, hint, _sep in row)
            x = area.x()
            for item, hint, _separator in row:
                item.setGeometry(
                    QRect(
                        QPoint(x, y + (row_height - hint.height()) // 2),
                        hint,
                    )
                )
                x += hint.width() + self._hspacing
            y += row_height + self._vspacing
        return content_height + margins.top() + margins.bottom()

    @staticmethod
    def _is_separator(widget: QWidget | None) -> bool:
        return widget is not None and bool(widget.property("flowSeparator"))

    @staticmethod
    def _trim_separators(
        row: list[tuple[QLayoutItem, QSize, bool]],
    ) -> list[tuple[QLayoutItem, QSize, bool]]:
        while row and row[0][2]:
            row.pop(0)
        while row and row[-1][2]:
            row.pop()
        return row
