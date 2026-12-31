"""Keyboard module: Unicode-safe Thai/English typing, clipboard fallback, special keys, and hotkeys."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import sys
import time
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

from arms.mouse import INPUT, KEYBDINPUT, _send_inputs

# Input type & keyboard flags
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

# Clipboard constants
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

TypingMethod = Literal["unicode", "clipboard"]

_KEY_MAP: dict[str, int] = {
    # Modifiers
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "menu": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "lwin": 0x5B,
    "rwin": 0x5C,
    # Control / navigation
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "bs": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "ins": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pgup": 0x21,
    "pagedown": 0x22,
    "pgdn": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "capslock": 0x14,
}

for _i in range(1, 13):
    _KEY_MAP[f"f{_i}"] = 0x6F + _i  # F1=0x70 .. F12=0x7B

_EXTENDED_VKS = {
    0x21,  # pageup
    0x22,  # pagedown
    0x23,  # end
    0x24,  # home
    0x25,  # left
    0x26,  # up
    0x27,  # right
    0x28,  # down
    0x2D,  # insert
    0x2E,  # delete
    0x5B,  # lwin
    0x5C,  # rwin
}

_CLIP_CONFIGURED = False


def _configure_clipboard_apis() -> None:
    global _CLIP_CONFIGURED
    if _CLIP_CONFIGURED or sys.platform != "win32":
        return

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL

    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL

    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE

    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p

    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p

    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p

    _CLIP_CONFIGURED = True


class KeyboardActionResult(BaseModel):
    """Structured result for a performed (or dry-run) keyboard action.

    Never stores raw typed text to prevent accidental secret leakage in logs.
    """

    action: str
    dry_run: bool
    text_length: int | None = None
    method: str | None = None
    keys: list[str] | None = None
    timestamp_utc: str
    message: str


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_vk(key: str) -> int:
    """Resolve a human-readable key name to a Windows Virtual-Key (VK) code."""
    normalized = key.strip().lower()
    if not normalized:
        raise ValueError("Key name must not be empty.")

    if normalized in _KEY_MAP:
        return _KEY_MAP[normalized]

    if len(normalized) == 1:
        ch = normalized
        if "a" <= ch <= "z":
            return ord(ch.upper())
        if "0" <= ch <= "9":
            return ord(ch)

    raise ValueError(f"Unsupported key name: {key!r}")


def _make_vk_input(vk: int, *, key_up: bool = False) -> INPUT:
    flags = KEYEVENTF_KEYUP if key_up else 0
    if vk in _EXTENDED_VKS:
        flags |= KEYEVENTF_EXTENDEDKEY
    return INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=int(vk), wScan=0, dwFlags=flags, time=0, dwExtraInfo=0),
    )


def _make_unicode_input(code_unit: int, *, key_up: bool = False) -> INPUT:
    flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if key_up else 0)
    return INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=0, wScan=int(code_unit) & 0xFFFF, dwFlags=flags, time=0, dwExtraInfo=0),
    )


def _get_clipboard_text() -> str | None:
    """Read plain Unicode text from the Windows clipboard, or None if unavailable."""
    if sys.platform != "win32":
        return None
    _configure_clipboard_apis()
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    if not user32.OpenClipboard(None):
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _set_clipboard_text(text: str) -> None:
    """Write Unicode text to the Windows clipboard."""
    if sys.platform != "win32":
        raise RuntimeError("Clipboard fallback is only supported on Windows.")
    _configure_clipboard_apis()
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    raw = (text + "\x00").encode("utf-16-le")
    h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(raw))
    if not h_mem:
        raise MemoryError("GlobalAlloc failed for clipboard text.")

    ptr = kernel32.GlobalLock(h_mem)
    if not ptr:
        kernel32.GlobalFree(h_mem)
        raise MemoryError("GlobalLock failed for clipboard text.")
    try:
        ctypes.memmove(ptr, raw, len(raw))
    finally:
        kernel32.GlobalUnlock(h_mem)

    if not user32.OpenClipboard(None):
        kernel32.GlobalFree(h_mem)
        raise OSError("OpenClipboard failed.")

    try:
        if not user32.EmptyClipboard():
            kernel32.GlobalFree(h_mem)
            raise OSError("EmptyClipboard failed.")
        if not user32.SetClipboardData(CF_UNICODETEXT, h_mem):
            kernel32.GlobalFree(h_mem)
            raise OSError("SetClipboardData failed.")
        # On success, the OS owns h_mem.
    finally:
        user32.CloseClipboard()


def _build_unicode_events(text: str) -> list[INPUT]:
    """Convert text into SendInput events (UTF-16LE code units + VK_RETURN for newlines)."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    events: list[INPUT] = []
    vk_return = _KEY_MAP["enter"]

    for ch in normalized:
        if ch == "\n":
            events.append(_make_vk_input(vk_return, key_up=False))
            events.append(_make_vk_input(vk_return, key_up=True))
            continue

        utf16_bytes = ch.encode("utf-16-le")
        for idx in range(0, len(utf16_bytes), 2):
            unit = int.from_bytes(utf16_bytes[idx : idx + 2], byteorder="little")
            events.append(_make_unicode_input(unit, key_up=False))
            events.append(_make_unicode_input(unit, key_up=True))
    return events


