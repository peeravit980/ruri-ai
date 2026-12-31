"""Windows UI Automation tree inspector (read-only)."""

from __future__ import annotations

import sys

from pydantic import BaseModel, Field


class UIElementNode(BaseModel):
    """Compact representation of a Windows UI Automation element."""

    name: str = ""
    control_type: str = ""
    automation_id: str = ""
    class_name: str = ""
    bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
    is_enabled: bool = True
    is_offscreen: bool = False
    children: list["UIElementNode"] = Field(default_factory=list)


def _safe_rect(control) -> tuple[int, int, int, int]:
    try:
        r = control.BoundingRectangle
        return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:
        return (0, 0, 0, 0)


def _safe_bool(getter, default: bool) -> bool:
    try:
        return bool(getter())
    except Exception:
        return default


def _safe_str(getter) -> str:
    try:
        val = getter()
        return "" if val is None else str(val)
    except Exception:
        return ""


def inspect_ui_tree(
    hwnd: int | None = None,
    max_depth: int = 4,
    max_nodes: int = 150,
    visible_only: bool = True,
) -> UIElementNode | None:
    """Inspect the UI Automation tree for a window handle or the foreground control.

    Returns ``None`` if no accessible control is available.
    """
    if sys.platform != "win32":
        return None
    if max_depth < 0 or max_nodes <= 0:
        return None

    import uiautomation as auto

    remaining = max_nodes

    def _walk(control, depth: int) -> UIElementNode | None:
        nonlocal remaining
        if remaining <= 0 or control is None:
            return None

        is_offscreen = _safe_bool(lambda: control.IsOffscreen, False)
        if visible_only and is_offscreen and depth > 0:
            return None

        remaining -= 1
        node = UIElementNode(
            name=_safe_str(lambda: control.Name),
            control_type=_safe_str(lambda: control.ControlTypeName),
            automation_id=_safe_str(lambda: control.AutomationId),
            class_name=_safe_str(lambda: control.ClassName),
            bbox=_safe_rect(control),
            is_enabled=_safe_bool(lambda: control.IsEnabled, True),
            is_offscreen=is_offscreen,
            children=[],
        )

        if depth >= max_depth or remaining <= 0:
            return node

        try:
            children = control.GetChildren()
        except Exception:
            children = []

        for child in children:
            if remaining <= 0:
                break
            child_node = _walk(child, depth + 1)
            if child_node is not None:
                node.children.append(child_node)

        return node

    try:
        with auto.UIAutomationInitializerInThread(debug=False):
            root = auto.ControlFromHandle(hwnd) if hwnd else auto.GetForegroundControl()
            if root is None:
                return None
            result = _walk(root, 0)
            if result is not None:
                from safety import get_safety_controller

                get_safety_controller().policy.record_see("inspect_ui_tree")
            return result
    except Exception:
        return None
