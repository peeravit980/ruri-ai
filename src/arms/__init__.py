"""Arms module: DPI-aware mouse control via Win32 SendInput."""

from arms.mouse import (
    MouseActionResult,
    click,
    drag,
    get_cursor_position,
    move,
    scroll,
)

__all__ = [
    "MouseActionResult",
    "click",
    "drag",
    "get_cursor_position",
    "move",
    "scroll",
]
