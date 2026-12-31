"""Headless smoke tests for the Tkinter ControlCenterApp."""

from __future__ import annotations

import tkinter as tk

from app.main import ControlCenterApp
from eyes import FileEntry, UIElementNode, WindowInfo


def test_app_tabs_and_populate() -> None:
    root = tk.Tk()
    root.withdraw()
    try:
        app = ControlCenterApp(root, dpi_mode="test-mode", auto_refresh=False)
        assert app.notebook.index("end") == 7
        assert app._voice_tab_loaded is False
        assert app._voice_view is None

        # Populate empty and non-empty window lists
        app._populate_windows([])
        assert len(app.win_tree.get_children()) == 0

        sample_win = WindowInfo(
            hwnd=12345,
            title="Test Window",
            class_name="TestClass",
            pid=999,
            process_name="test.exe",
            bbox=(0, 0, 800, 600),
            is_visible=True,
            is_minimized=False,
            is_active=True,
        )
        app._populate_windows([sample_win])
        assert len(app.win_tree.get_children()) == 1

        # Populate empty and hierarchical UI trees
        assert app._populate_ui_tree(None) == 0
        assert len(app.ui_tree.get_children()) == 0

        sample_node = UIElementNode(
            name="Main",
            control_type="WindowControl",
            automation_id="win-1",
            class_name="TestClass",
            bbox=(0, 0, 800, 600),
            is_enabled=True,
            is_offscreen=False,
            children=[
                UIElementNode(
                    name="OK",
                    control_type="ButtonControl",
                    automation_id="btn-ok",
                    class_name="Button",
                    bbox=(10, 10, 80, 40),
                    is_enabled=True,
                    is_offscreen=False,
                )
            ],
        )
        assert app._populate_ui_tree(sample_node) == 2
        assert len(app.ui_tree.get_children()) == 1

        # Populate empty and non-empty file entries
        assert app._populate_file_entries([]) == 0
        assert len(app.file_tree.get_children()) == 0

        sample_file = FileEntry(
            name="report.pdf",
            path=r"C:\Temp\report.pdf",
            parent=r"C:\Temp",
            is_dir=False,
            size_bytes=2048,
            modified_utc="2026-12-29T00:00:00+00:00",
            extension=".pdf",
        )
        assert app._populate_file_entries([sample_file]) == 1
        assert len(app.file_tree.get_children()) == 1

        # Verify Arms tab defaults to Dry-Run ON and action log appends cleanly
        assert app.arms_dry_run_var.get() is True
        app._append_arms_log("hello arms")
        assert "hello arms" in app.arms_log_text.get("1.0", "end")

        # Verify Keyboard tab defaults to Dry-Run ON and action log appends cleanly
        assert app.kb_dry_run_var.get() is True
        app._append_kb_log("hello kb")
        assert "hello kb" in app.kb_log_text.get("1.0", "end")

        # Verify Safety tab lock/unlock and audit refresh
        app._on_safety_lock_clicked()
        assert "LOCKED" in app.safety_status_var.get()
        app._on_safety_unlock_clicked()
        assert "UNLOCKED" in app.safety_status_var.get()
        assert isinstance(app._refresh_audit_log(), int)

        # Verify cross-tab connections: Eyes -> Arms & Files -> Keyboard
        cx, cy = app._send_bbox_center_to_arms((100, 200, 300, 400))
        assert (cx, cy) == (200, 300)
        assert app._arms_x_var.get() == "200"
        assert app._arms_y_var.get() == "300"

        app._send_path_to_keyboard(r"C:\Temp\a.txt")
        assert app._kb_text_var.get() == r"C:\Temp\a.txt"

        # Verify lazy loading of Voice tab
        app._ensure_voice_tab_loaded()
        assert app._voice_tab_loaded is True
        assert app._voice_view is not None
        app._voice_view.shutdown()
    finally:
        root.destroy()
