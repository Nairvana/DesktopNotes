from __future__ import annotations

from enum import Enum


class Tool(str, Enum):
    PEN = "pen"
    HIGHLIGHTER = "highlighter"
    ERASER = "eraser"
    LINE = "line"
    RECT = "rect"
    ELLIPSE = "ellipse"
    ARROW = "arrow"
    TEXT = "text"
    LASER = "laser"

    @property
    def is_freehand(self) -> bool:
        return self in {Tool.PEN, Tool.HIGHLIGHTER, Tool.ERASER}

    @property
    def is_shape(self) -> bool:
        return self in {Tool.LINE, Tool.RECT, Tool.ELLIPSE, Tool.ARROW}

    @property
    def is_persistent(self) -> bool:
        return self is not Tool.LASER

    @property
    def uses_width(self) -> bool:
        return self is not Tool.TEXT


SHAPE_TOOLS: tuple[Tool, ...] = (Tool.LINE, Tool.RECT, Tool.ELLIPSE, Tool.ARROW)

WIDTH_RANGES: dict[Tool, tuple[int, int]] = {
    Tool.PEN: (1, 30),
    Tool.HIGHLIGHTER: (6, 60),
    Tool.ERASER: (4, 80),
    Tool.LINE: (1, 20),
    Tool.RECT: (1, 20),
    Tool.ELLIPSE: (1, 20),
    Tool.ARROW: (1, 20),
    Tool.TEXT: (1, 12),
    Tool.LASER: (2, 30),
}


def width_range(tool: Tool) -> tuple[int, int]:
    return WIDTH_RANGES.get(tool, (1, 30))
