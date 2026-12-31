"""Eyes module: DPI-aware screen capture, window discovery, UI Automation, and file discovery."""

from eyes.capture import CaptureResult, MonitorInfo, capture_region, capture_screen, list_monitors
from eyes.dpi import enable_dpi_awareness, get_dpi_for_window, get_virtual_screen_bounds
from eyes.files import (
    DriveInfo,
    FileEntry,
    FileSearchResult,
    get_quick_locations,
    list_directory,
    list_drives,
    search_files,
)
from eyes.ui_tree import UIElementNode, inspect_ui_tree
from eyes.windows import WindowInfo, find_windows, get_active_window, list_windows

__all__ = [
    "CaptureResult",
    "DriveInfo",
    "FileEntry",
    "FileSearchResult",
    "MonitorInfo",
    "UIElementNode",
    "WindowInfo",
    "capture_region",
    "capture_screen",
    "enable_dpi_awareness",
    "find_windows",
    "get_active_window",
    "get_dpi_for_window",
    "get_quick_locations",
    "get_virtual_screen_bounds",
    "inspect_ui_tree",
    "list_directory",
    "list_drives",
    "list_monitors",
    "list_windows",
    "search_files",
]
