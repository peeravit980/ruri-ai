"""Keyboard module: Unicode-safe Thai/English typing, clipboard fallback, and hotkeys."""

from keyboard.keys import (
    KeyboardActionResult,
    hotkey,
    press_key,
    resolve_vk,
    type_text,
)

__all__ = [
    "KeyboardActionResult",
    "hotkey",
    "press_key",
    "resolve_vk",
    "type_text",
]
