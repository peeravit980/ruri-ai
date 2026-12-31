"""Modern dark-themed Tkinter desktop app for AI Eyes, Arms & Keyboard."""

from __future__ import annotations

import base64
import io
import json
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from arms import (
    MouseActionResult,
    click as mouse_click,
    drag as mouse_drag,
    get_cursor_position,
    move as mouse_move,
    scroll as mouse_scroll,
)
from bridge import (
    ClosedLoopReport,
    TOOL_NAMES,
    get_mcp_config_dict,
    run_closed_loop_demo,
)
from eyes import (
    CaptureResult,
    DriveInfo,
    FileEntry,
    FileSearchResult,
    MonitorInfo,
    UIElementNode,
    WindowInfo,
    capture_screen,
    enable_dpi_awareness,
    get_quick_locations,
    get_virtual_screen_bounds,
    inspect_ui_tree,
    list_directory,
    list_drives,
    list_monitors,
    list_windows,
    search_files,
)
from keyboard import (
    KeyboardActionResult,
    hotkey as kb_hotkey,
    press_key as kb_press_key,
    type_text as kb_type_text,
)
from safety import get_safety_controller

# Dark slate color palette
_BG = "#1e1e2e"
_PANEL = "#2a2a3c"
_PANEL_ALT = "#242436"
_FG = "#cdd6f4"
_MUTED = "#9399b2"
_ACCENT = "#89b4fa"
_ACCENT_DARK = "#1b2840"
_BORDER = "#3b3d54"
_BADGE_BG = "#313244"
_OK = "#a6e3a1"


