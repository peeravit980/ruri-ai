"""DPI awareness and virtual screen coordinate helpers for Windows."""

from __future__ import annotations

import ctypes
import sys

# Windows DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = (DPI_AWARENESS_CONTEXT)-4
_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
_PROCESS_PER_MONITOR_DPI_AWARE = 2

# GetSystemMetrics constants for the virtual screen
_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79


def enable_dpi_awareness() -> str:
    """Enable per-monitor DPI awareness so screenshot, UI tree, and mouse coordinates match.

    Returns a short string describing the active DPI awareness mode.
    """
    if sys.platform != "win32":
        return "non-windows"

    user32 = ctypes.windll.user32

    try:
        fn = user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = ctypes.c_bool
        if fn(_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
            return "per-monitor-v2"
    except (AttributeError, OSError):
        pass

    try:
        shcore = ctypes.windll.shcore
        hr = shcore.SetProcessDpiAwareness(_PROCESS_PER_MONITOR_DPI_AWARE)
        # S_OK (0) or E_ACCESSDENIED (already set: 0x80070005)
        if hr in (0, -2147024891):
            return "per-monitor-v1"
    except (AttributeError, OSError):
        pass

    try:
        if user32.SetProcessDPIAware():
            return "system-dpi-aware"
    except (AttributeError, OSError):
        pass

    return "unaware"


def get_virtual_screen_bounds() -> dict[str, int]:
    """Return the bounding rectangle covering all connected monitors."""
    if sys.platform != "win32":
        return {"left": 0, "top": 0, "width": 0, "height": 0}

    user32 = ctypes.windll.user32
    return {
        "left": int(user32.GetSystemMetrics(_SM_XVIRTUALSCREEN)),
        "top": int(user32.GetSystemMetrics(_SM_YVIRTUALSCREEN)),
        "width": int(user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN)),
        "height": int(user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN)),
    }


def get_dpi_for_window(hwnd: int) -> int:
    """Return the DPI value for a window handle, falling back to 96."""
    if sys.platform != "win32" or not hwnd:
        return 96

    try:
        fn = ctypes.windll.user32.GetDpiForWindow
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = ctypes.c_uint
        dpi = int(fn(ctypes.c_void_p(hwnd)))
        return dpi if dpi > 0 else 96
    except (AttributeError, OSError):
        return 96
