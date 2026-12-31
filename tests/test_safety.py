"""Unit tests for Phase 4: safety guard, policy, audit logger, and gate integration."""

from __future__ import annotations

from pathlib import Path

import pytest

import arms.mouse as mouse_mod
import keyboard.keys as kb_mod
from arms import move
from eyes import WindowInfo
from keyboard import press_key
from safety import (
    AuditEntry,
    AuditLogger,
    KillSwitchGuard,
    SafetyBlockedError,
    SafetyController,
    SafetyPolicy,
    get_safety_controller,
    reset_safety_controller,
)


def _make_window(title: str, process_name: str) -> WindowInfo:
    return WindowInfo(
        hwnd=100,
        title=title,
        class_name="TestClass",
        pid=123,
        process_name=process_name,
        bbox=(0, 0, 800, 600),
        is_visible=True,
        is_minimized=False,
        is_active=True,
    )


def test_kill_switch_lock_and_unlock() -> None:
    guard = KillSwitchGuard()
    assert guard.locked is False
    guard.assert_ready()

    guard.trigger("test-emergency")
    assert guard.locked is True
    assert guard.reason == "test-emergency"
    with pytest.raises(SafetyBlockedError):
        guard.assert_ready()

    guard.unlock()
    assert guard.locked is False
    guard.assert_ready()


def test_corner_failsafe_triggers_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    guard = KillSwitchGuard(corner_failsafe_enabled=True, corner_margin_px=2)
    monkeypatch.setattr(mouse_mod, "get_cursor_position", lambda: (0, 0))
    import eyes.dpi as dpi_mod

    monkeypatch.setattr(
        dpi_mod,
        "get_virtual_screen_bounds",
        lambda: {"left": 0, "top": 0, "width": 1920, "height": 1080},
    )

    assert guard.check_corner_failsafe() is True
    assert guard.locked is True
    with pytest.raises(SafetyBlockedError):
        guard.assert_ready()


def test_hard_blocklist_blocks_sensitive_windows() -> None:
    policy = SafetyPolicy()
    blocked_win = _make_window("1Password — Vault", "app.exe")
    dec = policy.evaluate(blocked_win, action="type_text")
    assert dec.allowed is False
    assert "hard-blocklist" in dec.reason

    safe_win = _make_window("Untitled - Notepad", "notepad.exe")
    dec_ok = policy.evaluate(safe_win, action="type_text")
    assert dec_ok.allowed is True


def test_strict_allowlist_mode() -> None:
    policy = SafetyPolicy(require_allowlist=True, allowlist={"notepad.exe"})
    ok_win = _make_window("Untitled - Notepad", "notepad.exe")
    assert policy.evaluate(ok_win, action="click").allowed is True

    other_win = _make_window("Browser", "chrome.exe")
    dec = policy.evaluate(other_win, action="click")
    assert dec.allowed is False
    assert dec.requires_permission is True

    policy.allow_app("chrome.exe")
    assert policy.evaluate(other_win, action="click").allowed is True
    policy.remove_app("chrome.exe")
    assert policy.evaluate(other_win, action="click").allowed is False


def test_see_before_acting_gate() -> None:
    policy = SafetyPolicy(require_recent_see=True, see_ttl_seconds=10.0)
    win = _make_window("Untitled - Notepad", "notepad.exe")

    assert policy.evaluate(win, action="click").allowed is False
    policy.record_see("capture_screen")
    assert policy.evaluate(win, action="click").allowed is True


def test_audit_logger_memory_and_jsonl(tmp_path: Path) -> None:
    log_file = tmp_path / "audit.jsonl"
    logger = AuditLogger(log_path=log_file, max_memory_entries=2)

    for i in range(3):
        logger.log(
            AuditEntry(
                timestamp_utc=f"2026-12-29T00:00:0{i}+00:00",
                module="arms",
                action="move",
                dry_run=True,
                allowed=True,
                reason="dry-run",
                details=f"step={i}",
            )
        )

    mem = logger.recent(limit=10)
    assert len(mem) == 2  # ring buffer capped at 2
    assert mem[-1].details == "step=2"

    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3


def test_arms_and_keyboard_respect_kill_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_safety_controller()
    try:
        ctrl = get_safety_controller()
        monkeypatch.setattr(mouse_mod, "_send_inputs", lambda inputs: len(inputs))
        monkeypatch.setattr(kb_mod, "_send_inputs", lambda inputs: len(inputs))
        monkeypatch.setattr(
            mouse_mod,
            "get_virtual_screen_bounds",
            lambda: {"left": 0, "top": 0, "width": 1000, "height": 1000},
        )

        # Dry-run remains allowed even when locked
        ctrl.guard.trigger("unit-test-lock")
        assert move(10, 10, dry_run=True).dry_run is True
        assert press_key("enter", dry_run=True).dry_run is True

        # Real actions are blocked and logged
        with pytest.raises(SafetyBlockedError):
            move(10, 10, dry_run=False)
        with pytest.raises(SafetyBlockedError):
            press_key("enter", dry_run=False)

        blocked_logs = [e for e in ctrl.audit.recent(limit=10) if not e.allowed]
        assert len(blocked_logs) == 2
        assert {e.module for e in blocked_logs} == {"arms", "keyboard"}
    finally:
        reset_safety_controller()
