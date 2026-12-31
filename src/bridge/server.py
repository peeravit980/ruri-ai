"""MCP Server exposing Eyes, Files, Arms, Keyboard, and Safety tools to AI agents."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from arms import (
    click as mouse_click,
    drag as mouse_drag,
    get_cursor_position,
    move as mouse_move,
    scroll as mouse_scroll,
)
from eyes import (
    capture_screen,
    enable_dpi_awareness,
    inspect_ui_tree,
    list_directory,
    list_drives,
    list_windows,
    search_files,
)
from keyboard import (
    hotkey as kb_hotkey,
    press_key as kb_press_key,
    type_text as kb_type_text,
)
from safety import get_safety_controller

TOOL_NAMES: list[str] = [
    "eyes_capture_screen",
    "eyes_list_windows",
    "eyes_inspect_ui_tree",
    "eyes_list_drives",
    "eyes_list_directory",
    "eyes_search_files",
    "arms_get_cursor",
    "arms_move",
    "arms_click",
    "arms_drag",
    "arms_scroll",
    "keyboard_type_text",
    "keyboard_press_key",
    "keyboard_hotkey",
    "safety_status",
    "safety_lock",
    "safety_unlock",
    "safety_audit_recent",
    "voice_get_pending_commands",
    "voice_reply_and_speak",
    "voice_status",
]


def create_mcp_server() -> MCPServer:
    """Create and configure the MCPServer instance with all desktop control tools."""
    enable_dpi_awareness()
    mcp = MCPServer("ai-eyes-arms-legs")

    # ---- Eyes (Screen + UI + Files) ----
    @mcp.tool()
    def eyes_capture_screen(monitor_index: int = 1, as_base64: bool = False) -> dict[str, Any]:
        """Capture a monitor screenshot and record a fresh See snapshot."""
        return capture_screen(monitor_index=monitor_index, as_base64=as_base64).model_dump()

    @mcp.tool()
    def eyes_list_windows() -> list[dict[str, Any]]:
        """List visible titled top-level windows with process names and bounding boxes."""
        return [w.model_dump() for w in list_windows()]

    @mcp.tool()
    def eyes_inspect_ui_tree(hwnd: int | None = None, max_depth: int = 3, max_nodes: int = 80) -> dict[str, Any] | None:
        """Inspect the Windows UI Automation tree for a window handle or the foreground control."""
        node = inspect_ui_tree(hwnd=hwnd, max_depth=max_depth, max_nodes=max_nodes)
        return node.model_dump() if node is not None else None

    @mcp.tool()
    def eyes_list_drives() -> list[dict[str, Any]]:
        """List accessible logical drives and free/total disk space."""
        return [d.model_dump() for d in list_drives()]

    @mcp.tool()
    def eyes_list_directory(path: str, include_hidden: bool = False, max_entries: int = 200) -> list[dict[str, Any]]:
        """List files and folders inside a directory (read-only)."""
        return [e.model_dump() for e in list_directory(path, include_hidden=include_hidden, max_entries=max_entries)]

    @mcp.tool()
    def eyes_search_files(
        query: str,
        roots: list[str] | None = None,
        extension: str | None = None,
        max_results: int = 100,
    ) -> dict[str, Any]:
        """Search for files across all drives or specified root folders (read-only)."""
        return search_files(query=query, roots=roots, extension=extension, max_results=max_results).model_dump()

    # ---- Arms (Mouse) ----
    @mcp.tool()
    def arms_get_cursor() -> dict[str, int]:
        """Read the current cursor position in virtual screen coordinates."""
        x, y = get_cursor_position()
        return {"x": x, "y": y}

    @mcp.tool()
    def arms_move(x: int, y: int, dry_run: bool = True) -> dict[str, Any]:
        """Move the mouse cursor to (x, y). Defaults to dry_run=True for safety."""
        return mouse_move(x, y, dry_run=dry_run).model_dump()

    @mcp.tool()
    def arms_click(
        x: int,
        y: int,
        button: Literal["left", "right", "middle"] = "left",
        clicks: int = 1,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """Move and click at (x, y). Defaults to dry_run=True for safety."""
        return mouse_click(x, y, button=button, clicks=clicks, dry_run=dry_run).model_dump()

    @mcp.tool()
    def arms_drag(
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        button: Literal["left", "right"] = "left",
        steps: int = 12,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """Drag from (x1, y1) to (x2, y2). Defaults to dry_run=True for safety."""
        return mouse_drag(x1, y1, x2, y2, button=button, steps=steps, dry_run=dry_run).model_dump()

    @mcp.tool()
    def arms_scroll(
        dy: int = 0,
        dx: int = 0,
        x: int | None = None,
        y: int | None = None,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """Scroll vertically (dy) and/or horizontally (dx). Defaults to dry_run=True for safety."""
        return mouse_scroll(dy=dy, dx=dx, x=x, y=y, dry_run=dry_run).model_dump()

    # ---- Keyboard ----
    @mcp.tool()
    def keyboard_type_text(
        text: str,
        method: Literal["unicode", "clipboard"] = "unicode",
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """Type Thai/English/Unicode text (dry_run=True by default). Raw text is never logged."""
        return kb_type_text(text, method=method, dry_run=dry_run).model_dump()

    @mcp.tool()
    def keyboard_press_key(key: str, presses: int = 1, dry_run: bool = True) -> dict[str, Any]:
        """Press a special key (enter, tab, esc, arrows, f1-f12). Defaults to dry_run=True."""
        return kb_press_key(key, presses=presses, dry_run=dry_run).model_dump()

    @mcp.tool()
    def keyboard_hotkey(keys: list[str], dry_run: bool = True) -> dict[str, Any]:
        """Press a hotkey combination (e.g. ['ctrl', 'c']). Defaults to dry_run=True."""
        return kb_hotkey(*keys, dry_run=dry_run).model_dump()

    # ---- Safety ----
    @mcp.tool()
    def safety_status() -> dict[str, Any]:
        """Return Kill Switch lock status and policy flags."""
        ctrl = get_safety_controller()
        return {
            **ctrl.guard.status(),
            "require_allowlist": ctrl.policy.require_allowlist,
            "allowlist": ctrl.policy.list_allowlist(),
            "require_recent_see": ctrl.policy.require_recent_see,
            "has_recent_see": ctrl.policy.has_recent_see(),
        }

    @mcp.tool()
    def safety_lock(reason: str = "mcp-lock") -> dict[str, Any]:
        """Engage the emergency Kill Switch immediately."""
        ctrl = get_safety_controller()
        ctrl.guard.trigger(reason)
        return ctrl.guard.status()

    @mcp.tool()
    def safety_unlock() -> dict[str, Any]:
        """Release the emergency Kill Switch."""
        ctrl = get_safety_controller()
        ctrl.guard.unlock()
        return ctrl.guard.status()

    @mcp.tool()
    def safety_audit_recent(limit: int = 50) -> list[dict[str, Any]]:
        """Return recent privacy-safe audit log entries."""
        return [e.model_dump() for e in get_safety_controller().audit.recent(limit=limit)]

    # ---- Voice Chat Bridge (lazy-imported so server stays lightweight) ----
    @mcp.tool()
    def voice_get_pending_commands(limit: int = 10) -> list[dict[str, Any]]:
        """Return pending voice commands spoken into the Desktop App awaiting AI Chat reply."""
        from voice.chat_bridge import get_voice_chat_bridge

        return [c.model_dump(exclude_none=True) for c in get_voice_chat_bridge().get_pending_commands(limit=limit)]

    @mcp.tool()
    def voice_reply_and_speak(
        text: str,
        command_id: str | None = None,
        speak: bool = True,
    ) -> dict[str, Any]:
        """Send an AI Chat reply back to the Desktop App to display and speak aloud."""
        from voice.chat_bridge import get_voice_chat_bridge

        return get_voice_chat_bridge().post_reply(text, command_id=command_id, speak=speak).model_dump(exclude_none=True)

    @mcp.tool()
    def voice_status() -> dict[str, Any]:
        """Return Voice Chat Bridge queue status and latest command/reply."""
        from voice.chat_bridge import get_voice_chat_bridge

        return get_voice_chat_bridge().status()

    return mcp


def list_registered_tool_names() -> list[str]:
    """Return all registered MCP tool names from a fresh server instance."""
    mcp = create_mcp_server()
    try:
        tools = asyncio.run(mcp.list_tools())
        return [t.name for t in tools]
    except Exception:
        return list(TOOL_NAMES)


def run_server() -> None:
    """Start the AI Eyes, Arms & Keyboard MCP server over stdio."""
    server = create_mcp_server()
    server.run(transport="stdio")
