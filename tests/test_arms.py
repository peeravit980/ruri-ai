"""Non-intrusive unit tests for Phase 2: arms mouse control module."""

from __future__ import annotations

import ctypes

import pytest

import arms.mouse as mouse_mod
from arms import (
    MouseActionResult,
    click,
    drag,
    get_cursor_position,
    move,
    scroll,
)


def test_input_struct_size() -> None:
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(mouse_mod.INPUT) == expected


def test_normalize_coordinates_and_bounds() -> None:
    primary = {"left": 0, "top": 0, "width": 1920, "height": 1080}
    assert mouse_mod._normalize_coordinates(0, 0, primary) == (0, 0)
    assert mouse_mod._normalize_coordinates(1919, 1079, primary) == (65535, 65535)

    multi = {"left": -1920, "top": 0, "width": 3840, "height": 1080}
    assert mouse_mod._normalize_coordinates(-1920, 0, multi) == (0, 0)
    assert mouse_mod._normalize_coordinates(1919, 1079, multi) == (65535, 65535)

    with pytest.raises(ValueError):
        mouse_mod._normalize_coordinates(-1, 100, primary)
    with pytest.raises(ValueError):
        mouse_mod._normalize_coordinates(1920, 100, primary)
    with pytest.raises(ValueError):
        mouse_mod._normalize_coordinates(100, 1080, primary)


def test_dry_run_actions() -> None:
    r_move = move(10, 20, dry_run=True)
    assert isinstance(r_move, MouseActionResult)
    assert r_move.dry_run is True
    assert r_move.action == "move"

    r_click = click(10, 20, button="right", clicks=2, dry_run=True)
    assert r_click.dry_run is True
    assert r_click.button == "right"
    assert r_click.clicks == 2

    r_drag = drag(10, 20, 100, 120, button="left", steps=5, dry_run=True)
    assert r_drag.dry_run is True
    assert (r_drag.end_x, r_drag.end_y) == (100, 120)

    r_scroll = scroll(dy=-3, dx=1, x=50, y=50, dry_run=True)
    assert r_scroll.dry_run is True
    assert (r_scroll.delta_y, r_scroll.delta_x) == (-3, 1)


def test_mocked_send_input_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    dispatched: list[mouse_mod.INPUT] = []

    def _fake_send(inputs: list[mouse_mod.INPUT]) -> int:
        dispatched.extend(inputs)
        return len(inputs)

    monkeypatch.setattr(mouse_mod, "_send_inputs", _fake_send)
    monkeypatch.setattr(
        mouse_mod,
        "get_virtual_screen_bounds",
        lambda: {"left": 0, "top": 0, "width": 1000, "height": 1000},
    )

    # Move
    dispatched.clear()
    move(500, 500, dry_run=False)
    assert len(dispatched) == 1
    assert dispatched[0].mi.dwFlags == (
        mouse_mod.MOUSEEVENTF_MOVE | mouse_mod.MOUSEEVENTF_ABSOLUTE | mouse_mod.MOUSEEVENTF_VIRTUALDESK
    )

    # Double click left
    dispatched.clear()
    click(100, 200, button="left", clicks=2, interval_s=0.0, dry_run=False)
    flags = [ev.mi.dwFlags for ev in dispatched]
    assert flags[0] == (
        mouse_mod.MOUSEEVENTF_MOVE | mouse_mod.MOUSEEVENTF_ABSOLUTE | mouse_mod.MOUSEEVENTF_VIRTUALDESK
    )
    assert flags[1:] == [
        mouse_mod.MOUSEEVENTF_LEFTDOWN,
        mouse_mod.MOUSEEVENTF_LEFTUP,
        mouse_mod.MOUSEEVENTF_LEFTDOWN,
        mouse_mod.MOUSEEVENTF_LEFTUP,
    ]

    # Drag
    dispatched.clear()
    drag(100, 100, 200, 200, button="left", steps=3, duration_s=0.0, dry_run=False)
    flags = [ev.mi.dwFlags for ev in dispatched]
    assert mouse_mod.MOUSEEVENTF_LEFTDOWN in flags
    assert flags[-1] == mouse_mod.MOUSEEVENTF_LEFTUP
    assert len(flags) == 1 + 1 + 3 + 1  # start move + down + 3 steps + up

    # Scroll vertical & horizontal
    dispatched.clear()
    scroll(dy=-2, dx=1, x=100, y=100, dry_run=False)
    assert len(dispatched) == 3
    assert dispatched[1].mi.dwFlags == mouse_mod.MOUSEEVENTF_WHEEL
    assert ctypes.c_int32(dispatched[1].mi.mouseData).value == -2 * mouse_mod.WHEEL_DELTA
    assert dispatched[2].mi.dwFlags == mouse_mod.MOUSEEVENTF_HWHEEL
    assert ctypes.c_int32(dispatched[2].mi.mouseData).value == 1 * mouse_mod.WHEEL_DELTA


def test_get_cursor_position() -> None:
    x, y = get_cursor_position()
    assert isinstance(x, int)
    assert isinstance(y, int)
