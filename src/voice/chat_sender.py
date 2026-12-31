"""Auto-dispatcher that sends ``voice_get_pending_commands`` to the AI Brain Chat window.

All desktop modules (``eyes``, ``arms``, ``keyboard``, ``safety``) and Win32
focus APIs are lazily imported inside functions so app startup stays instant.
Safety guarantees:
- Never types into the Control Center's own window (``"AI Eyes, Arms & Keyboard"``).
- Always checks the Emergency Kill Switch before touching focus, mouse, or keyboard.
- Always lets ``arms.click`` / ``keyboard.type_text`` / ``keyboard.press_key`` pass
  through ``SafetyController`` (Hard Blocklist, Allowlist, Audit Log).
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from voice.chat_bridge import resolve_default_bridge_dir

DEFAULT_CHAT_COMMAND = "voice_get_pending_commands"
DEFAULT_CHAT_WINDOW_KEYWORD = "Antigravity"
DEFAULT_CHAT_NAME = "สมองAI"
_SELF_WINDOW_MARKER = "ruri ai"
_SELF_WINDOW_MARKERS = ("ruri ai", "ai eyes, arms & keyboard")
_DEFAULT_TARGET_FILE = resolve_default_bridge_dir() / "chat_target.json"
_TOOLBAR_ANCHOR_KEYWORDS = (
    "select model",
    "add context",
    "record voice memo",
    "start voice mode",
)
_UIA_CACHE_TTL_S = 30.0
_uia_point_cache: dict[tuple[int, tuple[int, int, int, int]], tuple[float, tuple[int, int]]] = {}


class ChatTargetConfig(BaseModel):
    """Persisted target window, conversation name, and input box coordinates."""

    command_text: str = DEFAULT_CHAT_COMMAND
    window_keyword: str = DEFAULT_CHAT_WINDOW_KEYWORD
    chat_name: str = DEFAULT_CHAT_NAME
    target_hwnd: int | None = None
    target_title: str = ""
    target_x: int | None = None
    target_y: int | None = None


class ChatDispatchResult(BaseModel):
    """Outcome of dispatching ``voice_get_pending_commands`` to the chat window."""

    ok: bool
    message: str
    target_window: str = ""
    x: int | None = None
    y: int | None = None
    blocked_by_safety: bool = False
    switched_chat: bool = False


def load_chat_target_config(path: Path | None = None) -> ChatTargetConfig:
    """Load saved chat target config, falling back to safe defaults."""
    target_file = Path(path) if path is not None else _DEFAULT_TARGET_FILE
    if not target_file.exists():
        return ChatTargetConfig()
    try:
        raw = json.loads(target_file.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return ChatTargetConfig(**raw)
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    return ChatTargetConfig()


def save_chat_target_config(config: ChatTargetConfig, path: Path | None = None) -> None:
    """Atomically save chat target config JSON under ``.voice_bridge/``."""
    target_file = Path(path) if path is not None else _DEFAULT_TARGET_FILE
    target_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = target_file.with_suffix(f".{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(config.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target_file)


def _is_self_window(title: str) -> bool:
    low = (title or "").casefold()
    return any(m in low for m in _SELF_WINDOW_MARKERS)


def find_chat_window(
    keyword: str = DEFAULT_CHAT_WINDOW_KEYWORD,
    preferred_hwnd: int | None = None,
    windows: list[Any] | None = None,
) -> Any | None:
    """Find the AI Brain Chat window, never returning the Control Center itself."""
    if windows is None:
        from eyes import list_windows

        windows = list_windows(include_empty_titles=False, visible_only=True)

    candidates = [w for w in windows if not _is_self_window(str(getattr(w, "title", "")))]

    if preferred_hwnd is not None:
        for win in candidates:
            if int(getattr(win, "hwnd", -1)) == int(preferred_hwnd):
                return win

    kw = (keyword or "").strip().casefold()
    if kw:
        for win in candidates:
            title = str(getattr(win, "title", "")).casefold()
            proc = str(getattr(win, "process_name", "")).casefold()
            if kw in title or kw in proc:
                return win

    return None


def _focus_window_win32(hwnd: int) -> bool:
    """Bring a Windows HWND to the foreground safely (64-bit Win32 safe)."""
    if sys.platform != "win32" or not hwnd:
        return False

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL

    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL

    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL

    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL

    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND

    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL

    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    target = wintypes.HWND(int(hwnd))
    sw_restore = 9
    if user32.IsIconic(target):
        user32.ShowWindow(target, sw_restore)

    fg_hwnd = user32.GetForegroundWindow()
    dummy_pid = wintypes.DWORD(0)
    fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, ctypes.byref(dummy_pid)) if fg_hwnd else 0
    cur_tid = kernel32.GetCurrentThreadId()
    target_tid = user32.GetWindowThreadProcessId(target, ctypes.byref(dummy_pid))

    attached_fg = False
    attached_target = False
    try:
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        if target_tid and target_tid != cur_tid and target_tid != fg_tid:
            attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))

        user32.BringWindowToTop(target)
        return bool(user32.SetForegroundWindow(target))
    finally:
        if attached_target:
            user32.AttachThreadInput(cur_tid, target_tid, False)
        if attached_fg:
            user32.AttachThreadInput(cur_tid, fg_tid, False)


def pick_chat_target_at_cursor(
    config: ChatTargetConfig | None = None,
    save_path: Path | None = None,
) -> ChatTargetConfig:
    """Capture the current cursor coordinates and underlying chat window, then persist."""
    from arms import get_cursor_position
    from eyes import list_windows

    cfg = (config or load_chat_target_config(save_path)).model_copy()
    x, y = get_cursor_position()
    windows = list_windows(include_empty_titles=False, visible_only=True)
    candidates = [w for w in windows if not _is_self_window(str(getattr(w, "title", "")))]

    matched_win: Any | None = None
    # Prefer active window if cursor lies inside it, else first containing window
    for win in sorted(candidates, key=lambda w: (not getattr(w, "is_active", False))):
        bbox = getattr(win, "bbox", None)
        if bbox and len(bbox) == 4:
            x1, y1, x2, y2 = bbox
            if x1 <= x <= x2 and y1 <= y <= y2:
                matched_win = win
                break

    if matched_win is None:
        matched_win = find_chat_window(cfg.window_keyword, preferred_hwnd=cfg.target_hwnd, windows=windows)

    cfg.target_x = int(x)
    cfg.target_y = int(y)
    if matched_win is not None:
        cfg.target_hwnd = int(getattr(matched_win, "hwnd", 0)) or None
        cfg.target_title = str(getattr(matched_win, "title", ""))
        proc = str(getattr(matched_win, "process_name", "")).strip()
        if proc and proc.lower().endswith(".exe"):
            cfg.window_keyword = proc[:-4]
        elif cfg.target_title:
            cfg.window_keyword = cfg.target_title[:32]

    save_chat_target_config(cfg, path=save_path)
    return cfg


def _walk_ui_nodes(node: Any):
    if node is None:
        return
    yield node
    for child in getattr(node, "children", None) or []:
        yield from _walk_ui_nodes(child)


def is_active_chat_matching(root_node: Any, window_title: str, chat_name: str) -> bool:
    """Return True if the currently open conversation matches ``chat_name``."""
    target = (chat_name or "").strip().casefold()
    if not target:
        return True

    if root_node is not None:
        for node in _walk_ui_nodes(root_node):
            if bool(getattr(node, "is_offscreen", False)):
                continue
            if str(getattr(node, "control_type", "")) == "ButtonControl":
                name_cf = str(getattr(node, "name", "")).strip().casefold()
                if name_cf.startswith("conversation:"):
                    return target in name_cf

    return target in (window_title or "").casefold()


def find_sidebar_chat_click_point(root_node: Any, chat_name: str) -> tuple[int, int] | None:
    """Locate a safe left-side click point on the sidebar row for ``chat_name``.

    Avoids the right-edge ``Archive conversation`` / ``More options`` buttons.
    """
    target = (chat_name or "").strip().casefold()
    if root_node is None or not target:
        return None

    exact_matches: list[tuple[int, int, int, int]] = []
    partial_matches: list[tuple[int, int, int, int]] = []
    allowed_types = ("HyperlinkControl", "ListItemControl", "TreeItemControl", "ButtonControl")

    for node in _walk_ui_nodes(root_node):
        if bool(getattr(node, "is_offscreen", False)):
            continue
        if str(getattr(node, "control_type", "")) not in allowed_types:
            continue
        bbox = getattr(node, "bbox", None)
        if not bbox or len(bbox) != 4:
            continue
        x1, y1, x2, y2 = (int(v) for v in bbox)
        if (x2 - x1) <= 0 or (y2 - y1) <= 0:
            continue

        name_cf = str(getattr(node, "name", "")).strip().casefold()
        if not name_cf:
            continue
        if "conversation:" in name_cf or "archive" in name_cf or "more options" in name_cf:
            continue

        if name_cf == target:
            exact_matches.append((x1, y1, x2, y2))
        elif target in name_cf:
            partial_matches.append((x1, y1, x2, y2))

    chosen = exact_matches[0] if exact_matches else (partial_matches[0] if partial_matches else None)
    if chosen is None:
        return None
    x1, y1, x2, y2 = chosen
    safe_x = x1 + min(80, max(16, (x2 - x1) // 3))
    safe_y = (y1 + y2) // 2
    return (safe_x, safe_y)


def extract_chat_input_point_from_tree(
    root_node: Any,
    window_bbox: tuple[int, int, int, int],
) -> tuple[int, int] | None:
    """Locate the center of the chat input box inside a UIA tree.

    Strategy 1 (toolbar-anchor guided): locate bottom toolbar buttons such as
    ``Select model`` / ``Add Context`` / ``Record voice memo`` / ``Start Voice mode``
    and pick the ``EditControl`` or ``GroupControl`` immediately above that row
    (never clicking the toolbar button itself).

    Strategy 2 (generic): pick the bottom-most enabled ``EditControl`` in the
    lower 40% of the window.
    """
    if root_node is None or len(window_bbox) != 4:
        return None
    wx1, wy1, wx2, wy2 = (int(v) for v in window_bbox)
    win_h = wy2 - wy1
    if win_h <= 0 or (wx2 - wx1) <= 0:
        return None

    anchor_bboxes: list[tuple[int, int, int, int]] = []
    box_candidates: list[tuple[int, int, int, int]] = []
    edit_candidates: list[tuple[int, int, int, int]] = []

    for node in _walk_ui_nodes(root_node):
        if bool(getattr(node, "is_offscreen", False)):
            continue
        bbox = getattr(node, "bbox", None)
        if not bbox or len(bbox) != 4:
            continue
        x1, y1, x2, y2 = (int(v) for v in bbox)
        w = x2 - x1
        h = y2 - y1
        if w <= 0 or h <= 0:
            continue

        ctype = str(getattr(node, "control_type", ""))
        name_cf = str(getattr(node, "name", "")).casefold()
        enabled = bool(getattr(node, "is_enabled", True))

        if ctype == "ButtonControl" and y1 >= wy1 + 0.70 * win_h:
            if any(kw in name_cf for kw in _TOOLBAR_ANCHOR_KEYWORDS):
                anchor_bboxes.append((x1, y1, x2, y2))

        if ctype in ("EditControl", "GroupControl") and w >= 200 and 24 <= h <= 260:
            box_candidates.append((x1, y1, x2, y2))

        if ctype == "EditControl" and enabled and y1 >= wy1 + 0.60 * win_h and w >= 180 and 20 <= h <= 260:
            edit_candidates.append((x1, y1, x2, y2))

    # Strategy 1: toolbar-anchor guided
    if anchor_bboxes:
        toolbar_top = min(b[1] for b in anchor_bboxes)
        toolbar_left = min(b[0] for b in anchor_bboxes)
        toolbar_right = max(b[2] for b in anchor_bboxes)

        above_boxes = [
            b
            for b in box_candidates
            if (toolbar_top - 40) <= b[3] <= (toolbar_top + 6)
            and b[2] > toolbar_left
            and b[0] < toolbar_right
        ]
        if above_boxes:
            above_boxes.sort(key=lambda b: (abs(toolbar_top - b[3]), -(b[2] - b[0])))
            bx1, by1, bx2, by2 = above_boxes[0]
            return ((bx1 + bx2) // 2, (by1 + by2) // 2)

        return ((toolbar_left + toolbar_right) // 2, max(wy1 + 40, toolbar_top - 26))

    # Strategy 2: generic bottom-most EditControl
    if edit_candidates:
        edit_candidates.sort(key=lambda b: (b[3], b[2] - b[0]), reverse=True)
        ex1, ey1, ex2, ey2 = edit_candidates[0]
        return ((ex1 + ex2) // 2, (ey1 + ey2) // 2)

    return None


def _clear_uia_cache_for_hwnd(hwnd: int) -> None:
    target = int(hwnd)
    stale_keys = [k for k in _uia_point_cache if k[0] == target]
    for k in stale_keys:
        _uia_point_cache.pop(k, None)


def _fetch_ui_tree(hwnd: int) -> Any | None:
    try:
        from eyes import inspect_ui_tree

        return inspect_ui_tree(hwnd=int(hwnd), max_depth=35, max_nodes=2500, visible_only=True)
    except Exception:
        return None


def _detect_chat_input_point(
    hwnd: int,
    window_bbox: tuple[int, int, int, int],
    *,
    tree: Any = None,
) -> tuple[int, int] | None:
    """Detect chat input center via cached UIA inspection (30s TTL)."""
    cache_key = (int(hwnd), tuple(int(v) for v in window_bbox))
    now = time.monotonic()
    cached = _uia_point_cache.get(cache_key)
    if tree is None and cached is not None and (now - cached[0]) <= _UIA_CACHE_TTL_S:
        return cached[1]

    try:
        source_tree = tree if tree is not None else _fetch_ui_tree(hwnd)
        pt = extract_chat_input_point_from_tree(source_tree, window_bbox)
        if pt is not None:
            _uia_point_cache[cache_key] = (now, pt)
        return pt
    except Exception:
        return None


def send_command_to_chat(
    config: ChatTargetConfig,
    *,
    dry_run: bool = False,
    actions: Any = None,
    windows: list[Any] | None = None,
    ui_tree: Any = None,
) -> ChatDispatchResult:
    """Switch to ``config.chat_name`` if needed, focus input box, type command, and press Enter."""
    from safety import SafetyBlockedError, get_safety_controller

    ctrl = get_safety_controller()
    if bool(ctrl.guard.status().get("locked", False)):
        return ChatDispatchResult(
            ok=False,
            blocked_by_safety=True,
            message="Kill Switch ล็อกอยู่ ไม่ส่งคำสั่งไปแชต",
        )

    cmd = (config.command_text or DEFAULT_CHAT_COMMAND).strip() or DEFAULT_CHAT_COMMAND
    chat_name = (config.chat_name or "").strip()
    win = find_chat_window(
        keyword=config.window_keyword,
        preferred_hwnd=config.target_hwnd,
        windows=windows,
    )

    has_explicit_xy = config.target_x is not None and config.target_y is not None
    if win is None and not has_explicit_xy:
        return ChatDispatchResult(
            ok=False,
            message=f"ไม่พบหน้าต่างแชต '{config.window_keyword}' กรุณาเปิดหน้าต่างแชตหรือกด 'จับจุดช่องแชต'",
        )

    target_title = str(getattr(win, "title", "")) if win is not None else (config.target_title or config.window_keyword)
    target_hwnd = int(getattr(win, "hwnd", 0)) if win is not None else (config.target_hwnd or 0)
    win_bbox = tuple(int(v) for v in getattr(win, "bbox")) if win is not None else None

    # Fetch UI tree once and reuse for both chat verification/switching and input box detection
    tree: Any | None = None
    if win is not None:
        if ui_tree is not None:
            tree = ui_tree
        elif actions is None:
            tree = _fetch_ui_tree(target_hwnd)

    # Record a fresh visual observation so See-Before-Acting policy recognizes this dispatch
    ctrl.policy.record_see("voice-chat-sender")

    switched_chat = False
    focused_already = False
    try:
        # 1. Verify active conversation matches config.chat_name; switch via sidebar if needed
        if win is not None and chat_name and tree is not None and not is_active_chat_matching(tree, target_title, chat_name):
            sidebar_pt = find_sidebar_chat_click_point(tree, chat_name)
            if sidebar_pt is None:
                return ChatDispatchResult(
                    ok=False,
                    target_window=target_title,
                    message=f"ไม่พบแชต '{chat_name}' ในแถบด้านซ้าย (ยกเลิกการส่งเพื่อไม่ให้ส่งผิดแชต)",
                )
            sx, sy = sidebar_pt
            if actions is not None:
                if target_hwnd:
                    actions.focus(target_hwnd)
                actions.click(sx, sy, dry_run=dry_run)
            else:
                from arms import click as mouse_click

                if not dry_run:
                    _focus_window_win32(target_hwnd)
                    time.sleep(0.10)
                mouse_click(sx, sy, button="left", clicks=1, dry_run=dry_run)
                if not dry_run:
                    time.sleep(0.35)
                    _clear_uia_cache_for_hwnd(target_hwnd)
            switched_chat = True
            focused_already = True

        # 2. Compute chat input coordinates
        if has_explicit_xy:
            x, y = int(config.target_x), int(config.target_y)  # type: ignore[arg-type]
        else:
            assert win_bbox is not None
            detected: tuple[int, int] | None = None
            if ui_tree is not None:
                detected = extract_chat_input_point_from_tree(tree, win_bbox)
            elif actions is None:
                detected = _detect_chat_input_point(target_hwnd, win_bbox, tree=tree)

            if detected is not None:
                x, y = detected
            else:
                x1, y1, x2, y2 = win_bbox
                # Target right-of-sidebar chat pane well above the bottom toolbar row
                x = int(x1 + (x2 - x1) * 0.65)
                y = max(y1 + 40, y2 - 110)

        # 3. Focus (if not already focused), click input box, type command, press Enter
        if actions is not None:
            if target_hwnd and not focused_already:
                actions.focus(target_hwnd)
            actions.click(x, y, dry_run=dry_run)
            actions.type_text(cmd, dry_run=dry_run)
            actions.press_key("enter", dry_run=dry_run)
        else:
            from arms import click as mouse_click
            from keyboard import press_key as kb_press_key
            from keyboard import type_text as kb_type_text

            if win is not None and not dry_run and not focused_already:
                _focus_window_win32(target_hwnd)
                time.sleep(0.10)

            mouse_click(x, y, button="left", clicks=1, dry_run=dry_run)
            if not dry_run:
                time.sleep(0.08)

            kb_type_text(cmd, method="unicode", dry_run=dry_run)
            if not dry_run:
                time.sleep(0.05)

            kb_press_key("enter", presses=1, dry_run=dry_run)

        dest = f"{chat_name} ({target_title})" if chat_name else target_title
        return ChatDispatchResult(
            ok=True,
            message=f"{'จำลองส่ง' if dry_run else 'ส่ง'} '{cmd}' ไปยัง {dest} เรียบร้อย",
            target_window=target_title,
            x=x,
            y=y,
            switched_chat=switched_chat,
        )
    except SafetyBlockedError as exc:
        return ChatDispatchResult(
            ok=False,
            blocked_by_safety=True,
            message=str(exc),
            target_window=target_title,
            switched_chat=switched_chat,
        )
    except Exception as exc:
        return ChatDispatchResult(
            ok=False,
            message=str(exc),
            target_window=target_title,
            switched_chat=switched_chat,
        )