class ControlCenterApp:
    """Interactive desktop control center UI for AI Eyes, Arms & Keyboard."""

    def __init__(self, root: tk.Tk, *, dpi_mode: str = "unknown", auto_refresh: bool = True) -> None:
        self.root = root
        self.dpi_mode = dpi_mode
        self._closing = False
        self._photo_ref: ImageTk.PhotoImage | None = None
        self._last_capture_bytes: bytes | None = None
        self._last_capture_meta: CaptureResult | None = None
        self._monitors: list[MonitorInfo] = []
        self._windows: list[WindowInfo] = []
        self._selected_hwnd: int | None = None
        self._ui_nodes: dict[str, UIElementNode] = {}
        self._voice_view = None
        self._voice_tab_loaded = False

        self.root.title("Ruri AI — Desktop Assistant")
        self.root.geometry("1220x760")
        self.root.minsize(920, 600)
        self.root.configure(bg=_BG)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._status_var = tk.StringVar(value="พร้อมใช้งาน (Ready)")
        self._capture_meta_var = tk.StringVar(value="ยังไม่มีภาพหน้าจอ — กด 'จับภาพหน้าจอ (Capture)'")
        self._monitor_var = tk.StringVar(value="Monitor 1")
        self._ui_summary_var = tk.StringVar(value="เลือกหน้าต่างด้านบนแล้วกด 'อ่าน UI Tree (Inspect UI)'")
        self._file_scope_var = tk.StringVar(value="All Drives (ทั้งเครื่อง)")
        self._file_query_var = tk.StringVar(value="")
        self._file_ext_var = tk.StringVar(value="")
        self._selected_file_path_var = tk.StringVar(value="")
        self._file_summary_var = tk.StringVar(value="เลือกขอบเขตแล้วกด 'ค้นหา' หรือ 'เปิดดูโฟลเดอร์'")
        self._file_scope_map: dict[str, list[str] | None] = {"All Drives (ทั้งเครื่อง)": None}
        self._current_browse_dir: str | None = None
        self._file_entries: dict[str, FileEntry] = {}

        # Arms (Mouse) tab state — Dry-Run ON by default for safety
        self.arms_dry_run_var = tk.BooleanVar(value=True)
        self._cursor_pos_var = tk.StringVar(value="Cursor: (?, ?)")
        self._arms_x_var = tk.StringVar(value="200")
        self._arms_y_var = tk.StringVar(value="200")
        self._arms_button_var = tk.StringVar(value="left")
        self._arms_clicks_var = tk.StringVar(value="1")
        self._arms_drag_x1_var = tk.StringVar(value="200")
        self._arms_drag_y1_var = tk.StringVar(value="200")
        self._arms_drag_x2_var = tk.StringVar(value="400")
        self._arms_drag_y2_var = tk.StringVar(value="350")
        self._arms_drag_btn_var = tk.StringVar(value="left")
        self._arms_scroll_dy_var = tk.StringVar(value="-3")
        self._arms_scroll_dx_var = tk.StringVar(value="0")

        # Keyboard tab state — Dry-Run ON by default for safety
        self.kb_dry_run_var = tk.BooleanVar(value=True)
        self._kb_delay_var = tk.StringVar(value="2")
        self._kb_text_var = tk.StringVar(value="ทดสอบการพิมพ์ภาษาไทย กขคง 123 Hello!")
        self._kb_method_var = tk.StringVar(value="unicode")
        self._kb_special_key_var = tk.StringVar(value="enter")
        self._kb_hotkey_var = tk.StringVar(value="ctrl+a")

        # Safety tab state
        self._safety_ctrl = get_safety_controller()
        self.safety_status_var = tk.StringVar(value="UNLOCKED — ปกติ")
        self.safety_corner_var = tk.BooleanVar(value=self._safety_ctrl.guard.corner_failsafe_enabled)
        self.safety_strict_allowlist_var = tk.BooleanVar(value=self._safety_ctrl.policy.require_allowlist)
        self.safety_require_see_var = tk.BooleanVar(value=self._safety_ctrl.policy.require_recent_see)
        self._safety_allow_entry_var = tk.StringVar(value="")

        self._configure_styles()
        self._build_header()
        self._build_notebook()
        self._build_status_bar()

        if auto_refresh:
            self._safety_ctrl.guard.start_hotkey_listener()
            self.root.after(120, self._initial_load)
            self.root.after(500, self._poll_safety_status)

    def _on_close(self) -> None:
        self._closing = True
        if self._voice_view is not None:
            self._voice_view.shutdown()
        self._safety_ctrl.guard.stop_hotkey_listener()
        self.root.destroy()

    def _safe_after(self, callback) -> None:
        if not self._closing:
            try:
                self.root.after(0, callback)
            except tk.TclError:
                pass

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", background=_BG, foreground=_FG, fieldbackground=_PANEL, bordercolor=_BORDER)
        style.configure("TFrame", background=_BG)
        style.configure("Panel.TFrame", background=_PANEL)
        style.configure("Header.TFrame", background=_PANEL_ALT)
        style.configure("TLabel", background=_BG, foreground=_FG, font=("Segoe UI", 10))
        style.configure("Panel.TLabel", background=_PANEL, foreground=_FG, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=_PANEL, foreground=_MUTED, font=("Segoe UI", 9))
        style.configure("Title.TLabel", background=_PANEL_ALT, foreground=_FG, font=("Segoe UI", 14, "bold"))
        style.configure("Badge.TLabel", background=_BADGE_BG, foreground=_ACCENT, font=("Segoe UI", 9, "bold"), padding=(8, 4))
        style.configure("Status.TLabel", background=_PANEL_ALT, foreground=_MUTED, font=("Segoe UI", 9), padding=(10, 4))

        style.configure(
            "TButton",
            background=_BADGE_BG,
            foreground=_FG,
            borderwidth=1,
            relief="flat",
            padding=(12, 6),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "TButton",
            background=[("active", "#3e4057"), ("pressed", _ACCENT_DARK)],
            foreground=[("active", "#ffffff")],
        )
        style.configure("Accent.TButton", background=_ACCENT, foreground="#11111b", padding=(12, 6), font=("Segoe UI", 9, "bold"))
        style.map(
            "Accent.TButton",
            background=[("active", "#a6c8ff"), ("pressed", "#6f9be6")],
            foreground=[("active", "#11111b")],
        )

        style.configure("TCombobox", fieldbackground=_PANEL, background=_BADGE_BG, foreground=_FG, arrowcolor=_FG)
        style.map("TCombobox", fieldbackground=[("readonly", _PANEL)], foreground=[("readonly", _FG)])

        style.configure("TNotebook", background=_BG, borderwidth=0, tabmargins=(6, 6, 6, 0))
        style.configure(
            "TNotebook.Tab",
            background=_PANEL_ALT,
            foreground=_MUTED,
            padding=(16, 8),
            font=("Segoe UI", 10, "bold"),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", _PANEL), ("active", _BADGE_BG)],
            foreground=[("selected", _ACCENT), ("active", _FG)],
        )

        style.configure(
            "Treeview",
            background=_PANEL,
            fieldbackground=_PANEL,
            foreground=_FG,
            rowheight=24,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=_PANEL_ALT,
            foreground=_ACCENT,
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padding=(6, 5),
        )
        style.map(
            "Treeview",
            background=[("selected", _ACCENT_DARK)],
            foreground=[("selected", "#ffffff")],
        )

        style.configure("TPanedwindow", background=_BG)
        style.configure("TLabelframe", background=_PANEL, foreground=_ACCENT, bordercolor=_BORDER)
        style.configure("TLabelframe.Label", background=_PANEL, foreground=_ACCENT, font=("Segoe UI", 9, "bold"))

    def _build_header(self) -> None:
        header = ttk.Frame(self.root, style="Header.TFrame", padding=(16, 12))
        header.pack(fill="x")

        ttk.Label(
            header,
            text="Ruri AI — Desktop Assistant",
            style="Title.TLabel",
        ).pack(side="left")

        bounds = get_virtual_screen_bounds()
        res_text = f"{bounds['width']}x{bounds['height']}" if bounds["width"] > 0 else "N/A"
        ttk.Button(
            header,
            text="หยุดฉุกเฉิน (LOCK)",
            command=self._on_safety_lock_clicked,
        ).pack(side="right", padx=(10, 0))
        self.header_safety_badge = ttk.Label(
            header,
            textvariable=self.safety_status_var,
            style="Badge.TLabel",
        )
        self.header_safety_badge.pack(side="right", padx=(8, 0))
        ttk.Label(header, text=f"Screen: {res_text}", style="Badge.TLabel").pack(side="right", padx=(8, 0))
        ttk.Label(header, text=f"DPI: {self.dpi_mode}", style="Badge.TLabel").pack(side="right")

    def _build_notebook(self) -> None:
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(4, 6))

        self.eyes_tab = ttk.Frame(self.notebook, style="TFrame", padding=8)
        self.files_tab = ttk.Frame(self.notebook, style="TFrame", padding=8)
        self.arms_tab = ttk.Frame(self.notebook, style="TFrame", padding=16)
        self.keyboard_tab = ttk.Frame(self.notebook, style="TFrame", padding=16)
        self.safety_tab = ttk.Frame(self.notebook, style="TFrame", padding=16)
        self.bridge_tab = ttk.Frame(self.notebook, style="TFrame", padding=12)
        self.voice_tab = ttk.Frame(self.notebook, style="TFrame", padding=12)

        self.notebook.add(self.eyes_tab, text="ตา — Eyes")
        self.notebook.add(self.files_tab, text="ไฟล์ — Files")
        self.notebook.add(self.arms_tab, text="แขน — Arms / เมาส์")
        self.notebook.add(self.keyboard_tab, text="คีย์บอร์ด — Keyboard")
        self.notebook.add(self.safety_tab, text="ความปลอดภัย — Safety")
        self.notebook.add(self.bridge_tab, text="AI Bridge")
        self.notebook.add(self.voice_tab, text="เสียง — Voice")

        self._build_eyes_tab()
        self._build_files_tab()
        self._build_arms_tab()
        self._build_keyboard_tab()
        self._build_safety_tab()
        self._build_bridge_tab()

        self._voice_placeholder = ttk.Label(
            self.voice_tab,
            text="กำลังโหลดโมดูลเสียง...",
            style="TLabel",
        )
        self._voice_placeholder.pack(pady=40)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_notebook_tab_changed)

    def _on_notebook_tab_changed(self, _event: tk.Event) -> None:
        if self.notebook.select() == str(self.voice_tab):
            self._ensure_voice_tab_loaded()

    def _ensure_voice_tab_loaded(self) -> None:
        if self._voice_tab_loaded:
            return
        from voice.ui_tab import VoiceTabView

        for child in self.voice_tab.winfo_children():
            child.destroy()
        self._voice_view = VoiceTabView(
            self.voice_tab,
            status_callback=self._status_var.set,
            on_safety_change=self._poll_safety_status,
        )
        self._voice_tab_loaded = True

    def _build_eyes_tab(self) -> None:
        toolbar = ttk.Frame(self.eyes_tab, style="Panel.TFrame", padding=(10, 8))
        toolbar.pack(fill="x", pady=(0, 8))

        ttk.Label(toolbar, text="จอภาพ:", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        self.monitor_combo = ttk.Combobox(
            toolbar,
            textvariable=self._monitor_var,
            state="readonly",
            width=26,
            values=["[1] Primary Monitor"],
        )
        self.monitor_combo.pack(side="left", padx=(0, 10))

        self.btn_capture = ttk.Button(
            toolbar,
            text="จับภาพหน้าจอ (Capture)",
            style="Accent.TButton",
            command=self._on_capture_clicked,
        )
        self.btn_capture.pack(side="left", padx=(0, 6))

        self.btn_save = ttk.Button(
            toolbar,
            text="บันทึกภาพ (Save PNG)",
            command=self._on_save_png_clicked,
        )
        self.btn_save.pack(side="left", padx=(0, 6))

        self.btn_refresh_win = ttk.Button(
            toolbar,
            text="รีเฟรชหน้าต่าง (Refresh Windows)",
            command=self._on_refresh_windows_clicked,
        )
        self.btn_refresh_win.pack(side="left", padx=(0, 6))

        self.btn_inspect_ui = ttk.Button(
            toolbar,
            text="อ่าน UI Tree (Inspect UI)",
            command=self._on_inspect_ui_clicked,
        )
        self.btn_inspect_ui.pack(side="left", padx=(0, 6))

        self.btn_send_to_arms = ttk.Button(
            toolbar,
            text="ส่งพิกัด → แขน",
            command=self._on_send_selection_to_arms_clicked,
        )
        self.btn_send_to_arms.pack(side="left")

        paned = ttk.PanedWindow(self.eyes_tab, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # Left pane: Screenshot preview
        left_frame = ttk.LabelFrame(paned, text=" ภาพหน้าจอ (Screenshot Preview) ", padding=8)
        paned.add(left_frame, weight=3)

        self.preview_canvas = tk.Canvas(
            left_frame,
            bg="#151521",
            highlightthickness=1,
            highlightbackground=_BORDER,
        )
        self.preview_canvas.pack(fill="both", expand=True)
        self.preview_canvas.bind("<Configure>", self._on_preview_resize)

        ttk.Label(left_frame, textvariable=self._capture_meta_var, style="Muted.TLabel").pack(
            fill="x", pady=(6, 0)
        )

        # Right pane: Windows list (top) + UI Tree (bottom)
        right_paned = ttk.PanedWindow(paned, orient="vertical")
        paned.add(right_paned, weight=2)

        win_frame = ttk.LabelFrame(right_paned, text=" หน้าต่างที่เปิดอยู่ (Open Windows) ", padding=6)
        right_paned.add(win_frame, weight=1)

        win_cols = ("process", "title", "bbox", "hwnd")
        self.win_tree = ttk.Treeview(win_frame, columns=win_cols, show="headings", selectmode="browse")
        self.win_tree.heading("process", text="Process")
        self.win_tree.heading("title", text="Title")
        self.win_tree.heading("bbox", text="BBox")
        self.win_tree.heading("hwnd", text="HWND")
        self.win_tree.column("process", width=110, stretch=False)
        self.win_tree.column("title", width=210, stretch=True)
        self.win_tree.column("bbox", width=130, stretch=False)
        self.win_tree.column("hwnd", width=70, stretch=False)
        self.win_tree.bind("<<TreeviewSelect>>", self._on_window_selected)

        win_scroll_y = ttk.Scrollbar(win_frame, orient="vertical", command=self.win_tree.yview)
        self.win_tree.configure(yscrollcommand=win_scroll_y.set)
        self.win_tree.pack(side="left", fill="both", expand=True)
        win_scroll_y.pack(side="right", fill="y")

        ui_frame = ttk.LabelFrame(right_paned, text=" โครงสร้าง UI Tree (UI Automation) ", padding=6)
        right_paned.add(ui_frame, weight=1)

        ttk.Label(ui_frame, textvariable=self._ui_summary_var, style="Muted.TLabel").pack(
            fill="x", pady=(0, 4)
        )

        ui_tree_container = ttk.Frame(ui_frame, style="Panel.TFrame")
        ui_tree_container.pack(fill="both", expand=True)

        ui_cols = ("name", "automation_id", "bbox")
        self.ui_tree = ttk.Treeview(ui_tree_container, columns=ui_cols, show="tree headings")
        self.ui_tree.heading("#0", text="ControlType")
        self.ui_tree.heading("name", text="Name")
        self.ui_tree.heading("automation_id", text="AutomationId")
        self.ui_tree.heading("bbox", text="BBox")
        self.ui_tree.column("#0", width=155, stretch=False)
        self.ui_tree.column("name", width=165, stretch=True)
        self.ui_tree.column("automation_id", width=105, stretch=False)
        self.ui_tree.column("bbox", width=125, stretch=False)

        ui_scroll_y = ttk.Scrollbar(ui_tree_container, orient="vertical", command=self.ui_tree.yview)
        self.ui_tree.configure(yscrollcommand=ui_scroll_y.set)
        self.ui_tree.pack(side="left", fill="both", expand=True)
        ui_scroll_y.pack(side="right", fill="y")

    def _build_files_tab(self) -> None:
        toolbar = ttk.Frame(self.files_tab, style="Panel.TFrame", padding=(10, 8))
        toolbar.pack(fill="x", pady=(0, 8))

        ttk.Label(toolbar, text="ขอบเขต:", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        self.file_scope_combo = ttk.Combobox(
            toolbar,
            textvariable=self._file_scope_var,
            state="readonly",
            width=26,
            values=["All Drives (ทั้งเครื่อง)"],
        )
        self.file_scope_combo.pack(side="left", padx=(0, 8))

        ttk.Label(toolbar, text="ชื่อไฟล์:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        self.file_query_entry = ttk.Entry(toolbar, textvariable=self._file_query_var, width=22)
        self.file_query_entry.pack(side="left", padx=(0, 8))
        self.file_query_entry.bind("<Return>", lambda _e: self._on_file_search_clicked())

        ttk.Label(toolbar, text="นามสกุล:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        self.file_ext_entry = ttk.Entry(toolbar, textvariable=self._file_ext_var, width=9)
        self.file_ext_entry.pack(side="left", padx=(0, 8))
        self.file_ext_entry.bind("<Return>", lambda _e: self._on_file_search_clicked())

        self.btn_file_search = ttk.Button(
            toolbar,
            text="ค้นหาทั้งเครื่อง/โฟลเดอร์ (Search)",
            style="Accent.TButton",
            command=self._on_file_search_clicked,
        )
        self.btn_file_search.pack(side="left", padx=(0, 6))

        self.btn_file_browse = ttk.Button(
            toolbar,
            text="เปิดดูโฟลเดอร์ (Browse)",
            command=self._on_file_browse_clicked,
        )
        self.btn_file_browse.pack(side="left", padx=(0, 6))

        self.btn_file_up = ttk.Button(
            toolbar,
            text="ขึ้นโฟลเดอร์แม่ (Up)",
            command=self._on_file_up_clicked,
        )
        self.btn_file_up.pack(side="left", padx=(0, 6))

        self.btn_file_copy = ttk.Button(
            toolbar,
            text="คัดลอกตำแหน่ง (Copy Path)",
            command=self._on_copy_file_path_clicked,
        )
        self.btn_file_copy.pack(side="left", padx=(0, 6))

        self.btn_file_send_kb = ttk.Button(
            toolbar,
            text="ส่งตำแหน่ง → คีย์บอร์ด",
            command=self._on_send_file_to_kb_clicked,
        )
        self.btn_file_send_kb.pack(side="left")

        results_frame = ttk.LabelFrame(
            self.files_tab,
            text=" รายการไฟล์และตำแหน่ง (Read-Only File Discovery) ",
            padding=6,
        )
        results_frame.pack(fill="both", expand=True)

        ttk.Label(results_frame, textvariable=self._file_summary_var, style="Muted.TLabel").pack(
            fill="x", pady=(0, 4)
        )

        tree_container = ttk.Frame(results_frame, style="Panel.TFrame")
        tree_container.pack(fill="both", expand=True)

        cols = ("name", "kind", "size", "path")
        self.file_tree = ttk.Treeview(tree_container, columns=cols, show="headings", selectmode="browse")
        self.file_tree.heading("name", text="Name")
        self.file_tree.heading("kind", text="Type")
        self.file_tree.heading("size", text="Size")
        self.file_tree.heading("path", text="Full Path")
        self.file_tree.column("name", width=240, stretch=False)
        self.file_tree.column("kind", width=80, stretch=False)
        self.file_tree.column("size", width=95, stretch=False)
        self.file_tree.column("path", width=650, stretch=True)
        self.file_tree.bind("<<TreeviewSelect>>", self._on_file_selected)
        self.file_tree.bind("<Double-1>", self._on_file_double_click)

        scroll_y = ttk.Scrollbar(tree_container, orient="vertical", command=self.file_tree.yview)
        self.file_tree.configure(yscrollcommand=scroll_y.set)
        self.file_tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        path_bar = ttk.Frame(self.files_tab, style="Panel.TFrame", padding=(10, 6))
        path_bar.pack(fill="x", pady=(8, 0))
        ttk.Label(path_bar, text="ตำแหน่งที่เลือก:", style="Panel.TLabel").pack(side="left", padx=(0, 8))
        self.selected_path_entry = ttk.Entry(
            path_bar,
            textvariable=self._selected_file_path_var,
            state="readonly",
        )
        self.selected_path_entry.pack(side="left", fill="x", expand=True)

    def _build_arms_tab(self) -> None:
        # Top safety & cursor position bar
        top_bar = ttk.Frame(self.arms_tab, style="Panel.TFrame", padding=(12, 10))
        top_bar.pack(fill="x", pady=(0, 10))

        ttk.Checkbutton(
            top_bar,
            text="Dry-Run Mode (ปลอดภัย — ทดสอบโดยไม่ขยับเมาส์จริง)",
            variable=self.arms_dry_run_var,
        ).pack(side="left")

        self.btn_arms_pick_2s = ttk.Button(
            top_bar,
            text="จับพิกัดใน 2 วิ (Pick in 2s)",
            command=self._on_arms_pick_2s_clicked,
        )
        self.btn_arms_pick_2s.pack(side="right", padx=(6, 0))

        self.btn_arms_get_pos = ttk.Button(
            top_bar,
            text="อ่านตำแหน่งเมาส์ (Get Pos)",
            command=self._on_arms_get_pos_clicked,
        )
        self.btn_arms_get_pos.pack(side="right", padx=(6, 0))

        ttk.Label(
            top_bar,
            textvariable=self._cursor_pos_var,
            style="Badge.TLabel",
        ).pack(side="right", padx=(10, 4))

        # Section 1: Move & Click
        move_frame = ttk.LabelFrame(self.arms_tab, text=" เลื่อนเมาส์ & คลิก (Move / Click) ", padding=10)
        move_frame.pack(fill="x", pady=(0, 8))

        ttk.Label(move_frame, text="X:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Entry(move_frame, textvariable=self._arms_x_var, width=8).pack(side="left", padx=(0, 10))

        ttk.Label(move_frame, text="Y:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Entry(move_frame, textvariable=self._arms_y_var, width=8).pack(side="left", padx=(0, 12))

        ttk.Label(move_frame, text="ปุ่ม:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Combobox(
            move_frame,
            textvariable=self._arms_button_var,
            values=["left", "right", "middle"],
            state="readonly",
            width=8,
        ).pack(side="left", padx=(0, 10))

        ttk.Label(move_frame, text="จำนวนคลิก:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Combobox(
            move_frame,
            textvariable=self._arms_clicks_var,
            values=["1", "2"],
            state="readonly",
            width=4,
        ).pack(side="left", padx=(0, 14))

        self.btn_arms_move = ttk.Button(move_frame, text="เลื่อนเมาส์ (Move)", command=self._on_arms_move_clicked)
        self.btn_arms_move.pack(side="left", padx=(0, 6))

        self.btn_arms_click = ttk.Button(
            move_frame,
            text="คลิก (Click)",
            style="Accent.TButton",
            command=self._on_arms_click_clicked,
        )
        self.btn_arms_click.pack(side="left")

        # Section 2: Drag & Drop
        drag_frame = ttk.LabelFrame(self.arms_tab, text=" ลากและวาง (Drag & Drop) ", padding=10)
        drag_frame.pack(fill="x", pady=(0, 8))

        for label, var in [
            ("X1:", self._arms_drag_x1_var),
            ("Y1:", self._arms_drag_y1_var),
            ("X2:", self._arms_drag_x2_var),
            ("Y2:", self._arms_drag_y2_var),
        ]:
            ttk.Label(drag_frame, text=label, style="Panel.TLabel").pack(side="left", padx=(0, 4))
            ttk.Entry(drag_frame, textvariable=var, width=8).pack(side="left", padx=(0, 10))

        ttk.Label(drag_frame, text="ปุ่ม:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Combobox(
            drag_frame,
            textvariable=self._arms_drag_btn_var,
            values=["left", "right"],
            state="readonly",
            width=7,
        ).pack(side="left", padx=(0, 14))

        self.btn_arms_drag = ttk.Button(drag_frame, text="ลากวาง (Drag)", command=self._on_arms_drag_clicked)
        self.btn_arms_drag.pack(side="left")

        # Section 3: Scroll
        scroll_frame = ttk.LabelFrame(self.arms_tab, text=" เลื่อนลูกกลิ้ง (Scroll) ", padding=10)
        scroll_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(scroll_frame, text="dy (แนวตั้ง +ขึ้น/-ลง):", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Entry(scroll_frame, textvariable=self._arms_scroll_dy_var, width=8).pack(side="left", padx=(0, 12))

        ttk.Label(scroll_frame, text="dx (แนวนอน +ขวา/-ซ้าย):", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Entry(scroll_frame, textvariable=self._arms_scroll_dx_var, width=8).pack(side="left", padx=(0, 14))

        self.btn_arms_scroll = ttk.Button(
            scroll_frame,
            text="เลื่อนลูกกลิ้ง (Scroll)",
            command=self._on_arms_scroll_clicked,
        )
        self.btn_arms_scroll.pack(side="left")

        # Action Log
        log_frame = ttk.LabelFrame(self.arms_tab, text=" บันทึกคำสั่งเมาส์ (Action Log) ", padding=6)
        log_frame.pack(fill="both", expand=True)

        log_toolbar = ttk.Frame(log_frame, style="Panel.TFrame")
        log_toolbar.pack(fill="x", pady=(0, 4))
        ttk.Button(log_toolbar, text="ล้าง Log (Clear)", command=self._clear_arms_log).pack(side="right")

        log_container = ttk.Frame(log_frame, style="Panel.TFrame")
        log_container.pack(fill="both", expand=True)

        self.arms_log_text = tk.Text(
            log_container,
            bg="#151521",
            fg=_FG,
            insertbackground=_FG,
            font=("Consolas", 9),
            relief="flat",
            state="disabled",
            wrap="word",
        )
        log_scroll = ttk.Scrollbar(log_container, orient="vertical", command=self.arms_log_text.yview)
        self.arms_log_text.configure(yscrollcommand=log_scroll.set)
        self.arms_log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        self._append_arms_log("พร้อมใช้งาน (Dry-Run Mode เปิดอยู่โดยค่าเริ่มต้นเพื่อความปลอดภัย)")

    def _append_arms_log(self, message: str) -> None:
        self.arms_log_text.configure(state="normal")
        self.arms_log_text.insert("end", f"{message}\n")
        self.arms_log_text.see("end")
        self.arms_log_text.configure(state="disabled")

    def _clear_arms_log(self) -> None:
        self.arms_log_text.configure(state="normal")
        self.arms_log_text.delete("1.0", "end")
        self.arms_log_text.configure(state="disabled")

    def _run_arms_action(self, fn) -> None:
        def _worker() -> None:
            try:
                res: MouseActionResult = fn()
                self._safe_after(lambda r=res: self._on_arms_action_done(r))
            except Exception as exc:
                self._safe_after(lambda err=exc: self._on_arms_action_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_arms_action_done(self, result: MouseActionResult) -> None:
        self._append_arms_log(result.message)
        self._status_var.set(result.message)
        self._refresh_audit_log()
        self._update_safety_status_ui()

    def _on_arms_action_error(self, exc: Exception) -> None:
        msg = f"[ERROR] {exc}"
        self._append_arms_log(msg)
        self._status_var.set(f"คำสั่งเมาส์ไม่สำเร็จ: {exc}")
        self._refresh_audit_log()
        self._update_safety_status_ui()

    def _on_arms_get_pos_clicked(self) -> None:
        x, y = get_cursor_position()
        self._cursor_pos_var.set(f"Cursor: ({x}, {y})")
        self._arms_x_var.set(str(x))
        self._arms_y_var.set(str(y))
        self._append_arms_log(f"cursor position = ({x}, {y})")

    def _on_arms_pick_2s_clicked(self) -> None:
        self.btn_arms_pick_2s.configure(state="disabled")
        self._status_var.set("เลื่อนเมาส์ไปยังจุดเป้าหมาย — กำลังจับพิกัดใน 2 วินาที...")
        self._append_arms_log("กำลังจับพิกัดเมาส์ใน 2 วินาที...")

        def _worker() -> None:
            time.sleep(2.0)
            x, y = get_cursor_position()
            self._safe_after(lambda: self._on_arms_pick_done(x, y))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_arms_pick_done(self, x: int, y: int) -> None:
        self.btn_arms_pick_2s.configure(state="normal")
        self._cursor_pos_var.set(f"Cursor: ({x}, {y})")
        self._arms_x_var.set(str(x))
        self._arms_y_var.set(str(y))
        self._append_arms_log(f"picked coordinates = ({x}, {y})")
        self._status_var.set(f"จับพิกัดได้: ({x}, {y})")

    def _on_arms_move_clicked(self) -> None:
        try:
            x = int(self._arms_x_var.get().strip())
            y = int(self._arms_y_var.get().strip())
        except ValueError:
            self._on_arms_action_error(ValueError("ค่า X และ Y ต้องเป็นตัวเลขจำนวนเต็ม"))
            return
        dry = self.arms_dry_run_var.get()
        self._run_arms_action(lambda: mouse_move(x, y, dry_run=dry))

    def _on_arms_click_clicked(self) -> None:
        try:
            x = int(self._arms_x_var.get().strip())
            y = int(self._arms_y_var.get().strip())
            clicks = int(self._arms_clicks_var.get().strip())
        except ValueError:
            self._on_arms_action_error(ValueError("ค่า X, Y และจำนวนคลิกต้องเป็นตัวเลขจำนวนเต็ม"))
            return
        button = self._arms_button_var.get()
        dry = self.arms_dry_run_var.get()
        self._run_arms_action(lambda: mouse_click(x, y, button=button, clicks=clicks, dry_run=dry))

    def _on_arms_drag_clicked(self) -> None:
        try:
            x1 = int(self._arms_drag_x1_var.get().strip())
            y1 = int(self._arms_drag_y1_var.get().strip())
            x2 = int(self._arms_drag_x2_var.get().strip())
            y2 = int(self._arms_drag_y2_var.get().strip())
        except ValueError:
            self._on_arms_action_error(ValueError("ค่า X1, Y1, X2, Y2 ต้องเป็นตัวเลขจำนวนเต็ม"))
            return
        button = self._arms_drag_btn_var.get()
        dry = self.arms_dry_run_var.get()
        self._run_arms_action(lambda: mouse_drag(x1, y1, x2, y2, button=button, dry_run=dry))

    def _on_arms_scroll_clicked(self) -> None:
        try:
            dy = int(self._arms_scroll_dy_var.get().strip() or "0")
            dx = int(self._arms_scroll_dx_var.get().strip() or "0")
        except ValueError:
            self._on_arms_action_error(ValueError("ค่า dy และ dx ต้องเป็นตัวเลขจำนวนเต็ม"))
            return
        dry = self.arms_dry_run_var.get()
        self._run_arms_action(lambda: mouse_scroll(dy=dy, dx=dx, dry_run=dry))

    def _build_keyboard_tab(self) -> None:
        top_bar = ttk.Frame(self.keyboard_tab, style="Panel.TFrame", padding=(12, 10))
        top_bar.pack(fill="x", pady=(0, 10))

        ttk.Checkbutton(
            top_bar,
            text="Dry-Run Mode (ปลอดภัย — ทดสอบโดยไม่ส่งคีย์จริง)",
            variable=self.kb_dry_run_var,
        ).pack(side="left")

        ttk.Combobox(
            top_bar,
            textvariable=self._kb_delay_var,
            values=["0", "2", "3"],
            state="readonly",
            width=4,
        ).pack(side="right", padx=(6, 0))
        ttk.Label(
            top_bar,
            text="หน่วงเวลาก่อนส่ง (วินาที):",
            style="Panel.TLabel",
        ).pack(side="right")

        # Section 1: Type Text (Thai / English)
        type_frame = ttk.LabelFrame(
            self.keyboard_tab,
            text=" พิมพ์ข้อความ (Type Text — ภาษาไทย / อังกฤษ) ",
            padding=10,
        )
        type_frame.pack(fill="x", pady=(0, 8))

        ttk.Label(type_frame, text="ข้อความ:", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        ttk.Entry(type_frame, textvariable=self._kb_text_var, width=48).pack(
            side="left", fill="x", expand=True, padx=(0, 10)
        )

        ttk.Label(type_frame, text="วิธี:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Combobox(
            type_frame,
            textvariable=self._kb_method_var,
            values=["unicode", "clipboard"],
            state="readonly",
            width=10,
        ).pack(side="left", padx=(0, 10))

        self.btn_kb_type = ttk.Button(
            type_frame,
            text="พิมพ์ข้อความ (Type)",
            style="Accent.TButton",
            command=self._on_kb_type_clicked,
        )
        self.btn_kb_type.pack(side="left")

        # Section 2: Special Keys & Hotkeys
        keys_frame = ttk.LabelFrame(
            self.keyboard_tab,
            text=" ปุ่มพิเศษ & ปุ่มลัด (Special Keys & Hotkeys) ",
            padding=10,
        )
        keys_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(keys_frame, text="ปุ่มพิเศษ:", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Combobox(
            keys_frame,
            textvariable=self._kb_special_key_var,
            values=["enter", "tab", "esc", "backspace", "space", "up", "down", "left", "right", "delete", "f5"],
            state="readonly",
            width=12,
        ).pack(side="left", padx=(0, 8))

        self.btn_kb_press = ttk.Button(
            keys_frame,
            text="กดปุ่ม (Press Key)",
            command=self._on_kb_press_clicked,
        )
        self.btn_kb_press.pack(side="left", padx=(0, 22))

        ttk.Label(keys_frame, text="ปุ่มลัด (เช่น ctrl+a):", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        ttk.Entry(keys_frame, textvariable=self._kb_hotkey_var, width=18).pack(side="left", padx=(0, 8))

        self.btn_kb_hotkey = ttk.Button(
            keys_frame,
            text="กดปุ่มลัด (Hotkey)",
            command=self._on_kb_hotkey_clicked,
        )
        self.btn_kb_hotkey.pack(side="left")

        # Action Log
        log_frame = ttk.LabelFrame(self.keyboard_tab, text=" บันทึกคำสั่งคีย์บอร์ด (Action Log — ไม่เก็บข้อความดิบ) ", padding=6)
        log_frame.pack(fill="both", expand=True)

        log_toolbar = ttk.Frame(log_frame, style="Panel.TFrame")
        log_toolbar.pack(fill="x", pady=(0, 4))
        ttk.Button(log_toolbar, text="ล้าง Log (Clear)", command=self._clear_kb_log).pack(side="right")

        log_container = ttk.Frame(log_frame, style="Panel.TFrame")
        log_container.pack(fill="both", expand=True)

        self.kb_log_text = tk.Text(
            log_container,
            bg="#151521",
            fg=_FG,
            insertbackground=_FG,
            font=("Consolas", 9),
            relief="flat",
            state="disabled",
            wrap="word",
        )
        log_scroll = ttk.Scrollbar(log_container, orient="vertical", command=self.kb_log_text.yview)
        self.kb_log_text.configure(yscrollcommand=log_scroll.set)
        self.kb_log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        self._append_kb_log("พร้อมใช้งาน (Dry-Run Mode เปิดอยู่โดยค่าเริ่มต้น — ไม่บันทึกข้อความที่พิมพ์ลง Log)")

    def _append_kb_log(self, message: str) -> None:
        self.kb_log_text.configure(state="normal")
        self.kb_log_text.insert("end", f"{message}\n")
        self.kb_log_text.see("end")
        self.kb_log_text.configure(state="disabled")

    def _clear_kb_log(self) -> None:
        self.kb_log_text.configure(state="normal")
        self.kb_log_text.delete("1.0", "end")
        self.kb_log_text.configure(state="disabled")

    def _run_kb_action(self, fn, *, dry_run: bool) -> None:
        try:
            delay_s = float(self._kb_delay_var.get().strip() or "0")
        except ValueError:
            delay_s = 0.0

        if not dry_run and delay_s > 0:
            self._status_var.set(f"รอ {delay_s:.0f} วินาที — คลิกที่หน้าต่างเป้าหมาย (เช่น Notepad) ได้เลย...")
            self._append_kb_log(f"กำลังหน่วงเวลา {delay_s:.0f} วินาทีก่อนส่งคีย์...")

        def _worker() -> None:
            try:
                if not dry_run and delay_s > 0:
                    time.sleep(delay_s)
                res: KeyboardActionResult = fn()
                self._safe_after(lambda r=res: self._on_kb_action_done(r))
            except Exception as exc:
                self._safe_after(lambda err=exc: self._on_kb_action_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_kb_action_done(self, result: KeyboardActionResult) -> None:
        self._append_kb_log(result.message)
        self._status_var.set(result.message)
        self._refresh_audit_log()
        self._update_safety_status_ui()

    def _on_kb_action_error(self, exc: Exception) -> None:
        msg = f"[ERROR] {exc}"
        self._append_kb_log(msg)
        self._status_var.set(f"คำสั่งคีย์บอร์ดไม่สำเร็จ: {exc}")
        self._refresh_audit_log()
        self._update_safety_status_ui()

    def _on_kb_type_clicked(self) -> None:
        text = self._kb_text_var.get()
        method = self._kb_method_var.get()
        dry = self.kb_dry_run_var.get()
        self._run_kb_action(lambda: kb_type_text(text, method=method, dry_run=dry), dry_run=dry)

    def _on_kb_press_clicked(self) -> None:
        key = self._kb_special_key_var.get()
        dry = self.kb_dry_run_var.get()
        self._run_kb_action(lambda: kb_press_key(key, dry_run=dry), dry_run=dry)

    def _on_kb_hotkey_clicked(self) -> None:
        raw = self._kb_hotkey_var.get().strip()
        parts = [p.strip() for p in raw.split("+") if p.strip()]
        if not parts:
            self._on_kb_action_error(ValueError("กรุณาระบุปุ่มลัด เช่น ctrl+a"))
            return
        dry = self.kb_dry_run_var.get()
        self._run_kb_action(lambda: kb_hotkey(*parts, dry_run=dry), dry_run=dry)

    def _build_safety_tab(self) -> None:
        # Top Kill Switch bar
        top_bar = ttk.Frame(self.safety_tab, style="Panel.TFrame", padding=(14, 12))
        top_bar.pack(fill="x", pady=(0, 10))

        ttk.Label(top_bar, text="สถานะระบบ:", style="Panel.TLabel").pack(side="left", padx=(0, 8))
        self.safety_status_badge = ttk.Label(
            top_bar,
            textvariable=self.safety_status_var,
            style="Badge.TLabel",
        )
        self.safety_status_badge.pack(side="left", padx=(0, 14))

        ttk.Button(
            top_bar,
            text="หยุดฉุกเฉิน (LOCK)",
            command=self._on_safety_lock_clicked,
        ).pack(side="left", padx=(0, 6))

        ttk.Button(
            top_bar,
            text="ปลดล็อก (UNLOCK)",
            style="Accent.TButton",
            command=self._on_safety_unlock_clicked,
        ).pack(side="left", padx=(0, 14))

        ttk.Label(
            top_bar,
            text="ปุ่มลัดหยุดฉุกเฉิน: Ctrl + Alt + Shift + Esc",
            style="Muted.TLabel",
        ).pack(side="right")

        # Policy toggles
        policy_frame = ttk.LabelFrame(
            self.safety_tab,
            text=" นโยบายความปลอดภัย (Safety Policies) ",
            padding=10,
        )
        policy_frame.pack(fill="x", pady=(0, 8))

        ttk.Checkbutton(
            policy_frame,
            text="Corner Failsafe — ลากเมาส์ชิดมุมซ้ายบนเพื่อหยุดฉุกเฉิน",
            variable=self.safety_corner_var,
            command=self._apply_safety_toggles,
        ).pack(anchor="w", pady=2)

        ttk.Checkbutton(
            policy_frame,
            text="Strict Allowlist — อนุญาตให้ส่งคำสั่งเฉพาะแอปในรายการด้านล่าง",
            variable=self.safety_strict_allowlist_var,
            command=self._apply_safety_toggles,
        ).pack(anchor="w", pady=2)

        ttk.Checkbutton(
            policy_frame,
            text="See-Before-Acting — บังคับต้องมีภาพหน้าจอ/UI ล่าสุดก่อนสั่งงาน",
            variable=self.safety_require_see_var,
            command=self._apply_safety_toggles,
        ).pack(anchor="w", pady=2)

        # Allowlist editor
        allow_frame = ttk.LabelFrame(
            self.safety_tab,
            text=" รายการแอปที่อนุญาต (App Allowlist) ",
            padding=8,
        )
        allow_frame.pack(fill="x", pady=(0, 10))

        allow_bar = ttk.Frame(allow_frame, style="Panel.TFrame")
        allow_bar.pack(fill="x", pady=(0, 6))

        ttk.Label(allow_bar, text="ชื่อโปรเซส (เช่น notepad.exe):", style="Panel.TLabel").pack(side="left", padx=(0, 6))
        ttk.Entry(allow_bar, textvariable=self._safety_allow_entry_var, width=28).pack(side="left", padx=(0, 8))
        ttk.Button(allow_bar, text="เพิ่มแอป (Allow)", command=self._on_safety_add_app).pack(side="left", padx=(0, 6))
        ttk.Button(allow_bar, text="ลบแอปที่เลือก (Remove)", command=self._on_safety_remove_app).pack(side="left")

        self.allowlist_box = tk.Listbox(
            allow_frame,
            height=4,
            bg="#151521",
            fg=_FG,
            selectbackground=_ACCENT_DARK,
            selectforeground="#ffffff",
            relief="flat",
            highlightthickness=1,
            highlightbackground=_BORDER,
            font=("Consolas", 9),
        )
        self.allowlist_box.pack(fill="x")
        self._refresh_allowlist_box()

        # Audit Log Treeview
        audit_frame = ttk.LabelFrame(
            self.safety_tab,
            text=" บันทึกตรวจสอบความปลอดภัย (Audit Log — ไม่เก็บข้อความที่พิมพ์) ",
            padding=6,
        )
        audit_frame.pack(fill="both", expand=True)

        audit_toolbar = ttk.Frame(audit_frame, style="Panel.TFrame")
        audit_toolbar.pack(fill="x", pady=(0, 4))
        ttk.Button(audit_toolbar, text="ล้าง Log (Clear)", command=self._on_safety_clear_audit).pack(side="right", padx=(6, 0))
        ttk.Button(audit_toolbar, text="รีเฟรช Log (Refresh)", command=self._refresh_audit_log).pack(side="right")

        audit_container = ttk.Frame(audit_frame, style="Panel.TFrame")
        audit_container.pack(fill="both", expand=True)

        cols = ("time", "module", "action", "status", "target", "reason")
        self.audit_tree = ttk.Treeview(audit_container, columns=cols, show="headings", selectmode="browse")
        self.audit_tree.heading("time", text="Time (UTC)")
        self.audit_tree.heading("module", text="Module")
        self.audit_tree.heading("action", text="Action")
        self.audit_tree.heading("status", text="Status")
        self.audit_tree.heading("target", text="Target")
        self.audit_tree.heading("reason", text="Reason")
        self.audit_tree.column("time", width=165, stretch=False)
        self.audit_tree.column("module", width=85, stretch=False)
        self.audit_tree.column("action", width=95, stretch=False)
        self.audit_tree.column("status", width=80, stretch=False)
        self.audit_tree.column("target", width=130, stretch=False)
        self.audit_tree.column("reason", width=280, stretch=True)

        audit_scroll = ttk.Scrollbar(audit_container, orient="vertical", command=self.audit_tree.yview)
        self.audit_tree.configure(yscrollcommand=audit_scroll.set)
        self.audit_tree.pack(side="left", fill="both", expand=True)
        audit_scroll.pack(side="right", fill="y")

        self._update_safety_status_ui()
        self._refresh_audit_log()

    def _update_safety_status_ui(self) -> None:
        if self._safety_ctrl.guard.locked:
            reason = self._safety_ctrl.guard.reason or "manual"
            self.safety_status_var.set(f"LOCKED — หยุดฉุกเฉิน ({reason})")
            self.safety_status_badge.configure(foreground="#f38ba8")
            self.header_safety_badge.configure(foreground="#f38ba8")
        else:
            self.safety_status_var.set("UNLOCKED — ปกติ")
            self.safety_status_badge.configure(foreground=_OK)
            self.header_safety_badge.configure(foreground=_OK)

    def _poll_safety_status(self) -> None:
        if self._closing:
            return
        self._update_safety_status_ui()
        self.root.after(500, self._poll_safety_status)

    def _apply_safety_toggles(self) -> None:
        self._safety_ctrl.guard.corner_failsafe_enabled = self.safety_corner_var.get()
        self._safety_ctrl.policy.require_allowlist = self.safety_strict_allowlist_var.get()
        self._safety_ctrl.policy.require_recent_see = self.safety_require_see_var.get()
        self._status_var.set("อัปเดตการตั้งค่าความปลอดภัยแล้ว")

    def _on_safety_lock_clicked(self) -> None:
        self._safety_ctrl.guard.trigger("manual-lock (GUI)")
        self._update_safety_status_ui()
        self._status_var.set("ล็อกระบบฉุกเฉินแล้ว (LOCKED)")

    def _on_safety_unlock_clicked(self) -> None:
        self._safety_ctrl.guard.unlock()
        self._update_safety_status_ui()
        self._status_var.set("ปลดล็อกระบบแล้ว (UNLOCKED)")

    def _refresh_allowlist_box(self) -> None:
        self.allowlist_box.delete(0, "end")
        for app_name in self._safety_ctrl.policy.list_allowlist():
            self.allowlist_box.insert("end", app_name)

    def _on_safety_add_app(self) -> None:
        name = self._safety_allow_entry_var.get().strip()
        if not name:
            return
        self._safety_ctrl.policy.allow_app(name)
        self._safety_allow_entry_var.set("")
        self._refresh_allowlist_box()
        self._status_var.set(f"เพิ่ม {name} เข้า Allowlist แล้ว")

    def _on_safety_remove_app(self) -> None:
        sel = self.allowlist_box.curselection()
        if not sel:
            return
        name = str(self.allowlist_box.get(sel[0]))
        self._safety_ctrl.policy.remove_app(name)
        self._refresh_allowlist_box()
        self._status_var.set(f"ลบ {name} ออกจาก Allowlist แล้ว")

    def _refresh_audit_log(self) -> int:
        for item in self.audit_tree.get_children():
            self.audit_tree.delete(item)
        entries = self._safety_ctrl.audit.recent(limit=200)
        for entry in reversed(entries):
            ts_short = entry.timestamp_utc[:19].replace("T", " ")
            status = "OK" if entry.allowed else "BLOCKED"
            if entry.dry_run:
                status = "DRY-RUN"
            target = entry.target_process or entry.target_window or "-"
            self.audit_tree.insert(
                "",
                "end",
                values=(ts_short, entry.module, entry.action, status, target, entry.reason),
            )
        return len(entries)

    def _on_safety_clear_audit(self) -> None:
        self._safety_ctrl.audit.clear_memory()
        self._refresh_audit_log()
        self._status_var.set("ล้าง Audit Log ในหน่วยความจำแล้ว")

    def _build_bridge_tab(self) -> None:
        top_bar = ttk.Frame(self.bridge_tab, style="Panel.TFrame", padding=(12, 10))
        top_bar.pack(fill="x", pady=(0, 10))

        ttk.Label(
            top_bar,
            text=f"MCP Server: ai-eyes-arms-legs ({len(TOOL_NAMES)} Tools พร้อมเชื่อมต่อ)",
            style="Panel.TLabel",
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left")

        self.btn_bridge_loop = ttk.Button(
            top_bar,
            text="ทดสอบวงจรปิด (Closed-Loop Dry-Run)",
            style="Accent.TButton",
            command=self._on_run_closed_loop_clicked,
        )
        self.btn_bridge_loop.pack(side="right", padx=(6, 0))

        ttk.Button(
            top_bar,
            text="คัดลอก MCP Config (Copy JSON)",
            command=self._on_copy_mcp_config_clicked,
        ).pack(side="right")

        # MCP JSON Config box
        cfg_frame = ttk.LabelFrame(
            self.bridge_tab,
            text=" MCP Client Config (วางในไฟล์ตั้งค่า AI Client เพื่อเชื่อมต่อ) ",
            padding=8,
        )
        cfg_frame.pack(fill="x", pady=(0, 8))

        self._mcp_config_json = json.dumps(get_mcp_config_dict(), indent=2, ensure_ascii=False)
        cfg_text = tk.Text(
            cfg_frame,
            height=9,
            bg="#151521",
            fg=_ACCENT,
            font=("Consolas", 9),
            relief="flat",
        )
        cfg_text.insert("1.0", self._mcp_config_json)
        cfg_text.configure(state="disabled")
        cfg_text.pack(fill="x")

        # Registered tools + Closed-loop test log
        bottom_paned = ttk.PanedWindow(self.bridge_tab, orient="horizontal")
        bottom_paned.pack(fill="both", expand=True)

        tools_frame = ttk.LabelFrame(bottom_paned, text=" เครื่องมือ MCP ที่เปิดให้ AI ใช้ ", padding=6)
        bottom_paned.add(tools_frame, weight=1)

        tools_list = tk.Listbox(
            tools_frame,
            bg="#151521",
            fg=_FG,
            relief="flat",
            highlightthickness=1,
            highlightbackground=_BORDER,
            font=("Consolas", 9),
        )
        for name in TOOL_NAMES:
            tools_list.insert("end", name)
        tools_list.pack(fill="both", expand=True)

        log_frame = ttk.LabelFrame(bottom_paned, text=" ผลทดสอบวงจรปิด (See → Safety → Act → Verify) ", padding=6)
        bottom_paned.add(log_frame, weight=2)

        self.bridge_log_text = tk.Text(
            log_frame,
            bg="#151521",
            fg=_FG,
            font=("Consolas", 9),
            relief="flat",
            state="disabled",
            wrap="word",
        )
        self.bridge_log_text.pack(fill="both", expand=True)
        self._append_bridge_log("กด 'ทดสอบวงจรปิด (Closed-Loop Dry-Run)' เพื่อตรวจการเชื่อมต่อครบทั้ง 4 โมดูล")

    def _append_bridge_log(self, message: str) -> None:
        self.bridge_log_text.configure(state="normal")
        self.bridge_log_text.insert("end", f"{message}\n")
        self.bridge_log_text.see("end")
        self.bridge_log_text.configure(state="disabled")

    def _on_copy_mcp_config_clicked(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self._mcp_config_json)
        self._status_var.set("คัดลอก MCP Config JSON แล้ว")

    def _on_run_closed_loop_clicked(self) -> None:
        self.btn_bridge_loop.configure(state="disabled")
        self._append_bridge_log("--- เริ่มทดสอบวงจรปิด (Dry-Run) ---")
        self._status_var.set("กำลังทดสอบวงจรปิด See → Safety → Act → Verify ...")

        def _worker() -> None:
            try:
                report = run_closed_loop_demo(dry_run=True)
                self._safe_after(lambda r=report: self._on_closed_loop_done(r))
            except Exception as exc:
                self._safe_after(lambda err=exc: self._on_closed_loop_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_closed_loop_done(self, report: ClosedLoopReport) -> None:
        self.btn_bridge_loop.configure(state="normal")
        for step in report.steps:
            mark = "PASS" if step.ok else "FAIL"
            self._append_bridge_log(f"[{mark}] {step.stage}: {step.summary}")
        summary = "สำเร็จครบวงจร" if report.ok else "พบขั้นตอนที่ไม่ผ่าน"
        self._append_bridge_log(f"สรุป: {summary}")
        self._status_var.set(f"ทดสอบวงจรปิด: {summary}")
        self._refresh_audit_log()
        self._update_safety_status_ui()

    def _on_closed_loop_error(self, exc: Exception) -> None:
        self.btn_bridge_loop.configure(state="normal")
        self._append_bridge_log(f"[ERROR] {exc}")
        self._status_var.set(f"ทดสอบวงจรปิดไม่สำเร็จ: {exc}")

    def _send_bbox_center_to_arms(self, bbox: tuple[int, int, int, int]) -> tuple[int, int]:
        cx = (int(bbox[0]) + int(bbox[2])) // 2
        cy = (int(bbox[1]) + int(bbox[3])) // 2
        self._arms_x_var.set(str(cx))
        self._arms_y_var.set(str(cy))
        self._append_arms_log(f"รับพิกัดกึ่งกลางจาก Eyes: ({cx}, {cy}) จาก bbox={bbox}")
        self.notebook.select(self.arms_tab)
        self._status_var.set(f"ส่งพิกัด ({cx}, {cy}) ไปแท็บแขนแล้ว")
        return (cx, cy)

    def _on_send_selection_to_arms_clicked(self) -> None:
        ui_sel = self.ui_tree.selection()
        if ui_sel and ui_sel[0] in self._ui_nodes:
            self._send_bbox_center_to_arms(self._ui_nodes[ui_sel[0]].bbox)
            return
        win_sel = self.win_tree.selection()
        if win_sel:
            target_hwnd = int(win_sel[0])
            for win in self._windows:
                if win.hwnd == target_hwnd:
                    self._send_bbox_center_to_arms(win.bbox)
                    return
        self._status_var.set("กรุณาเลือกหน้าต่างหรือ UI Element ก่อนส่งพิกัดครับ")

    def _send_path_to_keyboard(self, path_str: str) -> None:
        self._kb_text_var.set(path_str)
        self._append_kb_log("รับตำแหน่งไฟล์จากแท็บ Files พร้อมพิมพ์ (ไม่แสดงข้อความดิบใน Log)")
        self.notebook.select(self.keyboard_tab)
        self._status_var.set("ส่งตำแหน่งไฟล์ไปแท็บคีย์บอร์ดแล้ว")

    def _on_send_file_to_kb_clicked(self) -> None:
        path_str = self._selected_file_path_var.get().strip()
        if not path_str:
            self._status_var.set("กรุณาเลือกไฟล์หรือโฟลเดอร์ก่อนส่งครับ")
            return
        self._send_path_to_keyboard(path_str)

    def _build_placeholder_tab(
        self,
        parent: ttk.Frame,
        *,
        title: str,
        subtitle: str,
        items: list[str],
    ) -> None:
        card = ttk.Frame(parent, style="Panel.TFrame", padding=24)
        card.pack(fill="both", expand=True)

        ttk.Label(
            card,
            text=title,
            style="Panel.TLabel",
            font=("Segoe UI", 15, "bold"),
            foreground=_ACCENT,
        ).pack(anchor="w")
        ttk.Label(
            card,
            text=subtitle,
            style="Muted.TLabel",
            font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(4, 16))

        for item in items:
            row = ttk.Label(
                card,
                text=f"  •  {item}",
                style="Panel.TLabel",
                font=("Segoe UI", 10),
            )
            row.pack(anchor="w", pady=4)

        ttk.Label(
            card,
            text="สถานะ: เตรียมโครงสร้างหน้าจอพร้อมเชื่อมต่อโมดูลในเฟสถัดไป",
            background=_PANEL,
            foreground=_OK,
            font=("Segoe UI", 9, "italic"),
        ).pack(anchor="w", pady=(20, 0))

    def _build_status_bar(self) -> None:
        bar = ttk.Frame(self.root, style="Header.TFrame")
        bar.pack(fill="x", side="bottom")
        ttk.Label(bar, textvariable=self._status_var, style="Status.TLabel").pack(side="left", fill="x", expand=True)
        ttk.Label(bar, text="Connected: Eyes + Files + Arms + Keyboard + Safety + AI Bridge", style="Status.TLabel").pack(side="right")

    def _initial_load(self) -> None:
        self._load_monitors()
        self._load_file_scopes()
        self._on_refresh_windows_clicked()

    def _load_file_scopes(self) -> None:
        scope_map: dict[str, list[str] | None] = {"All Drives (ทั้งเครื่อง)": None}
        try:
            for drive in list_drives():
                label = f"Drive {drive.letter} ({drive.free_gb:.1f}/{drive.total_gb:.1f} GB free)"
                scope_map[label] = [drive.letter]
        except Exception:
            pass

        try:
            for name, path_str in get_quick_locations().items():
                scope_map[f"{name} — {path_str}"] = [path_str]
        except Exception:
            pass

        self._file_scope_map = scope_map
        labels = list(scope_map.keys())
        self.file_scope_combo.configure(values=labels)
        if labels:
            self.file_scope_combo.current(0)

    def _selected_file_roots(self) -> list[str] | None:
        return self._file_scope_map.get(self._file_scope_var.get(), None)

    @staticmethod
    def _format_size(entry: FileEntry) -> str:
        if entry.is_dir:
            return "-"
        size = entry.size_bytes
        if size < 1024:
            return f"{size} B"
        if size < 1024 ** 2:
            return f"{size / 1024:.1f} KB"
        if size < 1024 ** 3:
            return f"{size / (1024 ** 2):.1f} MB"
        return f"{size / (1024 ** 3):.2f} GB"

    def _populate_file_entries(self, entries: list[FileEntry]) -> int:
        self._file_entries.clear()
        for item in self.file_tree.get_children():
            self.file_tree.delete(item)

        for idx, entry in enumerate(entries):
            iid = f"f{idx}"
            self._file_entries[iid] = entry
            kind = "Folder" if entry.is_dir else "File"
            self.file_tree.insert(
                "",
                "end",
                iid=iid,
                values=(entry.name, kind, self._format_size(entry), entry.path),
            )
        return len(entries)

    def _set_file_buttons_state(self, state: str) -> None:
        self.btn_file_search.configure(state=state)
        self.btn_file_browse.configure(state=state)
        self.btn_file_up.configure(state=state)

    def _on_file_search_clicked(self) -> None:
        query = self._file_query_var.get().strip()
        ext = self._file_ext_var.get().strip() or None
        roots = self._selected_file_roots()
        scope_label = self._file_scope_var.get()

        self._set_file_buttons_state("disabled")
        self._file_summary_var.set(f"กำลังค้นหา {query!r} ใน {scope_label} ...")
        self._status_var.set(f"กำลังค้นหาไฟล์ใน {scope_label}...")

        def _worker() -> None:
            try:
                res = search_files(
                    query=query,
                    roots=roots,
                    extension=ext,
                    max_results=200,
                    max_depth=8,
                )
                self._safe_after(lambda: self._on_file_search_done(res))
            except Exception as exc:
                self._safe_after(lambda err=exc: self._on_file_op_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_file_search_done(self, result: FileSearchResult) -> None:
        self._set_file_buttons_state("normal")
        self._current_browse_dir = None
        count = self._populate_file_entries(result.entries)
        trunc_note = " (แสดงบางส่วน — จำกัด 200 รายการ)" if result.truncated else ""
        self._file_summary_var.set(f"พบ {count} รายการ{trunc_note}")
        self._status_var.set(f"ค้นหาไฟล์เสร็จสิ้น: พบ {count} รายการ{trunc_note}")

    def _browse_directory(self, folder: str) -> None:
        self._set_file_buttons_state("disabled")
        self._file_summary_var.set(f"กำลังเปิดดูโฟลเดอร์: {folder} ...")
        self._status_var.set(f"กำลังโหลดโฟลเดอร์ {folder}...")

        def _worker() -> None:
            try:
                entries = list_directory(folder, include_hidden=False, max_entries=500)
                self._safe_after(lambda: self._on_browse_done(folder, entries))
            except Exception as exc:
                self._safe_after(lambda err=exc: self._on_file_op_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_browse_done(self, folder: str, entries: list[FileEntry]) -> None:
        self._set_file_buttons_state("normal")
        self._current_browse_dir = folder
        count = self._populate_file_entries(entries)
        self._file_summary_var.set(f"โฟลเดอร์: {folder} ({count} รายการ)")
        self._status_var.set(f"เปิดดูโฟลเดอร์แล้ว ({count} รายการ)")

    def _on_file_op_error(self, exc: Exception) -> None:
        self._set_file_buttons_state("normal")
        self._file_summary_var.set(f"เกิดข้อผิดพลาด: {exc}")
        self._status_var.set(f"ค้นหา/เปิดดูไฟล์ไม่สำเร็จ: {exc}")

    def _on_file_browse_clicked(self) -> None:
        roots = self._selected_file_roots()
        if roots and len(roots) >= 1:
            self._browse_directory(roots[0])
            return
        drives = list_drives()
        if drives:
            self._browse_directory(drives[0].letter)
        else:
            self._status_var.set("ไม่พบไดรฟ์ที่เข้าถึงได้")

    def _on_file_up_clicked(self) -> None:
        base = self._current_browse_dir
        if not base:
            self._on_file_browse_clicked()
            return
        parent = str(Path(base).parent)
        if parent == base:
            self._status_var.set("อยู่ที่ระดับรากของไดรฟ์แล้ว")
            return
        self._browse_directory(parent)

    def _on_file_selected(self, _event: tk.Event) -> None:
        selection = self.file_tree.selection()
        if not selection:
            self._selected_file_path_var.set("")
            return
        entry = self._file_entries.get(selection[0])
        if entry is not None:
            self._selected_file_path_var.set(entry.path)
            self._status_var.set(f"เลือก: {entry.path}")

    def _on_file_double_click(self, _event: tk.Event) -> None:
        selection = self.file_tree.selection()
        if not selection:
            return
        entry = self._file_entries.get(selection[0])
        if entry is not None and entry.is_dir:
            self._browse_directory(entry.path)

    def _on_copy_file_path_clicked(self) -> None:
        path_str = self._selected_file_path_var.get().strip()
        if not path_str:
            self._status_var.set("กรุณาเลือกไฟล์หรือโฟลเดอร์ก่อนคัดลอกตำแหน่งครับ")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(path_str)
        self._status_var.set(f"คัดลอกตำแหน่งแล้ว: {path_str}")

    def _load_monitors(self) -> None:
        try:
            self._monitors = list_monitors()
        except Exception as exc:
            self._status_var.set(f"โหลดรายชื่อจอไม่สำเร็จ: {exc}")
            return

        if not self._monitors:
            return

        labels = [
            f"[{mon.index}] {'All Monitors' if mon.index == 0 else f'Monitor {mon.index}'} ({mon.width}x{mon.height})"
            for mon in self._monitors
        ]
        self.monitor_combo.configure(values=labels)
        default_idx = 1 if len(labels) > 1 else 0
        self.monitor_combo.current(default_idx)

    def _selected_monitor_index(self) -> int:
        idx = self.monitor_combo.current()
        if 0 <= idx < len(self._monitors):
            return self._monitors[idx].index
        return 1

    def _on_capture_clicked(self) -> None:
        monitor_index = self._selected_monitor_index()
        self._status_var.set(f"กำลังจับภาพหน้าจอ (Monitor {monitor_index})...")
        self.btn_capture.configure(state="disabled")

        def _worker() -> None:
            try:
                result = capture_screen(monitor_index=monitor_index, as_base64=True)
                raw = base64.b64decode(result.base64_png) if result.base64_png else b""
                self._safe_after(lambda: self._on_capture_done(result, raw))
            except Exception as exc:
                self._safe_after(lambda err=exc: self._on_capture_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_capture_done(self, result: CaptureResult, png_bytes: bytes) -> None:
        self.btn_capture.configure(state="normal")
        self._last_capture_meta = result
        self._last_capture_bytes = png_bytes
        self._capture_meta_var.set(
            f"ขนาด: {result.width}x{result.height} | BBox: {result.bbox} | Monitor: {result.monitor_index}"
        )
        self._render_preview()
        self._status_var.set(f"จับภาพหน้าจอสำเร็จ ({result.width}x{result.height})")

    def _on_capture_error(self, exc: Exception) -> None:
        self.btn_capture.configure(state="normal")
        self._status_var.set(f"จับภาพไม่สำเร็จ: {exc}")

    def _on_preview_resize(self, _event: tk.Event) -> None:
        if self._last_capture_bytes:
            self._render_preview()

    def _render_preview(self) -> None:
        if not self._last_capture_bytes:
            return

        cw = max(self.preview_canvas.winfo_width(), 100)
        ch = max(self.preview_canvas.winfo_height(), 100)

        img = Image.open(io.BytesIO(self._last_capture_bytes))
        img.thumbnail((cw - 8, ch - 8), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        self._photo_ref = photo  # prevent garbage collection

        self.preview_canvas.delete("all")
        self.preview_canvas.create_image(cw // 2, ch // 2, image=photo, anchor="center")

    def _on_save_png_clicked(self) -> None:
        if not self._last_capture_bytes:
            self._status_var.set("กรุณากด 'จับภาพหน้าจอ (Capture)' ก่อนบันทึกครับ")
            return

        file_path = filedialog.asksaveasfilename(
            parent=self.root,
            title="บันทึกภาพหน้าจอ",
            defaultextension=".png",
            filetypes=[("PNG Image", "*.png")],
            initialfile="eyes_capture.png",
        )
        if not file_path:
            return

        try:
            Path(file_path).write_bytes(self._last_capture_bytes)
            self._status_var.set(f"บันทึกภาพแล้ว: {file_path}")
        except OSError as exc:
            self._status_var.set(f"บันทึกไฟล์ไม่สำเร็จ: {exc}")

    def _on_refresh_windows_clicked(self) -> None:
        self._status_var.set("กำลังดึงรายชื่อหน้าต่างที่เปิดอยู่...")
        self.btn_refresh_win.configure(state="disabled")

        def _worker() -> None:
            try:
                windows = list_windows(include_empty_titles=False, visible_only=True)
                self._safe_after(lambda: self._on_windows_loaded(windows))
            except Exception as exc:
                self._safe_after(lambda err=exc: self._on_windows_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_windows_loaded(self, windows: list[WindowInfo]) -> None:
        self.btn_refresh_win.configure(state="normal")
        self._populate_windows(windows)
        self._status_var.set(f"พบหน้าต่างที่เปิดอยู่ {len(windows)} หน้าต่าง")

    def _on_windows_error(self, exc: Exception) -> None:
        self.btn_refresh_win.configure(state="normal")
        self._status_var.set(f"ดึงรายชื่อหน้าต่างไม่สำเร็จ: {exc}")

    def _populate_windows(self, windows: list[WindowInfo]) -> None:
        self._windows = windows
        for item in self.win_tree.get_children():
            self.win_tree.delete(item)

        for win in windows:
            proc = win.process_name or "?"
            bbox_str = f"({win.bbox[0]}, {win.bbox[1]}, {win.bbox[2]}, {win.bbox[3]})"
            self.win_tree.insert(
                "",
                "end",
                iid=str(win.hwnd),
                values=(proc, win.title, bbox_str, str(win.hwnd)),
            )

    def _on_window_selected(self, _event: tk.Event) -> None:
        selection = self.win_tree.selection()
        if not selection:
            self._selected_hwnd = None
            return
        try:
            self._selected_hwnd = int(selection[0])
            values = self.win_tree.item(selection[0], "values")
            if values:
                self._status_var.set(f"เลือกหน้าต่าง: {values[1]} (HWND={self._selected_hwnd})")
        except ValueError:
            self._selected_hwnd = None

    def _on_inspect_ui_clicked(self) -> None:
        target_hwnd = self._selected_hwnd
        self._status_var.set(
            f"กำลังอ่าน UI Tree ({f'HWND={target_hwnd}' if target_hwnd else 'Foreground'})..."
        )
        self.btn_inspect_ui.configure(state="disabled")

        def _worker() -> None:
            try:
                node = inspect_ui_tree(hwnd=target_hwnd, max_depth=3, max_nodes=80, visible_only=True)
                self._safe_after(lambda: self._on_ui_tree_loaded(node))
            except Exception as exc:
                self._safe_after(lambda err=exc: self._on_ui_tree_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_ui_tree_loaded(self, node: UIElementNode | None) -> None:
        self.btn_inspect_ui.configure(state="normal")
        count = self._populate_ui_tree(node)
        if node is None:
            self._ui_summary_var.set("ไม่พบ UI Control ที่เข้าถึงได้สำหรับหน้าต่างนี้")
            self._status_var.set("อ่าน UI Tree ไม่พบข้อมูล")
        else:
            self._ui_summary_var.set(f"Root: {node.control_type} — {node.name!r} (รวม {count} nodes)")
            self._status_var.set(f"อ่าน UI Tree สำเร็จ ({count} nodes)")

    def _on_ui_tree_error(self, exc: Exception) -> None:
        self.btn_inspect_ui.configure(state="normal")
        self._status_var.set(f"อ่าน UI Tree ไม่สำเร็จ: {exc}")

    def _populate_ui_tree(self, root_node: UIElementNode | None) -> int:
        self._ui_nodes.clear()
        for item in self.ui_tree.get_children():
            self.ui_tree.delete(item)

        if root_node is None:
            return 0

        total = 0

        def _insert(parent_id: str, node: UIElementNode, expand: bool = False) -> None:
            nonlocal total
            total += 1
            bbox_str = f"({node.bbox[0]}, {node.bbox[1]}, {node.bbox[2]}, {node.bbox[3]})"
            item_id = self.ui_tree.insert(
                parent_id,
                "end",
                text=node.control_type or "Control",
                values=(node.name, node.automation_id, bbox_str),
                open=expand,
            )
            self._ui_nodes[item_id] = node
            for child in node.children:
                _insert(item_id, child, expand=False)

        _insert("", root_node, expand=True)
        return total


def run_app(auto_refresh: bool = True) -> None:
    """Launch the AI Eyes, Arms & Keyboard desktop control center.

    Uses the modern PySide6 Qt6 UI by default; pass ``--tk`` to run legacy Tkinter.
    """
    import sys

    if "--tk" not in sys.argv:
        try:
            from app.qt_app import run_qt_app

            run_qt_app(auto_refresh=auto_refresh)
            return
        except ImportError:
            pass

    dpi_mode = enable_dpi_awareness()
    root = tk.Tk()
    ControlCenterApp(root, dpi_mode=dpi_mode, auto_refresh=auto_refresh)
    root.mainloop()
