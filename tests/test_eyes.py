"""Unit and read-only smoke tests for Phase 1: eyes module."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from eyes import (
    UIElementNode,
    WindowInfo,
    capture_region,
    capture_screen,
    enable_dpi_awareness,
    get_virtual_screen_bounds,
    inspect_ui_tree,
    list_monitors,
    list_windows,
    get_active_window,
)


def test_enable_dpi_awareness() -> None:
    mode = enable_dpi_awareness()
    assert mode in {
        "per-monitor-v2",
        "per-monitor-v1",
        "system-dpi-aware",
        "unaware",
        "non-windows",
    }


def test_virtual_screen_bounds() -> None:
    bounds = get_virtual_screen_bounds()
    assert set(bounds.keys()) == {"left", "top", "width", "height"}
    assert bounds["width"] > 0
    assert bounds["height"] > 0


def test_list_monitors() -> None:
    monitors = list_monitors()
    assert len(monitors) >= 2  # index 0 = all monitors, index 1 = primary monitor
    assert monitors[0].index == 0
    assert monitors[1].width > 0
    assert monitors[1].height > 0


def test_capture_screen_saves_png(tmp_path: Path) -> None:
    out_file = tmp_path / "screen.png"
    result = capture_screen(monitor_index=1, save_path=out_file, as_base64=False)
    assert out_file.exists()
    data = out_file.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert result.width > 0
    assert result.height > 0
    assert result.saved_path == str(out_file)
    assert result.base64_png is None


def test_capture_region_validation() -> None:
    with pytest.raises(ValueError):
        capture_region(0, 0, 0, 100)
    with pytest.raises(ValueError):
        capture_region(0, 0, 100, -5)

    monitors = list_monitors()
    primary = monitors[1]
    result = capture_region(primary.left, primary.top, 100, 100, as_base64=True)
    assert result.width == 100
    assert result.height == 100
    assert result.base64_png is not None
    raw = base64.b64decode(result.base64_png)
    assert raw.startswith(b"\x89PNG\r\n\x1a\n")


def test_list_windows_and_active_window() -> None:
    windows = list_windows()
    assert isinstance(windows, list)
    for win in windows:
        assert isinstance(win, WindowInfo)
        assert len(win.bbox) == 4
        assert win.title.strip() != ""

    active = get_active_window()
    if active is not None:
        assert isinstance(active, WindowInfo)
        assert active.is_active is True
        assert len(active.bbox) == 4


def test_inspect_ui_tree_smoke() -> None:
    tree = inspect_ui_tree(max_depth=2, max_nodes=30)
    if tree is not None:
        assert isinstance(tree, UIElementNode)
        assert len(tree.bbox) == 4
