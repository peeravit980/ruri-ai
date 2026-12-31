"""Read-only Windows enumeration and active window inspection via Win32 ctypes."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import sys

from pydantic import BaseModel

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

_CONFIGURED = False


def _configure_win32_apis() -> None:
    """Declare explicit argtypes/restype for 64-bit safe Win32 handle passing."""
    global _CONFIGURED
    if _CONFIGURED or sys.platform != "win32":
        return

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND

    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL

    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL

    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int

    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int

    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int

    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL

    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    user32.EnumWindows.argtypes = [_ENUM_WINDOWS_PROC, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE

    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    _CONFIGURED = True


class WindowInfo(BaseModel):
    """Metadata describing a top-level Windows window."""

    hwnd: int
    title: str
    class_name: str
    pid: int
    process_name: str
    bbox: tuple[int, int, int, int]
    is_visible: bool
    is_minimized: bool
    is_active: bool


def _get_process_name(pid: int) -> str:
    if pid <= 0:
        return ""

    _configure_win32_apis()
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""

    try:
        buf_size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(buf_size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _read_window_info(hwnd: int, active_hwnd: int) -> WindowInfo:
    _configure_win32_apis()
    user32 = ctypes.windll.user32
    hwnd_val = wintypes.HWND(hwnd)

    title_len = int(user32.GetWindowTextLengthW(hwnd_val))
    title_buf = ctypes.create_unicode_buffer(title_len + 1)
    user32.GetWindowTextW(hwnd_val, title_buf, title_len + 1)

    class_buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd_val, class_buf, 256)

    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd_val, ctypes.byref(rect))

    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd_val, ctypes.byref(pid))

    return WindowInfo(
        hwnd=int(hwnd),
        title=title_buf.value,
        class_name=class_buf.value,
        pid=int(pid.value),
        process_name=_get_process_name(int(pid.value)),
        bbox=(int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)),
        is_visible=bool(user32.IsWindowVisible(hwnd_val)),
        is_minimized=bool(user32.IsIconic(hwnd_val)),
        is_active=(int(hwnd) == int(active_hwnd)),
    )


def list_windows(include_empty_titles: bool = False, visible_only: bool = True) -> list[WindowInfo]:
    """Enumerate top-level windows."""
    if sys.platform != "win32":
        return []

    _configure_win32_apis()
    user32 = ctypes.windll.user32
    active_hwnd = int(user32.GetForegroundWindow() or 0)
    results: list[WindowInfo] = []

    def _callback(hwnd: int, _lparam: int) -> bool:
        if visible_only and not user32.IsWindowVisible(wintypes.HWND(hwnd)):
            return True
        info = _read_window_info(int(hwnd), active_hwnd)
        if not include_empty_titles and not info.title.strip():
            return True
        results.append(info)
        return True

    user32.EnumWindows(_ENUM_WINDOWS_PROC(_callback), 0)
    return results


def get_active_window() -> WindowInfo | None:
    """Return metadata for the currently focused foreground window, if any."""
    if sys.platform != "win32":
        return None

    _configure_win32_apis()
    user32 = ctypes.windll.user32
    hwnd = int(user32.GetForegroundWindow() or 0)
    if hwnd == 0:
        return None
    return _read_window_info(hwnd, hwnd)


def find_windows(
    title_contains: str | None = None,
    process_name: str | None = None,
) -> list[WindowInfo]:
    """Find visible top-level windows matching optional title and/or process filters."""
    title_needle = title_contains.casefold() if title_contains else None
    proc_needle = process_name.casefold() if process_name else None

    matches: list[WindowInfo] = []
    for win in list_windows(include_empty_titles=False, visible_only=True):
        if title_needle and title_needle not in win.title.casefold():
            continue
        if proc_needle and proc_needle not in win.process_name.casefold():
            continue
        matches.append(win)
    return matches
