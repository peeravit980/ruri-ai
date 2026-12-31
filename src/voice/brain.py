"""Gemini API conversational brain with Function Calling for desktop control.

Optimizations for fast decision latency:
- Passes low-latency ``generation_config={"thinking_level": ...}`` per model.
- Concise tool declarations and slimmed tool payloads (fewer input tokens).
- Parallel execution when Gemini emits multiple ``function_call`` steps in one turn.
- Lazy imports of ``google.genai`` and desktop modules keep startup fast.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from pydantic import BaseModel, Field

SYSTEM_INSTRUCTION_TH = (
    "คุณคือ Ruri AI (รูริ เอไอ) ผู้ช่วยสั่งงานด้วยเสียงบน Windows "
    "ตอบสั้น กระชับ เป็นภาษาไทยธรรมชาติ เหมาะสำหรับ TTS ไม่ใช้ Markdown "
    "เรียกใช้ tools เมื่อผู้ใช้สั่งดูหน้าจอ หาไฟล์ ขยับเมาส์ คลิก เลื่อน พิมพ์ กดปุ่ม หรือเช็ก/ล็อกความปลอดภัย "
    "เคารพ Dry-Run และ Safety เสมอ หากถูกบล็อกหรืออยู่ Dry-Run ให้แจ้งสั้นๆ ตามตรง"
)

VOICE_MODEL_CHOICES: list[str] = [
    "gemini-helium",
    "gemini-4-neon",
    "gemini-3.5-flash-lite",
]

THINKING_LEVEL_CHOICES: list[str] = [
    "auto",
    "low",
    "minimal",
    "medium",
    "high",
]

_MINIMAL_SUPPORTED_PREFIXES = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-3-flash")
_MINIMAL_UNSUPPORTED_PREFIXES = ("gemini-4-", "gemini-helium", "gemini-3.8-flash")


def resolve_thinking_level(model: str, requested: str = "auto") -> str:
    """Resolve the safest lowest-latency ``thinking_level`` supported by ``model``."""
    mod = (model or "").strip().lower()
    req = (requested or "auto").strip().lower()

    if req == "auto":
        if mod.startswith(_MINIMAL_SUPPORTED_PREFIXES):
            return "minimal"
        return "low"

    if req == "minimal" and mod.startswith(_MINIMAL_UNSUPPORTED_PREFIXES):
        return "low"

    if req not in ("minimal", "low", "medium", "high"):
        return "low"
    return req


VOICE_TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "eyes_capture_screen",
        "description": "จับภาพหน้าจอและบันทึก See snapshot",
        "parameters": {
            "type": "object",
            "properties": {
                "monitor_index": {"type": "integer", "description": "จอภาพ (ค่าเริ่มต้น 1)"}
            },
        },
    },
    {
        "type": "function",
        "name": "eyes_list_windows",
        "description": "ดูหน้าต่างที่เปิดอยู่ (ชื่อโปรเซส, title, bbox)",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "eyes_inspect_ui_tree",
        "description": "อ่าน UI Tree ของหน้าต่าง",
        "parameters": {
            "type": "object",
            "properties": {
                "hwnd": {"type": "integer"},
                "max_depth": {"type": "integer"},
                "max_nodes": {"type": "integer"},
            },
        },
    },
    {
        "type": "function",
        "name": "eyes_list_drives",
        "description": "ดูไดรฟ์และพื้นที่ว่าง",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "eyes_search_files",
        "description": "ค้นหาไฟล์ (Read-Only)",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "extension": {"type": "string"},
                "max_results": {"type": "integer"},
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "arms_get_cursor",
        "description": "อ่านพิกัดเมาส์ (x, y)",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "arms_move",
        "description": "เลื่อนเมาส์ไปที่ (x, y)",
        "parameters": {
            "type": "object",
            "properties": {
                "x": {"type": "integer"},
                "y": {"type": "integer"},
            },
            "required": ["x", "y"],
        },
    },
    {
        "type": "function",
        "name": "arms_click",
        "description": "คลิกเมาส์ที่ (x, y)",
        "parameters": {
            "type": "object",
            "properties": {
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "button": {"type": "string", "enum": ["left", "right", "middle"]},
                "clicks": {"type": "integer"},
            },
            "required": ["x", "y"],
        },
    },
    {
        "type": "function",
        "name": "arms_scroll",
        "description": "เลื่อนลูกกลิ้งเมาส์ dy/dx",
        "parameters": {
            "type": "object",
            "properties": {
                "dy": {"type": "integer"},
                "dx": {"type": "integer"},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
            },
        },
    },
    {
        "type": "function",
        "name": "keyboard_type_text",
        "description": "พิมพ์ข้อความไทย/อังกฤษ (ไม่เก็บข้อความดิบลง Log)",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "method": {"type": "string", "enum": ["unicode", "clipboard"]},
            },
            "required": ["text"],
        },
    },
    {
        "type": "function",
        "name": "keyboard_press_key",
        "description": "กดปุ่มพิเศษ (enter, tab, esc, arrows, f1-f12)",
        "parameters": {
            "type": "object",
            "properties": {
                "key": {"type": "string"},
                "presses": {"type": "integer"},
            },
            "required": ["key"],
        },
    },
    {
        "type": "function",
        "name": "keyboard_hotkey",
        "description": "กดปุ่มลัด เช่น ['ctrl', 'c']",
        "parameters": {
            "type": "object",
            "properties": {
                "keys": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["keys"],
        },
    },
    {
        "type": "function",
        "name": "safety_status",
        "description": "ตรวจสถานะ Kill Switch และ Safety",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "safety_lock",
        "description": "ล็อกฉุกเฉิน (Kill Switch)",
        "parameters": {
            "type": "object",
            "properties": {"reason": {"type": "string"}},
        },
    },
    {
        "type": "function",
        "name": "safety_unlock",
        "description": "ปลดล็อก Kill Switch",
        "parameters": {"type": "object", "properties": {}},
    },
]


class VoiceTurnResult(BaseModel):
    """Structured result for a single conversational turn with VoiceBrain or fast router."""

    user_text: str
    reply_text: str
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    interaction_id: str | None = None
    blocked_by_safety: bool = False
    decision_ms: float = 0.0
    route: str = "gemini"


def _sanitize_args_for_log(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Redact sensitive typed text from tool call logs."""
    if tool_name == "keyboard_type_text" and "text" in args:
        return {
            **{k: v for k, v in args.items() if k != "text"},
            "text_length": len(str(args["text"])),
        }
    return dict(args)


