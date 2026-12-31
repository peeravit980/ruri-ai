"""Non-intrusive unit tests for Phase 3: keyboard control module."""

from __future__ import annotations

import pytest

import keyboard.keys as kb_mod
from arms.mouse import INPUT
from keyboard import KeyboardActionResult, hotkey, press_key, resolve_vk, type_text


def test_resolve_vk_valid_and_invalid() -> None:
    assert resolve_vk("ctrl") == 0x11
    assert resolve_vk("ENTER") == 0x0D
    assert resolve_vk("a") == ord("A")
    assert resolve_vk("5") == ord("5")
    assert resolve_vk("f12") == 0x7B

    with pytest.raises(ValueError):
        resolve_vk("")
    with pytest.raises(ValueError):
        resolve_vk("nonexistent_key")


def test_dry_run_keyboard_actions() -> None:
    secret = "MySecretPass123"
    res_type = type_text(secret, method="unicode", dry_run=True)
    assert isinstance(res_type, KeyboardActionResult)
    assert res_type.dry_run is True
    assert res_type.text_length == len(secret)
    assert secret not in res_type.message

    res_press = press_key("enter", presses=2, dry_run=True)
    assert res_press.dry_run is True
    assert res_press.keys == ["enter", "enter"]

    res_hk = hotkey("ctrl", "shift", "s", dry_run=True)
    assert res_hk.dry_run is True
    assert res_hk.keys == ["ctrl", "shift", "s"]


def test_mocked_type_text_thai_unicode(monkeypatch: pytest.MonkeyPatch) -> None:
    dispatched: list[INPUT] = []

    def _fake_send(inputs: list[INPUT]) -> int:
        dispatched.extend(inputs)
        return len(inputs)

    monkeypatch.setattr(kb_mod, "_send_inputs", _fake_send)

    sample = "ก้\nA"
    res = type_text(sample, method="unicode", dry_run=False)
    assert res.dry_run is False
    assert res.text_length == len(sample)

    # 4 characters: 'ก' (down/up), '้' (down/up), '\n' (VK_RETURN down/up), 'A' (down/up) = 8 events
    assert len(dispatched) == 8

    # First char 'ก' (U+0E01)
    assert dispatched[0].ki.dwFlags == kb_mod.KEYEVENTF_UNICODE
    assert dispatched[0].ki.wScan == ord("ก")
    assert dispatched[1].ki.dwFlags == (kb_mod.KEYEVENTF_UNICODE | kb_mod.KEYEVENTF_KEYUP)

    # Combining tone mark '้' (U+0E49)
    assert dispatched[2].ki.dwFlags == kb_mod.KEYEVENTF_UNICODE
    assert dispatched[2].ki.wScan == ord("้")

    # Newline -> VK_RETURN
    assert dispatched[4].ki.wVk == 0x0D
    assert dispatched[5].ki.wVk == 0x0D
    assert dispatched[5].ki.dwFlags == kb_mod.KEYEVENTF_KEYUP

    # ASCII 'A' -> Unicode scan code
    assert dispatched[6].ki.dwFlags == kb_mod.KEYEVENTF_UNICODE
    assert dispatched[6].ki.wScan == ord("A")


def test_mocked_press_key_and_hotkey(monkeypatch: pytest.MonkeyPatch) -> None:
    dispatched: list[INPUT] = []

    def _fake_send(inputs: list[INPUT]) -> int:
        dispatched.extend(inputs)
        return len(inputs)

    monkeypatch.setattr(kb_mod, "_send_inputs", _fake_send)

    press_key("enter", presses=2, interval_s=0.0, dry_run=False)
    assert len(dispatched) == 4
    assert [ev.ki.wVk for ev in dispatched] == [0x0D, 0x0D, 0x0D, 0x0D]
    assert [ev.ki.dwFlags & kb_mod.KEYEVENTF_KEYUP for ev in dispatched] == [0, 2, 0, 2]

    dispatched.clear()
    hotkey("ctrl", "shift", "s", dry_run=False)
    assert len(dispatched) == 6
    # Press order: ctrl, shift, s; release order: s, shift, ctrl
    assert [ev.ki.wVk for ev in dispatched] == [0x11, 0x10, ord("S"), ord("S"), 0x10, 0x11]
    assert [ev.ki.dwFlags & kb_mod.KEYEVENTF_KEYUP for ev in dispatched] == [0, 0, 0, 2, 2, 2]


def test_mocked_clipboard_fallback_restores(monkeypatch: pytest.MonkeyPatch) -> None:
    clipboard_state = {"text": "OLD_CLIPBOARD"}
    dispatched: list[INPUT] = []

    monkeypatch.setattr(kb_mod, "_get_clipboard_text", lambda: clipboard_state["text"])
    monkeypatch.setattr(kb_mod, "_set_clipboard_text", lambda val: clipboard_state.__setitem__("text", val))
    monkeypatch.setattr(kb_mod, "_send_inputs", lambda inputs: (dispatched.extend(inputs), len(inputs))[1])

    secret = "ทดสอบคลิปบอร์ด"
    res = type_text(secret, method="clipboard", restore_clipboard=True, dry_run=False)
    assert res.method == "clipboard"
    assert secret not in res.message
    # Ctrl+V down & up dispatched
    assert [ev.ki.wVk for ev in dispatched] == [0x11, ord("V"), ord("V"), 0x11]
    # Clipboard restored
    assert clipboard_state["text"] == "OLD_CLIPBOARD"
