"""Unit tests for Phase 5: bridge MCP server, config snippet, and closed-loop demo."""

from __future__ import annotations

from bridge import (
    ClosedLoopReport,
    create_mcp_server,
    get_mcp_config_dict,
    list_registered_tool_names,
    run_closed_loop_demo,
)
from safety import reset_safety_controller


def test_mcp_server_registers_tools() -> None:
    mcp = create_mcp_server()
    assert mcp.name == "ai-eyes-arms-legs"

    names = list_registered_tool_names()
    assert len(names) >= 15
    for expected in (
        "eyes_capture_screen",
        "eyes_search_files",
        "arms_click",
        "keyboard_type_text",
        "safety_lock",
        "voice_get_pending_commands",
        "voice_reply_and_speak",
        "voice_status",
    ):
        assert expected in names


def test_mcp_config_dict() -> None:
    cfg = get_mcp_config_dict()
    entry = cfg["mcpServers"]["ai-eyes-arms-legs"]
    assert "command" in entry
    assert entry["args"] == ["-m", "bridge"]


def test_closed_loop_demo_dry_run() -> None:
    reset_safety_controller()
    try:
        report = run_closed_loop_demo(dry_run=True)
        assert isinstance(report, ClosedLoopReport)
        assert report.dry_run is True
        assert report.ok is True
        assert [s.stage for s in report.steps] == ["See", "Safety", "Act", "Verify"]
        assert all(s.ok for s in report.steps)
    finally:
        reset_safety_controller()
