"""Lazy-loaded Tkinter tab UI for Voice Command & Response (dark theme)."""

from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import ttk
from typing import Callable

from voice.brain import THINKING_LEVEL_CHOICES, VOICE_MODEL_CHOICES
from voice.chat_sender import (
    ChatTargetConfig,
    DEFAULT_CHAT_COMMAND,
    load_chat_target_config,
    pick_chat_target_at_cursor,
)
from voice.controller import VoiceController
from voice.tts import ALL_TTS_VOICES, THAI_GOOGLE_FEMALE_VOICE
from voice.wake import DEFAULT_WAKE_WORDS

# Matches the existing ControlCenterApp dark slate palette
_BG = "#1e1e2e"
_PANEL = "#2a2a3c"
_PANEL_ALT = "#242436"
_FG = "#cdd6f4"
_MUTED = "#9399b2"
_ACCENT = "#89b4fa"
_BADGE_BG = "#313244"
_OK = "#a6e3a1"
_WARN = "#fab387"
_ERR = "#f38ba8"
_BRIDGE = "#cba6f7"

_BRAIN_MODE_LABELS = {
    "เชื่อมแชต AI (MCP Bridge)": "chat_bridge",
    "Gemini API โดยตรง": "gemini_direct",
}
_BRAIN_MODE_BY_ID = {v: k for k, v in _BRAIN_MODE_LABELS.items()}


def _paste_into_entry(entry: ttk.Entry) -> None:
    """Replace current selection (or insert at cursor) with clipboard text."""
    try:
        clip = entry.clipboard_get()
    except tk.TclError:
        return
    if not clip:
        return
    try:
        sel_start = entry.index("sel.first")
        sel_end = entry.index("sel.last")
        entry.delete(sel_start, sel_end)
    except tk.TclError:
        pass
    entry.insert("insert", clip.strip() if str(entry.cget("show")) else clip)


def _bind_universal_clipboard(entry: ttk.Entry) -> None:
    """Enable Ctrl+V/C/X/A in BOTH Thai and English layouts + right-click menu."""

    def _on_ctrl_key(event: tk.Event) -> str | None:
        kc = getattr(event, "keycode", None)
        if kc == 86:  # V (Paste)
            _paste_into_entry(entry)
            return "break"
        if kc == 67:  # C (Copy)
            try:
                text = entry.selection_get()
                entry.clipboard_clear()
                entry.clipboard_append(text)
            except tk.TclError:
                pass
            return "break"
        if kc == 88:  # X (Cut)
            try:
                text = entry.selection_get()
                entry.clipboard_clear()
                entry.clipboard_append(text)
                entry.delete(entry.index("sel.first"), entry.index("sel.last"))
            except tk.TclError:
                pass
            return "break"
        if kc == 65:  # A (Select All)
            entry.selection_range(0, "end")
            entry.icursor("end")
            return "break"
        return None

    menu = tk.Menu(entry, tearoff=0, bg=_PANEL, fg=_FG, activebackground=_ACCENT, activeforeground="#11111b")
    menu.add_command(label="วาง (Paste)", command=lambda: _paste_into_entry(entry))
    menu.add_command(
        label="คัดลอก (Copy)",
        command=lambda: _copy_selection(entry),
    )
    menu.add_command(
        label="เลือกทั้งหมด (Select All)",
        command=lambda: (entry.selection_range(0, "end"), entry.icursor("end")),
    )
    menu.add_separator()
    menu.add_command(label="ล้าง (Clear)", command=lambda: entry.delete(0, "end"))

    def _show_menu(event: tk.Event) -> None:
        entry.focus_set()
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    entry.bind("<Control-KeyPress>", _on_ctrl_key)
    entry.bind("<Button-3>", _show_menu)


def _copy_selection(entry: ttk.Entry) -> None:
    try:
        text = entry.selection_get()
        entry.clipboard_clear()
        entry.clipboard_append(text)
    except tk.TclError:
        pass