def _execute_desktop_tool(name: str, arguments: dict[str, Any], *, dry_run: bool) -> tuple[dict[str, Any], bool]:
    """Execute a declared desktop tool against existing modules.

    Returns ``(result_dict, blocked_by_safety)`` with compact payloads to keep
    LLM latency and token use low.
    """
    from safety import SafetyBlockedError, get_safety_controller

    args = dict(arguments or {})
    try:
        if name == "eyes_capture_screen":
            from eyes import capture_screen

            res = capture_screen(monitor_index=int(args.get("monitor_index", 1)), as_base64=False)
            return res.model_dump(exclude={"image_base64"}), False

        if name == "eyes_list_windows":
            from eyes import list_windows

            wins = list_windows(include_empty_titles=False, visible_only=True)
            slim = [
                {
                    "hwnd": w.hwnd,
                    "process": w.process_name,
                    "title": w.title[:80],
                    "bbox": w.bbox,
                }
                for w in wins[:12]
            ]
            return {"count": len(wins), "windows": slim}, False

        if name == "eyes_inspect_ui_tree":
            from eyes import inspect_ui_tree

            hwnd = args.get("hwnd")
            node = inspect_ui_tree(
                hwnd=int(hwnd) if hwnd is not None else None,
                max_depth=int(args.get("max_depth", 2)),
                max_nodes=int(args.get("max_nodes", 35)),
            )
            return {"tree": node.model_dump() if node is not None else None}, False

        if name == "eyes_list_drives":
            from eyes import list_drives

            drives = list_drives()
            return {"drives": [d.model_dump() for d in drives]}, False

        if name == "eyes_search_files":
            from eyes import search_files

            ext = args.get("extension")
            res = search_files(
                query=str(args.get("query", "")),
                extension=str(ext) if ext else None,
                max_results=min(10, int(args.get("max_results", 10))),
            )
            slim_entries = [
                {"name": e.name, "path": e.path, "is_dir": e.is_dir}
                for e in res.entries[:10]
            ]
            return {"total": len(res.entries), "entries": slim_entries}, False

        if name == "arms_get_cursor":
            from arms import get_cursor_position

            x, y = get_cursor_position()
            return {"x": x, "y": y}, False

        if name == "arms_move":
            from arms import move as mouse_move

            res = mouse_move(int(args["x"]), int(args["y"]), dry_run=dry_run)
            return res.model_dump(), False

        if name == "arms_click":
            from arms import click as mouse_click

            btn = str(args.get("button", "left"))
            if btn not in ("left", "right", "middle"):
                btn = "left"
            res = mouse_click(
                int(args["x"]),
                int(args["y"]),
                button=btn,  # type: ignore[arg-type]
                clicks=int(args.get("clicks", 1)),
                dry_run=dry_run,
            )
            return res.model_dump(), False

        if name == "arms_scroll":
            from arms import scroll as mouse_scroll

            x_val = args.get("x")
            y_val = args.get("y")
            res = mouse_scroll(
                dy=int(args.get("dy", 0)),
                dx=int(args.get("dx", 0)),
                x=int(x_val) if x_val is not None else None,
                y=int(y_val) if y_val is not None else None,
                dry_run=dry_run,
            )
            return res.model_dump(), False

        if name == "keyboard_type_text":
            from keyboard import type_text as kb_type_text

            method = str(args.get("method", "unicode"))
            if method not in ("unicode", "clipboard"):
                method = "unicode"
            res = kb_type_text(
                str(args.get("text", "")),
                method=method,  # type: ignore[arg-type]
                dry_run=dry_run,
            )
            return res.model_dump(), False

        if name == "keyboard_press_key":
            from keyboard import press_key as kb_press_key

            res = kb_press_key(
                str(args.get("key", "")),
                presses=int(args.get("presses", 1)),
                dry_run=dry_run,
            )
            return res.model_dump(), False

        if name == "keyboard_hotkey":
            from keyboard import hotkey as kb_hotkey

            keys = [str(k) for k in args.get("keys", [])]
            res = kb_hotkey(*keys, dry_run=dry_run)
            return res.model_dump(), False

        if name == "safety_status":
            ctrl = get_safety_controller()
            return {
                **ctrl.guard.status(),
                "require_allowlist": ctrl.policy.require_allowlist,
                "allowlist": ctrl.policy.list_allowlist(),
                "require_recent_see": ctrl.policy.require_recent_see,
                "has_recent_see": ctrl.policy.has_recent_see(),
                "dry_run": dry_run,
            }, False

        if name == "safety_lock":
            ctrl = get_safety_controller()
            ctrl.guard.trigger(str(args.get("reason", "voice-lock")))
            return ctrl.guard.status(), False

        if name == "safety_unlock":
            ctrl = get_safety_controller()
            ctrl.guard.unlock()
            return ctrl.guard.status(), False

        return {"error": f"Unknown tool: {name}"}, False

    except SafetyBlockedError as exc:
        return {"blocked": True, "reason": str(exc)}, True
    except Exception as exc:
        return {"error": str(exc)}, False


