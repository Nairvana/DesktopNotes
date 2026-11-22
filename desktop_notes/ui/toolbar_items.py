"""Orderable items of the desktop annotation toolbar."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass

ORDER_SETTING = "annotation/toolbar_order"


@dataclass(frozen=True, slots=True)
class ToolbarItem:
    key: str
    icon: str
    label: str
    group: str


TOOLBAR_ITEMS: tuple[ToolbarItem, ...] = (
    ToolbarItem("pen", "pen", "Pen", "tools"),
    ToolbarItem("highlighter", "highlighter", "Highlighter", "tools"),
    ToolbarItem("eraser", "eraser", "Eraser", "tools"),
    ToolbarItem("line", "line", "Line", "tools"),
    ToolbarItem("rect", "rect", "Rectangle", "tools"),
    ToolbarItem("ellipse", "ellipse", "Ellipse", "tools"),
    ToolbarItem("arrow", "arrow", "Arrow", "tools"),
    ToolbarItem("text", "text", "Text", "tools"),
    ToolbarItem("laser", "laser", "Laser", "tools"),
    ToolbarItem("color", "", "Color", "style"),
    ToolbarItem("width", "", "Width", "style"),
    ToolbarItem("undo", "undo", "Undo", "edit"),
    ToolbarItem("redo", "redo", "Redo", "edit"),
    ToolbarItem("clear", "trash", "Clear", "edit"),
    ToolbarItem("select", "select", "Save selected area", "capture"),
    ToolbarItem("save", "save", "Save to notebook", "capture"),
    ToolbarItem("freeze", "camera", "Freeze Screen", "capture"),
    ToolbarItem("click_through", "click_through", "Click-through", "utility"),
    ToolbarItem("notebook", "notebook", "Notebook", "utility"),
    ToolbarItem("settings", "settings", "Settings", "utility"),
    ToolbarItem("hide", "hide", "Hide", "utility"),
)

ITEMS_BY_KEY = {item.key: item for item in TOOLBAR_ITEMS}
DEFAULT_TOOLBAR_ORDER = tuple(item.key for item in TOOLBAR_ITEMS)


def parse_toolbar_order(value: str | Iterable[str] | None) -> list[str]:
    """Return the enabled keys in order; unset values fall back to all items."""
    if value is None:
        return list(DEFAULT_TOOLBAR_ORDER)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return list(DEFAULT_TOOLBAR_ORDER)
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            data = text.split(",")
        raw: Iterable[str] = data if isinstance(data, list) else ()
    else:
        raw = value
    order: list[str] = []
    seen: set[str] = set()
    for entry in raw:
        key = str(entry).strip()
        if key in ITEMS_BY_KEY and key not in seen:
            order.append(key)
            seen.add(key)
    return order


def serialize_toolbar_order(order: Iterable[str]) -> str:
    keys = [key for key in order if key in ITEMS_BY_KEY]
    return json.dumps(keys)