class VoiceTabView:
    """Interactive Voice tab mounted lazily inside ``ControlCenterApp.voice_tab``."""

    def __init__(
        self,
        parent: ttk.Frame,
        *,
        status_callback: Callable[[str], None] | None = None,
        on_safety_change: Callable[[], None] | None = None,
    ) -> None:
        self.parent = parent
        self._status_callback = status_callback
        self._on_safety_change = on_safety_change
        self._closing = False
        self._reply_busy = False
        self._api_visible = False
        self._mic_map: dict[str, int | None] = {"Default Microphone (อัตโนมัติ)": None}

        env_key = os.environ.get("GEMINI_API_KEY", "").strip()
        default_brain_mode = "gemini_direct" if env_key else "chat_bridge"
        default_stt = "gemini" if env_key else "google_free"
        default_tts = "gemini" if env_key else "edge_thai"
        default_voice = "Kore" if env_key else THAI_GOOGLE_FEMALE_VOICE

        # Config vars
        self.api_key_var = tk.StringVar(value=env_key)
        self.brain_mode_var = tk.StringVar(value=_BRAIN_MODE_BY_ID[default_brain_mode])
        self.stt_engine_var = tk.StringVar(value=default_stt)
        self.model_var = tk.StringVar(value=VOICE_MODEL_CHOICES[0])
        self.thinking_var = tk.StringVar(value=THINKING_LEVEL_CHOICES[0])
        self.fast_router_var = tk.BooleanVar(value=True)
        self.tts_engine_var = tk.StringVar(value=default_tts)
        self.tts_voice_var = tk.StringVar(value=default_voice)
        self.mic_var = tk.StringVar(value="Default Microphone (อัตโนมัติ)")
        self.wake_enabled_var = tk.BooleanVar(value=True)
        self.wake_words_var = tk.StringVar(value=", ".join(DEFAULT_WAKE_WORDS))
        self.dry_run_var = tk.BooleanVar(value=True)

        # Auto-send voice_get_pending_commands to AI Brain Chat config
        self._chat_target_cfg: ChatTargetConfig = load_chat_target_config()
        self.auto_send_chat_var = tk.BooleanVar(value=(default_brain_mode == "chat_bridge"))
        self.chat_window_var = tk.StringVar(value=self._chat_target_cfg.window_keyword)
        self.chat_name_var = tk.StringVar(value=self._chat_target_cfg.chat_name)
        self.chat_target_badge_var = tk.StringVar(value=self._format_chat_target_badge(self._chat_target_cfg))

        # Runtime vars
        self.state_var = tk.StringVar(value="ปิดไมค์")
        self.level_var = tk.DoubleVar(value=0.0)
        self.test_input_var = tk.StringVar(value="")

        self.controller = VoiceController(
            api_key=env_key or None,
            brain_mode=default_brain_mode,
            stt_engine=default_stt,
            brain_model=self.model_var.get(),
            thinking_level=self.thinking_var.get(),
            fast_router_enabled=self.fast_router_var.get(),
            wake_word_enabled=self.wake_enabled_var.get(),
            wake_words=self._parse_wake_words(),
            tts_engine=self.tts_engine_var.get(),
            tts_voice=self.tts_voice_var.get(),
            dry_run=self.dry_run_var.get(),
            auto_send_chat_enabled=self.auto_send_chat_var.get(),
            chat_target_config=self._build_chat_target_config(),
            on_state=lambda s: self._safe_after(lambda text=s: self._set_state(text)),
            on_log=lambda r, m: self._safe_after(lambda role=r, msg=m: self.append_log(role, msg)),
            on_level=lambda lv: self._safe_after(lambda val=lv: self.level_var.set(val * 100.0)),
            on_safety_change=lambda: self._safe_after(self._notify_safety_change),
        )

        self._build_ui()
        self._schedule_reply_poll()

    def _safe_after(self, callback: Callable[[], None]) -> None:
        if self._closing:
            return
        try:
            self.parent.after(0, callback)
        except tk.TclError:
            pass

    def _set_status(self, text: str) -> None:
        if self._status_callback is not None:
            self._status_callback(text)

    def _set_state(self, text: str) -> None:
        self.state_var.set(text)
        self._set_status(f"Voice: {text}")

    def _notify_safety_change(self) -> None:
        if self._on_safety_change is not None:
            self._on_safety_change()

    def _parse_wake_words(self) -> list[str]:
        raw = self.wake_words_var.get()
        return [w.strip() for w in raw.split(",") if w.strip()] or list(DEFAULT_WAKE_WORDS)

    def _current_brain_mode(self) -> str:
        return _BRAIN_MODE_LABELS.get(self.brain_mode_var.get(), "chat_bridge")

    @staticmethod
    def _format_chat_target_badge(cfg: ChatTargetConfig) -> str:
        name = (cfg.chat_name or "").strip()
        if cfg.target_x is not None and cfg.target_y is not None:
            label = (name or cfg.target_title or cfg.window_keyword or "target")[:22]
            return f"{label} @ ({cfg.target_x}, {cfg.target_y})"
        return f"อัตโนมัติ: {name}" if name else f"อัตโนมัติ ({cfg.window_keyword})"

    def _build_chat_target_config(self) -> ChatTargetConfig:
        kw = self.chat_window_var.get().strip() or self._chat_target_cfg.window_keyword
        cname = self.chat_name_var.get().strip()
        return self._chat_target_cfg.model_copy(
            update={
                "command_text": self._chat_target_cfg.command_text or DEFAULT_CHAT_COMMAND,
                "window_keyword": kw,
                "chat_name": cname,
            }
        )

    def _sync_config(self) -> None:
        self._chat_target_cfg = self._build_chat_target_config()
        self.chat_target_badge_var.set(self._format_chat_target_badge(self._chat_target_cfg))
        self.controller.update_config(
            api_key=self.api_key_var.get().strip(),
            brain_mode=self._current_brain_mode(),
            stt_engine=self.stt_engine_var.get().strip() or "google_free",
            brain_model=self.model_var.get().strip() or VOICE_MODEL_CHOICES[0],
            thinking_level=self.thinking_var.get().strip() or "auto",
            fast_router_enabled=bool(self.fast_router_var.get()),
            wake_word_enabled=bool(self.wake_enabled_var.get()),
            wake_words=self._parse_wake_words(),
            tts_engine=self.tts_engine_var.get(),
            tts_voice=self.tts_voice_var.get(),
            dry_run=bool(self.dry_run_var.get()),
            device=self._mic_map.get(self.mic_var.get(), None),
            auto_send_chat_enabled=bool(self.auto_send_chat_var.get()),
            chat_target_config=self._chat_target_cfg,
        )

    def _needs_gemini_key_for_stt(self) -> bool:
        return self.stt_engine_var.get() == "gemini"

    def _needs_gemini_key_for_send(self) -> bool:
        return self._current_brain_mode() == "gemini_direct"

    def _build_ui(self) -> None:
        # ---- Configuration Panel ----
        cfg = ttk.LabelFrame(self.parent, text=" ตั้งค่าระบบเสียง การเชื่อมแชต AI และ Gemini API ", padding=10)
        cfg.pack(fill="x", pady=(0, 8))

        # Row 0: Brain Mode + STT + TTS
        row0 = ttk.Frame(cfg, style="Panel.TFrame")
        row0.pack(fill="x", pady=(0, 6))
        ttk.Label(row0, text="โหมดสั่งงาน:", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        brain_cb = ttk.Combobox(
            row0,
            textvariable=self.brain_mode_var,
            state="readonly",
            values=list(_BRAIN_MODE_LABELS.keys()),
            width=26,
        )
        brain_cb.pack(side="left", padx=(0, 12))
        brain_cb.bind("<<ComboboxSelected>>", lambda _e: self._sync_config())

        ttk.Label(row0, text="รับเสียง (STT):", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        stt_cb = ttk.Combobox(
            row0,
            textvariable=self.stt_engine_var,
            state="readonly",
            values=["google_free", "gemini"],
            width=12,
        )
        stt_cb.pack(side="left", padx=(0, 12))
        stt_cb.bind("<<ComboboxSelected>>", lambda _e: self._sync_config())

        ttk.Label(row0, text="เสียงตอบ (TTS):", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        tts_cb = ttk.Combobox(
            row0,
            textvariable=self.tts_engine_var,
            state="readonly",
            values=["edge_thai", "gtts_thai", "gemini", "sapi", "off"],
            width=10,
        )
        tts_cb.pack(side="left", padx=(0, 8))
        tts_cb.bind("<<ComboboxSelected>>", lambda _e: self._sync_config())

        ttk.Label(row0, text="เสียง:", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        voice_cb = ttk.Combobox(
            row0,
            textvariable=self.tts_voice_var,
            state="readonly",
            values=ALL_TTS_VOICES,
            width=20,
        )
        voice_cb.pack(side="left", padx=(0, 6))
        voice_cb.bind("<<ComboboxSelected>>", lambda _e: self._sync_config())

        ttk.Button(row0, text="ทดสอบเสียง", command=self._on_test_voice_clicked).pack(side="left")

        # Row 1: API Key (universal Thai/EN Ctrl+V + right-click + Paste button) + Model + Thinking
        row1 = ttk.Frame(cfg, style="Panel.TFrame")
        row1.pack(fill="x", pady=(0, 6))
        ttk.Label(row1, text="GEMINI_API_KEY:", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        self.api_key_entry = ttk.Entry(row1, textvariable=self.api_key_var, show="*", width=28)
        self.api_key_entry.pack(side="left", padx=(0, 4))
        _bind_universal_clipboard(self.api_key_entry)

        ttk.Button(row1, text="วาง (Paste)", command=lambda: self._paste_api_key()).pack(side="left", padx=(0, 4))
        self.btn_toggle_key = ttk.Button(row1, text="แสดง", width=6, command=self._toggle_api_visibility)
        self.btn_toggle_key.pack(side="left", padx=(0, 12))

        ttk.Label(row1, text="โมเดล:", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        ttk.Combobox(
            row1,
            textvariable=self.model_var,
            state="readonly",
            values=VOICE_MODEL_CHOICES,
            width=20,
        ).pack(side="left", padx=(0, 10))

        ttk.Label(row1, text="Thinking:", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        ttk.Combobox(
            row1,
            textvariable=self.thinking_var,
            state="readonly",
            values=THINKING_LEVEL_CHOICES,
            width=8,
        ).pack(side="left")

        # Row 2: Mic + Toggles
        row2 = ttk.Frame(cfg, style="Panel.TFrame")
        row2.pack(fill="x", pady=(0, 6))
        ttk.Label(row2, text="ไมโครโฟน:", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        self.mic_combo = ttk.Combobox(
            row2,
            textvariable=self.mic_var,
            state="readonly",
            values=list(self._mic_map.keys()),
            width=34,
        )
        self.mic_combo.pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="รีเฟรชไมค์", command=self._refresh_microphones).pack(side="left", padx=(0, 12))

        ttk.Checkbutton(
            row2,
            text="เปิดคำปลุก (Wake Word)",
            variable=self.wake_enabled_var,
            command=self._sync_config,
        ).pack(side="left", padx=(0, 10))

        ttk.Checkbutton(
            row2,
            text="Fast-Path สั่งไว",
            variable=self.fast_router_var,
            command=self._sync_config,
        ).pack(side="left", padx=(0, 10))

        ttk.Checkbutton(
            row2,
            text="Dry-Run Mode (ปลอดภัย)",
            variable=self.dry_run_var,
            command=self._sync_config,
        ).pack(side="left")

        # Row 3: Wake words
        row3 = ttk.Frame(cfg, style="Panel.TFrame")
        row3.pack(fill="x", pady=(0, 6))
        ttk.Label(row3, text="คำปลุก (คั่นด้วย ,):", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        self.wake_words_entry = ttk.Entry(row3, textvariable=self.wake_words_var, width=54)
        self.wake_words_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        _bind_universal_clipboard(self.wake_words_entry)
        ttk.Label(
            row3,
            text="พูด 'หยุดฉุกเฉิน' เพื่อล็อกระบบทันที",
            style="Muted.TLabel",
        ).pack(side="right")

        # Row 4: Auto-send voice_get_pending_commands to AI Brain Chat
        row4 = ttk.Frame(cfg, style="Panel.TFrame")
        row4.pack(fill="x")
        ttk.Checkbutton(
            row4,
            text="ส่ง voice_get_pending_commands ไปแชตอัตโนมัติ",
            variable=self.auto_send_chat_var,
            command=self._sync_config,
        ).pack(side="left", padx=(0, 10))
        ttk.Label(row4, text="หน้าต่างแชต:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        self.chat_window_entry = ttk.Entry(row4, textvariable=self.chat_window_var, width=12)
        self.chat_window_entry.pack(side="left", padx=(0, 6))
        _bind_universal_clipboard(self.chat_window_entry)
        ttk.Label(row4, text="ชื่อแชต:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        self.chat_name_entry = ttk.Entry(row4, textvariable=self.chat_name_var, width=12)
        self.chat_name_entry.pack(side="left", padx=(0, 8))
        _bind_universal_clipboard(self.chat_name_entry)
        self.btn_pick_chat = ttk.Button(row4, text="จับจุดช่องแชต (3 วิ)", command=self._on_pick_chat_target)
        self.btn_pick_chat.pack(side="left", padx=(0, 6))
        ttk.Button(row4, text="ส่งเข้าแชตตอนนี้", command=self._on_send_chat_now).pack(side="left", padx=(0, 8))
        ttk.Label(row4, textvariable=self.chat_target_badge_var, style="Muted.TLabel").pack(side="right")

        # ---- Controls & Live Status Bar ----
        ctrl = ttk.Frame(self.parent, style="Panel.TFrame", padding=(12, 10))
        ctrl.pack(fill="x", pady=(0, 8))

        self.btn_toggle = ttk.Button(
            ctrl,
            text="เริ่มฟังต่อเนื่อง (Start Listening)",
            style="Accent.TButton",
            command=self._on_toggle_listening,
        )
        self.btn_toggle.pack(side="left", padx=(0, 8))

        self.btn_ptt = ttk.Button(
            ctrl,
            text="กดพูด 1 ครั้ง (Push-to-Talk 4s)",
            command=self._on_ptt_clicked,
        )
        self.btn_ptt.pack(side="left", padx=(0, 8))

        ttk.Button(
            ctrl,
            text="ล้างบทสนทนา (Reset Chat)",
            command=self._on_reset_clicked,
        ).pack(side="left", padx=(0, 12))

        self.state_badge = ttk.Label(ctrl, textvariable=self.state_var, style="Badge.TLabel")
        self.state_badge.pack(side="right", padx=(10, 0))

        self.level_bar = ttk.Progressbar(
            ctrl,
            orient="horizontal",
            mode="determinate",
            maximum=100.0,
            variable=self.level_var,
            length=180,
        )
        self.level_bar.pack(side="right", padx=(6, 0))
        ttk.Label(ctrl, text="ระดับเสียง:", style="Panel.TLabel").pack(side="right")

        # ---- Conversation & Tool Log ----
        log_frame = ttk.LabelFrame(self.parent, text=" บทสนทนาและการเรียกใช้เครื่องมือ (Transcript & Tool Log) ", padding=8)
        log_frame.pack(fill="both", expand=True, pady=(0, 8))

        text_wrap = ttk.Frame(log_frame, style="Panel.TFrame")
        text_wrap.pack(fill="both", expand=True)

        self.log_text = tk.Text(
            text_wrap,
            wrap="word",
            bg=_PANEL_ALT,
            fg=_FG,
            insertbackground=_FG,
            relief="flat",
            font=("Segoe UI", 10),
            state="disabled",
            padx=10,
            pady=8,
        )
        scroll = ttk.Scrollbar(text_wrap, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.log_text.tag_configure("คุณ", foreground=_ACCENT, font=("Segoe UI", 10, "bold"))
        self.log_text.tag_configure("AI", foreground=_OK, font=("Segoe UI", 10, "bold"))
        self.log_text.tag_configure("Bridge", foreground=_BRIDGE, font=("Segoe UI", 10, "bold"))
        self.log_text.tag_configure("Tool", foreground=_MUTED, font=("Consolas", 9))
        self.log_text.tag_configure("Safety", foreground=_WARN, font=("Segoe UI", 10, "bold"))
        self.log_text.tag_configure("Error", foreground=_ERR, font=("Segoe UI", 10, "bold"))
        self.log_text.tag_configure("Ambient", foreground=_MUTED, font=("Segoe UI", 9, "italic"))
        self.log_text.tag_configure("Perf", foreground="#7f849c", font=("Consolas", 8))
        self.log_text.tag_configure("System", foreground=_MUTED, font=("Segoe UI", 9))

        # ---- Quick Text Test Bar ----
        bottom = ttk.Frame(self.parent, style="Panel.TFrame", padding=(10, 8))
        bottom.pack(fill="x")

        self.test_input_entry = ttk.Entry(bottom, textvariable=self.test_input_var)
        self.test_input_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        _bind_universal_clipboard(self.test_input_entry)
        self.test_input_entry.bind("<Return>", lambda _e: self._on_send_test_clicked())

        ttk.Button(
            bottom,
            text="ส่ง (Send)",
            style="Accent.TButton",
            command=self._on_send_test_clicked,
        ).pack(side="right")

        if self._current_brain_mode() == "chat_bridge":
            self.append_log(
                "System",
                "โหมดเริ่มต้น: เชื่อมแชต AI (ไม่ต้องใช้ API Key!) — พูดหรือพิมพ์คำสั่งได้เลย แล้วให้แชตตอบกลับผ่าน MCP tool voice_reply_and_speak เพื่อให้แอปแสดงและพูดออกเสียงครับ",
            )
        else:
            self.append_log(
                "System",
                "โหมดเริ่มต้น: Gemini API โดยตรง — ตรวจพบ GEMINI_API_KEY แล้ว พร้อมใช้งานทันที (ค่าเริ่มต้น Dry-Run ON)",
            )

    def _paste_api_key(self) -> None:
        _paste_into_entry(self.api_key_entry)
        self._sync_config()
        if self.api_key_var.get().strip():
            self.append_log("System", "วาง GEMINI_API_KEY เรียบร้อยแล้ว (ไม่แสดงค่าจริงใน Log)")

    def _toggle_api_visibility(self) -> None:
        self._api_visible = not self._api_visible
        self.api_key_entry.configure(show="" if self._api_visible else "*")
        self.btn_toggle_key.configure(text="ซ่อน" if self._api_visible else "แสดง")

    def append_log(self, role: str, message: str) -> None:
        self.log_text.configure(state="normal")
        tag = role if role in ("คุณ", "AI", "Bridge", "Tool", "Safety", "Error", "Ambient", "Perf", "System") else "System"
        self.log_text.insert("end", f"[{role}] ", tag)
        self.log_text.insert("end", f"{message}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _schedule_reply_poll(self) -> None:
        if self._closing:
            return
        try:
            if not self._reply_busy and self.controller._chat_bridge.has_unconsumed_replies():
                self._reply_busy = True

                def _worker() -> None:
                    try:
                        self.controller.poll_chat_replies()
                    except Exception as exc:
                        self._safe_after(lambda err=exc: self.append_log("Error", f"รับคำตอบจากแชตไม่สำเร็จ: {err}"))
                    finally:
                        self._reply_busy = False

                threading.Thread(target=_worker, daemon=True).start()
        except Exception:
            pass
        try:
            self.parent.after(400, self._schedule_reply_poll)
        except tk.TclError:
            pass

    def _refresh_microphones(self) -> None:
        def _worker() -> None:
            try:
                from voice.audio import list_input_devices

                devices = list_input_devices()
                self._safe_after(lambda: self._apply_microphones(devices))
            except Exception as exc:
                self._safe_after(lambda err=exc: self.append_log("Error", f"ดึงรายชื่อไมค์ไม่สำเร็จ: {err}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_microphones(self, devices: list[dict]) -> None:
        mapping: dict[str, int | None] = {"Default Microphone (อัตโนมัติ)": None}
        for dev in devices:
            label = f"[{dev['index']}] {dev['name']}"
            mapping[label] = int(dev["index"])
        self._mic_map = mapping
        labels = list(mapping.keys())
        self.mic_combo.configure(values=labels)
        if labels:
            self.mic_combo.current(0)
        self.append_log("System", f"พบไมโครโฟน {len(devices)} อุปกรณ์")

    def _on_toggle_listening(self) -> None:
        if self.controller.is_listening:
            self.controller.stop_listening()
            self.btn_toggle.configure(text="เริ่มฟังต่อเนื่อง (Start Listening)")
            return

        self._sync_config()
        if (self._needs_gemini_key_for_stt() or self._needs_gemini_key_for_send()) and not self.api_key_var.get().strip():
            self.append_log("Error", "กรุณาใส่ GEMINI_API_KEY หรือเปลี่ยนโหมดเป็น 'เชื่อมแชต AI (MCP Bridge)' + STT 'google_free'")
            return
        try:
            self.controller.start_listening()
            self.btn_toggle.configure(text="หยุดฟัง (Stop Listening)")
        except Exception as exc:
            self.append_log("Error", f"เปิดไมโครโฟนไม่สำเร็จ: {exc}")

    def _on_ptt_clicked(self) -> None:
        self._sync_config()
        if (self._needs_gemini_key_for_stt() or self._needs_gemini_key_for_send()) and not self.api_key_var.get().strip():
            self.append_log("Error", "กรุณาใส่ GEMINI_API_KEY หรือเปลี่ยนโหมดเป็น 'เชื่อมแชต AI (MCP Bridge)' + STT 'google_free'")
            return
        self.controller.listen_once(duration_s=4.0)

    def _on_reset_clicked(self) -> None:
        self.controller.reset_conversation()

    def _on_pick_chat_target(self) -> None:
        self._sync_config()
        self.btn_pick_chat.configure(state="disabled")
        self.append_log("System", "กรุณานำเมาส์ไปวางบนช่องพิมพ์ของแชต สมองAI ภายใน 3 วินาที...")

        def _worker() -> None:
            import time

            try:
                for remain in (3, 2, 1):
                    self._safe_after(lambda r=remain: self._set_state(f"จับจุดช่องแชตใน {r} วิ..."))
                    time.sleep(1.0)
                updated = pick_chat_target_at_cursor(self._chat_target_cfg)
                self._safe_after(lambda cfg=updated: self._on_chat_target_picked(cfg))
            except Exception as exc:
                self._safe_after(lambda err=exc: self._on_chat_target_pick_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_chat_target_picked(self, cfg: ChatTargetConfig) -> None:
        self._chat_target_cfg = cfg
        self.chat_window_var.set(cfg.window_keyword)
        self._sync_config()
        self.btn_pick_chat.configure(state="normal")
        self._set_state(self.controller._default_idle_state())
        self.append_log(
            "Bridge",
            f"บันทึกจุดช่องแชตแล้ว: {cfg.target_title or cfg.window_keyword} @ ({cfg.target_x}, {cfg.target_y})",
        )

    def _on_chat_target_pick_error(self, exc: Exception) -> None:
        self.btn_pick_chat.configure(state="normal")
        self._set_state(self.controller._default_idle_state())
        self.append_log("Error", f"จับจุดช่องแชตไม่สำเร็จ: {exc}")

    def _on_test_voice_clicked(self) -> None:
        self._sync_config()

        def _worker() -> None:
            try:
                used = self.controller._speaker(
                    "สวัสดีครับ ระบบเสียงภาษาไทยพร้อมใช้งานแล้วครับ",
                    engine=self.controller.tts_engine,
                    api_key=self.controller.api_key or None,
                    voice=self.controller.tts_voice,
                    tts_instance=self.controller._tts,
                    edge_tts_instance=self.controller._edge_tts,
                    gtts_instance=self.controller._gtts,
                    on_error=lambda msg: self._safe_after(lambda m=msg: self.append_log("Error", f"ทดสอบเสียงไม่สำเร็จ: {m}")),
                )
                self._safe_after(lambda eng=used: self.append_log("System", f"ทดสอบเสียงสำเร็จ (engine: {eng})"))
            except Exception as exc:
                self._safe_after(lambda err=exc: self.append_log("Error", f"ทดสอบเสียงไม่สำเร็จ: {err}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_send_chat_now(self) -> None:
        self._sync_config()

        def _worker() -> None:
            try:
                self.controller.dispatch_pending_to_chat()
            except Exception as exc:
                self._safe_after(lambda err=exc: self.append_log("Error", f"ส่งเข้าแชตไม่สำเร็จ: {err}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_send_test_clicked(self) -> None:
        text = self.test_input_var.get().strip()
        if not text:
            return
        self._sync_config()
        if self._needs_gemini_key_for_send() and not self.api_key_var.get().strip():
            self.append_log("Error", "กรุณาใส่ GEMINI_API_KEY หรือสลับโหมดเป็น 'เชื่อมแชต AI (MCP Bridge)'")
            return
        self.test_input_var.set("")

        def _worker() -> None:
            try:
                self.controller.handle_text_command(text)
            except Exception as exc:
                self._safe_after(lambda err=exc: self.append_log("Error", f"ส่งคำสั่งไม่สำเร็จ: {err}"))

        threading.Thread(target=_worker, daemon=True).start()

    def shutdown(self) -> None:
        """Stop microphone listener cleanly when the main window closes."""
        self._closing = True
        self.controller.stop_listening()