def type_text(
    text: str,
    *,
    method: TypingMethod = "unicode",
    interval_s: float = 0.0,
    restore_clipboard: bool = True,
    dry_run: bool = False,
) -> KeyboardActionResult:
    """Type Thai/English/Unicode text safely via KEYEVENTF_UNICODE or clipboard paste fallback."""
    if method not in ("unicode", "clipboard"):
        raise ValueError(f"Unsupported typing method: {method!r}. Expected 'unicode' or 'clipboard'.")

    text_len = len(text)
    if dry_run:
        from safety import get_safety_controller

        get_safety_controller().check_and_log(
            "keyboard",
            "type_text",
            dry_run=True,
            details=f"length={text_len}, method={method}",
        )
        return KeyboardActionResult(
            action="type_text",
            dry_run=True,
            text_length=text_len,
            method=method,
            timestamp_utc=_now_utc(),
            message=f"[DRY-RUN] type_text (length={text_len}, method={method})",
        )

    from safety import get_safety_controller

    get_safety_controller().check_and_log(
        "keyboard",
        "type_text",
        dry_run=False,
        details=f"length={text_len}, method={method}",
    )

    if text_len == 0:
        return KeyboardActionResult(
            action="type_text",
            dry_run=False,
            text_length=0,
            method=method,
            timestamp_utc=_now_utc(),
            message="type_text (length=0, skipped)",
        )

    if method == "unicode":
        events = _build_unicode_events(text)
        if interval_s > 0:
            for idx in range(0, len(events), 2):
                _send_inputs(events[idx : idx + 2])
                time.sleep(interval_s)
        else:
            _send_inputs(events)
    else:
        previous = _get_clipboard_text() if restore_clipboard else None
        try:
            _set_clipboard_text(text)
            hotkey("ctrl", "v", dry_run=False)
            time.sleep(0.05)
        finally:
            if restore_clipboard and previous is not None:
                try:
                    _set_clipboard_text(previous)
                except OSError:
                    pass

    return KeyboardActionResult(
        action="type_text",
        dry_run=False,
        text_length=text_len,
        method=method,
        timestamp_utc=_now_utc(),
        message=f"type_text (length={text_len}, method={method})",
    )


def press_key(
    key: str,
    *,
    presses: int = 1,
    interval_s: float = 0.03,
    dry_run: bool = False,
) -> KeyboardActionResult:
    """Press and release a single key one or more times."""
    if presses < 1:
        raise ValueError(f"presses must be >= 1, got {presses}.")
    vk = resolve_vk(key)
    norm_key = key.strip().lower()

    if dry_run:
        from safety import get_safety_controller

        get_safety_controller().check_and_log(
            "keyboard",
            "press_key",
            dry_run=True,
            details=f"{norm_key} x{int(presses)}",
        )
        return KeyboardActionResult(
            action="press_key",
            dry_run=True,
            keys=[norm_key] * int(presses),
            timestamp_utc=_now_utc(),
            message=f"[DRY-RUN] press_key {norm_key!r} x{int(presses)}",
        )

    from safety import get_safety_controller

    get_safety_controller().check_and_log(
        "keyboard",
        "press_key",
        dry_run=False,
        details=f"{norm_key} x{int(presses)}",
    )

    for idx in range(int(presses)):
        _send_inputs([_make_vk_input(vk, key_up=False), _make_vk_input(vk, key_up=True)])
        if idx < int(presses) - 1 and interval_s > 0:
            time.sleep(interval_s)

    return KeyboardActionResult(
        action="press_key",
        dry_run=False,
        keys=[norm_key] * int(presses),
        timestamp_utc=_now_utc(),
        message=f"press_key {norm_key!r} x{int(presses)}",
    )


def hotkey(*keys: str, dry_run: bool = False) -> KeyboardActionResult:
    """Press a key combination in order and release in reverse order (e.g. 'ctrl', 'c')."""
    if not keys:
        raise ValueError("Provide at least one key for hotkey().")

    norm_keys = [k.strip().lower() for k in keys]
    vks = [resolve_vk(k) for k in norm_keys]
    combo_label = "+".join(norm_keys)

    if dry_run:
        from safety import get_safety_controller

        get_safety_controller().check_and_log(
            "keyboard",
            "hotkey",
            dry_run=True,
            details=combo_label,
        )
        return KeyboardActionResult(
            action="hotkey",
            dry_run=True,
            keys=norm_keys,
            timestamp_utc=_now_utc(),
            message=f"[DRY-RUN] hotkey {combo_label}",
        )

    from safety import get_safety_controller

    get_safety_controller().check_and_log(
        "keyboard",
        "hotkey",
        dry_run=False,
        details=combo_label,
    )

    events = [_make_vk_input(vk, key_up=False) for vk in vks]
    events.extend(_make_vk_input(vk, key_up=True) for vk in reversed(vks))
    _send_inputs(events)

    return KeyboardActionResult(
        action="hotkey",
        dry_run=False,
        keys=norm_keys,
        timestamp_utc=_now_utc(),
        message=f"hotkey {combo_label}",
    )
