"""Arms module: DPI-aware Windows mouse control via Win32 SendInput with Dry-Run support."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import sys
import time
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

from eyes.dpi import get_virtual_screen_bounds

# Input types
INPUT_MOUSE = 0

# Mouse event flags
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000

WHEEL_DELTA = 120

MouseButton = Literal["left", "right", "middle"]
DragButton = Literal["left", "right"]

_BUTTON_FLAGS: dict[str, tuple[int, int]] = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("_union",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_union", _INPUT_UNION),
    ]


_CONFIGURED = False


def _configure_win32_apis() -> None:
    global _CONFIGURED
    if _CONFIGURED or sys.platform != "win32":
        return

    user32 = ctypes.windll.user32
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT

    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    _CONFIGURED = True


class MouseActionResult(BaseModel):
    """Structured result describing a performed (or dry-run) mouse action."""

    action: str
    dry_run: bool
    x: int | None = None
    y: int | None = None
    end_x: int | None = None
    end_y: int | None = None
    button: str | None = None
    clicks: int | None = None
    delta_x: int | None = None
    delta_y: int | None = None
    timestamp_utc: str
    message: str


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_coordinates(x: int, y: int, bounds: dict[str, int]) -> tuple[int, int]:
    left = int(bounds["left"])
    top = int(bounds["top"])
    width = int(bounds["width"])
    height = int(bounds["height"])

    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid virtual screen bounds: {bounds}")

    right = left + width
    bottom = top + height
    if not (left <= x < right and top <= y < bottom):
        raise ValueError(
            f"Coordinates ({x}, {y}) are outside virtual screen bounds "
            f"[{left}, {right}) x [{top}, {bottom})."
        )

    norm_x = round(((x - left) * 65535) / max(width - 1, 1))
    norm_y = round(((y - top) * 65535) / max(height - 1, 1))
    return int(norm_x), int(norm_y)


def _make_mouse_input(dx: int = 0, dy: int = 0, mouse_data: int = 0, flags: int = 0) -> INPUT:
    # Convert signed mouseData (e.g. negative wheel deltas) to unsigned 32-bit DWORD.
    return INPUT(
        type=INPUT_MOUSE,
        mi=MOUSEINPUT(
            dx=int(dx),
            dy=int(dy),
            mouseData=int(mouse_data) & 0xFFFFFFFF,
            dwFlags=int(flags),
            time=0,
            dwExtraInfo=0,
        ),
    )


def _send_inputs(inputs: list[INPUT]) -> int:
    """Dispatch a batch of INPUT structs via Win32 SendInput."""
    if sys.platform != "win32":
        raise RuntimeError("Mouse control via SendInput is only supported on Windows.")
    if not inputs:
        return 0

    _configure_win32_apis()
    arr = (INPUT * len(inputs))(*inputs)
    sent = int(ctypes.windll.user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)))
    if sent != len(inputs):
        raise OSError(f"SendInput sent {sent}/{len(inputs)} events (error={ctypes.GetLastError()}).")
    return sent


def get_cursor_position() -> tuple[int, int]:
    """Return the current cursor position in virtual screen coordinates."""
    if sys.platform != "win32":
        return (0, 0)

    _configure_win32_apis()
    pt = wintypes.POINT()
    if not ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
        return (0, 0)
    return (int(pt.x), int(pt.y))


def move(x: int, y: int, *, dry_run: bool = False) -> MouseActionResult:
    """Move the cursor to virtual screen coordinates (x, y)."""
    bounds = get_virtual_screen_bounds()
    norm_x, norm_y = _normalize_coordinates(int(x), int(y), bounds)

    if dry_run:
        from safety import get_safety_controller

        get_safety_controller().check_and_log("arms", "move", dry_run=True, details=f"({int(x)}, {int(y)})")
        return MouseActionResult(
            action="move",
            dry_run=True,
            x=int(x),
            y=int(y),
            timestamp_utc=_now_utc(),
            message=f"[DRY-RUN] move -> ({int(x)}, {int(y)}) [norm=({norm_x}, {norm_y})]",
        )

    from safety import get_safety_controller

    get_safety_controller().check_and_log("arms", "move", dry_run=False, details=f"({int(x)}, {int(y)})")

    flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
    _send_inputs([_make_mouse_input(dx=norm_x, dy=norm_y, flags=flags)])
    return MouseActionResult(
        action="move",
        dry_run=False,
        x=int(x),
        y=int(y),
        timestamp_utc=_now_utc(),
        message=f"move -> ({int(x)}, {int(y)})",
    )


def click(
    x: int,
    y: int,
    *,
    button: MouseButton = "left",
    clicks: int = 1,
    interval_s: float = 0.05,
    dry_run: bool = False,
) -> MouseActionResult:
    """Move to (x, y) and perform one or more mouse clicks."""
    if button not in _BUTTON_FLAGS:
        raise ValueError(f"Unsupported mouse button: {button!r}. Expected one of {tuple(_BUTTON_FLAGS)}.")
    if clicks < 1:
        raise ValueError(f"clicks must be >= 1, got {clicks}.")

    bounds = get_virtual_screen_bounds()
    norm_x, norm_y = _normalize_coordinates(int(x), int(y), bounds)

    if dry_run:
        from safety import get_safety_controller

        get_safety_controller().check_and_log(
            "arms",
            "click",
            dry_run=True,
            details=f"{button} x{int(clicks)} at ({int(x)}, {int(y)})",
        )
        return MouseActionResult(
            action="click",
            dry_run=True,
            x=int(x),
            y=int(y),
            button=button,
            clicks=int(clicks),
            timestamp_utc=_now_utc(),
            message=f"[DRY-RUN] click {button} x{int(clicks)} at ({int(x)}, {int(y)})",
        )

    from safety import get_safety_controller

    get_safety_controller().check_and_log(
        "arms",
        "click",
        dry_run=False,
        details=f"{button} x{int(clicks)} at ({int(x)}, {int(y)})",
    )

    down_flag, up_flag = _BUTTON_FLAGS[button]
    move_flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
    _send_inputs([_make_mouse_input(dx=norm_x, dy=norm_y, flags=move_flags)])

    for idx in range(int(clicks)):
        _send_inputs([_make_mouse_input(flags=down_flag), _make_mouse_input(flags=up_flag)])
        if idx < int(clicks) - 1 and interval_s > 0:
            time.sleep(interval_s)

    return MouseActionResult(
        action="click",
        dry_run=False,
        x=int(x),
        y=int(y),
        button=button,
        clicks=int(clicks),
        timestamp_utc=_now_utc(),
        message=f"click {button} x{int(clicks)} at ({int(x)}, {int(y)})",
    )


def drag(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    *,
    button: DragButton = "left",
    steps: int = 12,
    duration_s: float = 0.2,
    dry_run: bool = False,
) -> MouseActionResult:
    """Press button at (x1, y1), smoothly drag to (x2, y2), and release."""
    if button not in ("left", "right"):
        raise ValueError(f"Unsupported drag button: {button!r}. Expected 'left' or 'right'.")
    if steps < 1:
        raise ValueError(f"steps must be >= 1, got {steps}.")

    bounds = get_virtual_screen_bounds()
    start_nx, start_ny = _normalize_coordinates(int(x1), int(y1), bounds)
    _normalize_coordinates(int(x2), int(y2), bounds)

    if dry_run:
        from safety import get_safety_controller

        get_safety_controller().check_and_log(
            "arms",
            "drag",
            dry_run=True,
            details=f"{button} ({int(x1)}, {int(y1)}) -> ({int(x2)}, {int(y2)})",
        )
        return MouseActionResult(
            action="drag",
            dry_run=True,
            x=int(x1),
            y=int(y1),
            end_x=int(x2),
            end_y=int(y2),
            button=button,
            timestamp_utc=_now_utc(),
            message=f"[DRY-RUN] drag {button} ({int(x1)}, {int(y1)}) -> ({int(x2)}, {int(y2)}) [{int(steps)} steps]",
        )

    from safety import get_safety_controller

    get_safety_controller().check_and_log(
        "arms",
        "drag",
        dry_run=False,
        details=f"{button} ({int(x1)}, {int(y1)}) -> ({int(x2)}, {int(y2)})",
    )

    down_flag, up_flag = _BUTTON_FLAGS[button]
    move_flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK

    _send_inputs([_make_mouse_input(dx=start_nx, dy=start_ny, flags=move_flags)])
    _send_inputs([_make_mouse_input(flags=down_flag)])

    step_delay = duration_s / int(steps) if duration_s > 0 else 0.0
    try:
        for step in range(1, int(steps) + 1):
            t = step / int(steps)
            cur_x = round(int(x1) + (int(x2) - int(x1)) * t)
            cur_y = round(int(y1) + (int(y2) - int(y1)) * t)
            nx, ny = _normalize_coordinates(cur_x, cur_y, bounds)
            _send_inputs([_make_mouse_input(dx=nx, dy=ny, flags=move_flags)])
            if step_delay > 0:
                time.sleep(step_delay)
    finally:
        _send_inputs([_make_mouse_input(flags=up_flag)])

    return MouseActionResult(
        action="drag",
        dry_run=False,
        x=int(x1),
        y=int(y1),
        end_x=int(x2),
        end_y=int(y2),
        button=button,
        timestamp_utc=_now_utc(),
        message=f"drag {button} ({int(x1)}, {int(y1)}) -> ({int(x2)}, {int(y2)})",
    )


def scroll(
    dy: int = 0,
    dx: int = 0,
    *,
    x: int | None = None,
    y: int | None = None,
    dry_run: bool = False,
) -> MouseActionResult:
    """Scroll vertically (dy notches, +up/-down) and/or horizontally (dx notches, +right/-left)."""
    if (x is None) != (y is None):
        raise ValueError("Provide both x and y, or neither.")

    move_norm: tuple[int, int] | None = None
    if x is not None and y is not None:
        bounds = get_virtual_screen_bounds()
        move_norm = _normalize_coordinates(int(x), int(y), bounds)

    if dry_run:
        from safety import get_safety_controller

        get_safety_controller().check_and_log("arms", "scroll", dry_run=True, details=f"dy={int(dy)} dx={int(dx)}")
        at_msg = f" at ({int(x)}, {int(y)})" if (x is not None and y is not None) else ""
        return MouseActionResult(
            action="scroll",
            dry_run=True,
            x=int(x) if x is not None else None,
            y=int(y) if y is not None else None,
            delta_x=int(dx),
            delta_y=int(dy),
            timestamp_utc=_now_utc(),
            message=f"[DRY-RUN] scroll dy={int(dy)} dx={int(dx)}{at_msg}",
        )

    from safety import get_safety_controller

    get_safety_controller().check_and_log("arms", "scroll", dry_run=False, details=f"dy={int(dy)} dx={int(dx)}")

    events: list[INPUT] = []
    if move_norm is not None:
        move_flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
        events.append(_make_mouse_input(dx=move_norm[0], dy=move_norm[1], flags=move_flags))
    if int(dy) != 0:
        events.append(_make_mouse_input(mouse_data=int(dy) * WHEEL_DELTA, flags=MOUSEEVENTF_WHEEL))
    if int(dx) != 0:
        events.append(_make_mouse_input(mouse_data=int(dx) * WHEEL_DELTA, flags=MOUSEEVENTF_HWHEEL))

    if events:
        _send_inputs(events)

    at_msg = f" at ({int(x)}, {int(y)})" if (x is not None and y is not None) else ""
    return MouseActionResult(
        action="scroll",
        dry_run=False,
        x=int(x) if x is not None else None,
        y=int(y) if y is not None else None,
        delta_x=int(dx),
        delta_y=int(dy),
        timestamp_utc=_now_utc(),
        message=f"scroll dy={int(dy)} dx={int(dx)}{at_msg}",
    )