class VoiceBrain:
    """Multi-turn Gemini Interactions brain wired to desktop control tools."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str = "gemini-helium",
        thinking_level: str = "auto",
        dry_run: bool = True,
        system_instruction: str = SYSTEM_INSTRUCTION_TH,
        client: Any = None,
        tool_executor: Any = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or ""
        self.model = model
        self.thinking_level = thinking_level
        self.dry_run = dry_run
        self.system_instruction = system_instruction
        self._client = client
        self._tool_executor = tool_executor
        self.previous_interaction_id: str | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise ValueError("กรุณาระบุ GEMINI_API_KEY ก่อนใช้งานผู้ช่วยเสียง AI")
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def reset_conversation(self) -> None:
        """Clear server-side multi-turn conversation state."""
        self.previous_interaction_id = None

    def _run_single_call(self, call: Any) -> tuple[str, str, dict[str, Any], dict[str, Any], bool]:
        call_name = str(getattr(call, "name", ""))
        call_id = str(getattr(call, "id", ""))
        call_args = getattr(call, "arguments", None) or {}
        if not isinstance(call_args, dict):
            call_args = dict(call_args)

        if self._tool_executor is not None:
            res_dict, is_blocked = self._tool_executor(call_name, call_args, dry_run=self.dry_run)
        else:
            res_dict, is_blocked = _execute_desktop_tool(call_name, call_args, dry_run=self.dry_run)
        return call_name, call_id, call_args, res_dict, is_blocked

    def process_command(
        self,
        user_text: str,
        *,
        max_tool_rounds: int = 5,
    ) -> VoiceTurnResult:
        """Send a spoken/typed command to Gemini and run any requested tools."""
        clean = (user_text or "").strip()
        if not clean:
            return VoiceTurnResult(user_text="", reply_text="")

        t0 = time.perf_counter()
        client = self._get_client()
        gen_cfg = {"thinking_level": resolve_thinking_level(self.model, self.thinking_level)}

        kwargs: dict[str, Any] = {
            "model": self.model,
            "input": clean,
            "tools": VOICE_TOOL_DECLARATIONS,
            "system_instruction": self.system_instruction,
            "generation_config": gen_cfg,
        }
        if self.previous_interaction_id:
            kwargs["previous_interaction_id"] = self.previous_interaction_id

        interaction = client.interactions.create(**kwargs)
        tool_calls_log: list[dict[str, Any]] = []
        blocked_any = False

        for _ in range(max(1, max_tool_rounds)):
            steps = getattr(interaction, "steps", None) or []
            fn_calls = [s for s in steps if getattr(s, "type", None) == "function_call"]
            if not fn_calls:
                break

            if len(fn_calls) > 1:
                with ThreadPoolExecutor(max_workers=min(4, len(fn_calls))) as pool:
                    executed = list(pool.map(self._run_single_call, fn_calls))
            else:
                executed = [self._run_single_call(fn_calls[0])]

            fn_results: list[dict[str, Any]] = []
            for call_name, call_id, call_args, res_dict, is_blocked in executed:
                if is_blocked:
                    blocked_any = True

                tool_calls_log.append(
                    {
                        "name": call_name,
                        "args": _sanitize_args_for_log(call_name, call_args),
                        "blocked": is_blocked,
                        "result": res_dict,
                    }
                )
                fn_results.append(
                    {
                        "type": "function_result",
                        "name": call_name,
                        "call_id": call_id,
                        "result": [
                            {
                                "type": "text",
                                "text": json.dumps(res_dict, ensure_ascii=False, default=str),
                            }
                        ],
                    }
                )

            interaction = client.interactions.create(
                model=self.model,
                previous_interaction_id=getattr(interaction, "id", None),
                tools=VOICE_TOOL_DECLARATIONS,
                system_instruction=self.system_instruction,
                generation_config=gen_cfg,
                input=fn_results,
            )

        interaction_id = getattr(interaction, "id", None)
        if interaction_id:
            self.previous_interaction_id = str(interaction_id)

        reply = (getattr(interaction, "output_text", None) or "").strip()
        if not reply:
            text_chunks: list[str] = []
            for step in getattr(interaction, "steps", None) or []:
                if getattr(step, "type", None) != "model_output":
                    continue
                for item in getattr(step, "content", None) or []:
                    if getattr(item, "type", None) == "text":
                        txt = getattr(item, "text", None)
                        if txt:
                            text_chunks.append(str(txt))
            reply = "".join(text_chunks).strip()
        if not reply and tool_calls_log:
            reply = "ดำเนินการเรียบร้อยแล้วค่ะ"

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return VoiceTurnResult(
            user_text=clean,
            reply_text=reply,
            tool_calls=tool_calls_log,
            interaction_id=str(interaction_id) if interaction_id else None,
            blocked_by_safety=blocked_any,
            decision_ms=elapsed_ms,
            route="gemini",
        )
