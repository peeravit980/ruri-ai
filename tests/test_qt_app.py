"""Headless smoke tests for the modern PySide6 AI Control Center."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.qt_app.window import APP_WINDOW_TITLE, ControlCenterWindow
from voice.chat_bridge import resolve_default_bridge_dir


def test_resolve_default_bridge_dir_env_override(monkeypatch, tmp_path: Path) -> None:
    custom = tmp_path / "custom_bridge"
    monkeypatch.setenv("AI_CONTROL_BRIDGE_DIR", str(custom))
    assert resolve_default_bridge_dir() == custom


def test_qt_control_center_pages_and_wiring() -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None

    win = ControlCenterWindow(dpi_mode="test-mode", auto_refresh=False, enable_tray=False)
    try:
        assert "ruri ai" in win.windowTitle().lower()
        assert win.windowTitle() == APP_WINDOW_TITLE
        assert win.stack.count() == 7
        assert win.stack.currentIndex() == 0  # Default landing page is Voice Assistant

        # Navigation switches pages cleanly
        for i in range(7):
            win.switch_page(i)
            assert win.stack.currentIndex() == i

        # Safety lock/unlock updates sidebar pill
        win.safety_page.lock_now()
        assert "LOCKED" in win.sidebar_safety_badge.text()
        win.safety_page.unlock_now()
        assert "UNLOCKED" in win.sidebar_safety_badge.text()

        # Dry-Run defaults ON in Arms & Keyboard
        assert win.arms_page.dry_run_chk.isChecked() is True
        assert win.keyboard_page.dry_run_chk.isChecked() is True

        # Cross-page signals: Eyes -> Arms & Files -> Keyboard
        win.eyes_page.send_coords_to_arms.emit(321, 654)
        assert win.stack.currentIndex() == 3
        assert win.arms_page.x_spin.value() == 321
        assert win.arms_page.y_spin.value() == 654

        win.files_page.send_path_to_keyboard.emit(r"C:\Temp\demo.txt")
        assert win.stack.currentIndex() == 4
        assert win.keyboard_page.text_edit.text() == r"C:\Temp\demo.txt"
    finally:
        win.shutdown()
        win.close()


def test_voice_page_defaults_to_zero_api_mode_even_with_env_key(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-env-key-for-test")
    app = QApplication.instance() or QApplication([])
    assert app is not None

    win = ControlCenterWindow(dpi_mode="test-mode", auto_refresh=False, enable_tray=False)
    try:
        ctrl = win.voice_page.controller
        assert ctrl.brain_mode == "chat_bridge"
        assert ctrl.stt_engine == "google_free"
        assert ctrl.tts_engine == "gtts_thai"
        assert ctrl.auto_send_chat_enabled is True
        assert ctrl.fast_router_enabled is True
    finally:
        win.shutdown()
        win.close()


def test_qt_window_can_resize_to_compact_dimensions() -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None

    win = ControlCenterWindow(dpi_mode="test-mode", auto_refresh=False, enable_tray=False)
    try:
        assert win.minimumWidth() <= 380
        assert win.minimumHeight() <= 320

        win.show()
        win.resize(380, 320)
        app.processEvents()
        assert win.width() <= 400
        assert win.height() <= 340
        assert not win.sidebar_scroll.isVisible()

        # Manual toggle allows opening sidebar even in compact mode
        win.toggle_sidebar()
        app.processEvents()
        assert win.sidebar_scroll.isVisible()

        # Returning to wide mode keeps all 7 pages accessible
        win.resize(1000, 700)
        app.processEvents()
        assert win.stack.count() == 7
    finally:
        win.shutdown()
        win.close()
