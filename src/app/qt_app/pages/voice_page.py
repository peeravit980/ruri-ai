"""Primary landing screen: modern Voice AI Assistant page for PySide6."""

from __future__ import annotations

import html
import math
import os
import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.qt_app.theme import PALETTE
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

_BRAIN_MODE_LABELS = {
    "เชื่อมแชต AI (MCP Bridge)": "chat_bridge",
    "Gemini API โดยตรง": "gemini_direct",
}
_BRAIN_MODE_BY_ID = {v: k for k, v in _BRAIN_MODE_LABELS.items()}


class _VoiceSignalBridge(QObject):
    state_changed = Signal(str)
    log_added = Signal(str, str)
    level_changed = Signal(float)
    safety_changed = Signal()
    mics_loaded = Signal(list)
    target_picked = Signal(object, str)
    status_changed = Signal(str)


class MicOrbWidget(QWidget):
    """Animated glowing AI Voice orb that pulses with microphone energy."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(112, 112)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._listening = False
        self._speaking = False
        self._level = 0.0
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, *, listening: bool, speaking: bool = False) -> None:
        self._listening = listening
        self._speaking = speaking
        self.update()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    def _tick(self) -> None:
        speed = 0.22 if (self._listening or self._speaking) else 0.06
        self._phase = (self._phase + speed) % (math.pi * 2)
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2, self.height() / 2
        pulse = (math.sin(self._phase) + 1.0) * 0.5
        energy = max(self._level, 0.25 + 0.25 * pulse if self._speaking else 0.0)

        if self._speaking:
            c_main = QColor(PALETTE["purple"])
            c_ring = QColor(PALETTE["cyan"])
        elif self._listening:
            c_main = QColor(PALETTE["cyan"])
            c_ring = QColor(PALETTE["primary"])
        else:
            c_main = QColor(PALETTE["primary"])
            c_ring = QColor(PALETTE["border_strong"])

        # Outer reactive halo
        halo_r = 38.0 + pulse * (10.0 if self._listening else 4.0) + energy * 12.0
        halo = QRadialGradient(cx, cy, halo_r)
        halo_col = QColor(c_main)
        halo_col.setAlpha(120 if (self._listening or self._speaking) else 65)
        halo.setColorAt(0.0, halo_col)
        halo_col_end = QColor(c_main)
        halo_col_end.setAlpha(0)
        halo.setColorAt(1.0, halo_col_end)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(int(cx - halo_r), int(cy - halo_r), int(halo_r * 2), int(halo_r * 2))

        # Crisp ring
        ring_r = 37.0 + energy * 5.0
        p.setPen(QPen(c_ring, 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(int(cx - ring_r), int(cy - ring_r), int(ring_r * 2), int(ring_r * 2))

        # Core sphere
        core_r = 31.0
        core = QRadialGradient(cx - 8, cy - 10, core_r * 1.4)
        core.setColorAt(0.0, c_main.lighter(135))
        core.setColorAt(0.65, c_main)
        core.setColorAt(1.0, QColor("#181C30"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(core))
        p.drawEllipse(int(cx - core_r), int(cy - core_r), int(core_r * 2), int(core_r * 2))

        # Inner waveform bars
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#F8FAFC"))
        offsets = [-12, -6, 0, 6, 12]
        base_h = [10, 18, 26, 18, 10]
        for i, dx in enumerate(offsets):
            if self._listening or self._speaking:
                wave = (math.sin(self._phase * 2.2 + i * 0.9) + 1.0) * 0.5
                h = 8 + (base_h[i] - 4) * (0.45 + 0.55 * wave + energy * 0.35)
                h = min(32.0, h)
            else:
                h = base_h[i] * 0.65
            p.drawRoundedRect(int(cx + dx - 2), int(cy - h / 2), 4, int(h), 2, 2)


class VoicePage(QWidget):
    """Voice AI Assistant main landing page backed by ``VoiceController``."""

    def __init__(
        self,
        *,
        status_callback: Callable[[str], None] | None = None,
        on_safety_change: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._status_callback = status_callback
        self._on_safety_change = on_safety_change
        self._closing = False
        self._reply_busy = False
        self._api_visible = False
        self._mic_map: dict[str, int | None] = {"Default Microphone (อัตโนมัติ)": None}
        self._signals = _VoiceSignalBridge(self)

        env_key = os.environ.get("GEMINI_API_KEY", "").strip()
        default_brain_mode = "chat_bridge"
        default_stt = "google_free"
        default_tts = "gtts_thai"
        default_voice = THAI_GOOGLE_FEMALE_VOICE

        self._chat_target_cfg: ChatTargetConfig = load_chat_target_config()

        self.controller = VoiceController(
            api_key=env_key or None,
            brain_mode=default_brain_mode,
            stt_engine=default_stt,
            brain_model=VOICE_MODEL_CHOICES[0],
            thinking_level=THINKING_LEVEL_CHOICES[0],
            fast_router_enabled=True,
            wake_word_enabled=True,
            wake_words=list(DEFAULT_WAKE_WORDS),
            tts_engine=default_tts,
            tts_voice=default_voice,
            dry_run=True,
            auto_send_chat_enabled=True,
            chat_target_config=self._chat_target_cfg,
            on_state=self._signals.state_changed.emit,
            on_log=self._signals.log_added.emit,
            on_level=self._signals.level_changed.emit,
            on_safety_change=self._signals.safety_changed.emit,
        )

        self._signals.state_changed.connect(self._on_state_changed)
        self._signals.log_added.connect(self.append_log)
        self._signals.level_changed.connect(self._on_level_changed)
        self._signals.safety_changed.connect(self._notify_safety_change)
        self._signals.mics_loaded.connect(self._apply_mic_list)
        self._signals.target_picked.connect(self._on_target_picked)
        self._signals.status_changed.connect(self._set_status)

        self._build_ui(env_key, default_brain_mode, default_stt, default_tts, default_voice)

        self.append_log(
            "System",
            "Ruri AI พร้อมใช้งาน — โหมดประหยัดโทเค็น (ไม่ใช้ API): เชื่อมแชต สมองAI + Fast-Path 0-Token + STT google_free + เสียงผู้หญิงไทย gtts_thai",
        )

        self._reply_timer = QTimer(self)
        self._reply_timer.setInterval(400)
        self._reply_timer.timeout.connect(self._poll_replies)
        self._reply_timer.start()

    # ------------------------------------------------------------------ UI
    def _build_ui(
        self,
        env_key: str,
        default_brain_mode: str,
        default_stt: str,
        default_tts: str,
        default_voice: str,
    ) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        # Page header
        hdr = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("Ruri AI — ผู้ช่วยเสียง")
        title.setObjectName("PageTitle")
        sub = QLabel("สั่งงานด้วยเสียงหรือข้อความภาษาไทย — เชื่อมต่อแชต สมองAI อัตโนมัติ")
        sub.setObjectName("Muted")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        hdr.addLayout(title_box)
        hdr.addStretch()

        self.target_badge = QLabel(self._format_chat_target_badge(self._chat_target_cfg))
        self.target_badge.setObjectName("BadgeInfo")
        hdr.addWidget(self.target_badge)

        self.state_badge = QLabel("ปิดไมค์")
        self.state_badge.setObjectName("BadgeWarn")
        hdr.addWidget(self.state_badge)
        root.addLayout(hdr)

        # Hero Voice Card
        hero = QFrame()
        hero.setObjectName("HeroCard")
        hero_lay = QHBoxLayout(hero)
        hero_lay.setContentsMargins(20, 16, 20, 16)
        hero_lay.setSpacing(20)

        self.orb = MicOrbWidget()
        self.orb.clicked.connect(self.toggle_listening)
        hero_lay.addWidget(self.orb)

        hero_mid = QVBoxLayout()
        hero_mid.setSpacing(8)
        self.hero_headline = QLabel("พร้อมรับคำสั่งเสียงแล้ว")
        self.hero_headline.setStyleSheet("font-size: 13pt; font-weight: 700; color: #F8FAFC;")
        hero_mid.addWidget(self.hero_headline)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_toggle = QPushButton("เริ่มฟังต่อเนื่อง (Start)")
        self.btn_toggle.setObjectName("PrimaryBtn")
        self.btn_toggle.setMinimumHeight(40)
        self.btn_toggle.clicked.connect(self.toggle_listening)
        btn_row.addWidget(self.btn_toggle)

        self.btn_ptt = QPushButton("กดพูด 1 ครั้ง (4 วิ)")
        self.btn_ptt.setObjectName("CyanBtn")
        self.btn_ptt.setMinimumHeight(40)
        self.btn_ptt.clicked.connect(self._on_ptt)
        btn_row.addWidget(self.btn_ptt)

        self.btn_test_tts = QPushButton("ทดสอบเสียง")
        self.btn_test_tts.setMinimumHeight(40)
        self.btn_test_tts.clicked.connect(self._on_test_tts)
        btn_row.addWidget(self.btn_test_tts)

        self.btn_dispatch_now = QPushButton("ส่งเข้าแชตตอนนี้")
        self.btn_dispatch_now.setMinimumHeight(40)
        self.btn_dispatch_now.clicked.connect(self._on_dispatch_now)
        btn_row.addWidget(self.btn_dispatch_now)

        btn_reset = QPushButton("ล้างแชต")
        self.btn_reset = btn_reset
        btn_reset.setMinimumHeight(40)
        btn_reset.clicked.connect(self._on_reset_chat)
        btn_row.addWidget(btn_reset)
        btn_row.addStretch()
        hero_mid.addLayout(btn_row)

        lvl_row = QHBoxLayout()
        lvl_lbl = QLabel("ระดับไมค์:")
        lvl_lbl.setObjectName("Muted")
        lvl_row.addWidget(lvl_lbl)
        self.level_bar = QProgressBar()
        self.level_bar.setRange(0, 100)
        self.level_bar.setValue(0)
        self.level_bar.setTextVisible(False)
        self.level_bar.setFixedHeight(8)
        lvl_row.addWidget(self.level_bar, 1)
        hero_mid.addLayout(lvl_row)

        hero_lay.addLayout(hero_mid, 1)
        root.addWidget(hero)

        # Quick Settings Card
        cfg_card = QFrame()
        cfg_card.setObjectName("Card")
        cfg_lay = QVBoxLayout(cfg_card)
        cfg_lay.setContentsMargins(14, 12, 14, 12)
        cfg_lay.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.addWidget(QLabel("โหมด:"))
        self.brain_mode_combo = QComboBox()
        self.brain_mode_combo.addItems(list(_BRAIN_MODE_LABELS.keys()))
        self.brain_mode_combo.setCurrentText(_BRAIN_MODE_BY_ID[default_brain_mode])
        self.brain_mode_combo.currentTextChanged.connect(lambda _: self._sync_config())
        row1.addWidget(self.brain_mode_combo, 2)

        row1.addWidget(QLabel("STT:"))
        self.stt_combo = QComboBox()
        self.stt_combo.addItems(["google_free", "gemini"])
        self.stt_combo.setCurrentText(default_stt)
        self.stt_combo.currentTextChanged.connect(lambda _: self._sync_config())
        row1.addWidget(self.stt_combo, 1)

        row1.addWidget(QLabel("TTS:"))
        self.tts_combo = QComboBox()
        self.tts_combo.addItems(["gtts_thai", "edge_thai", "gemini", "sapi", "off"])
        self.tts_combo.setCurrentText(default_tts)
        self.tts_combo.currentTextChanged.connect(lambda _: self._sync_config())
        row1.addWidget(self.tts_combo, 1)

        row1.addWidget(QLabel("เสียง:"))
        self.voice_combo = QComboBox()
        self.voice_combo.addItems(ALL_TTS_VOICES)
        self.voice_combo.setCurrentText(default_voice)
        self.voice_combo.currentTextChanged.connect(lambda _: self._sync_config())
        row1.addWidget(self.voice_combo, 2)
        cfg_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.auto_send_chk = QCheckBox("ส่งไปแชตอัตโนมัติ")
        self.auto_send_chk.setChecked(default_brain_mode == "chat_bridge")
        self.auto_send_chk.toggled.connect(lambda _: self._sync_config())
        row2.addWidget(self.auto_send_chk)

        row2.addWidget(QLabel("หน้าต่าง:"))
        self.chat_win_edit = QLineEdit(self._chat_target_cfg.window_keyword)
        self.chat_win_edit.setFixedWidth(120)
        self.chat_win_edit.editingFinished.connect(self._sync_config)
        row2.addWidget(self.chat_win_edit)

        row2.addWidget(QLabel("ชื่อแชต:"))
        self.chat_name_edit = QLineEdit(self._chat_target_cfg.chat_name)
        self.chat_name_edit.setFixedWidth(110)
        self.chat_name_edit.editingFinished.connect(self._sync_config)
        row2.addWidget(self.chat_name_edit)

        self.btn_pick_target = QPushButton("จับจุดช่องแชต (3 วิ)")
        self.btn_pick_target.clicked.connect(self._on_pick_target)
        row2.addWidget(self.btn_pick_target)

        row2.addWidget(QLabel("ไมค์:"))
        self.mic_combo = QComboBox()
        self.mic_combo.addItems(list(self._mic_map.keys()))
        self.mic_combo.currentTextChanged.connect(lambda _: self._sync_config())
        row2.addWidget(self.mic_combo, 1)

        btn_refresh_mic = QPushButton("รีเฟรช")
        btn_refresh_mic.clicked.connect(self._refresh_mics)
        row2.addWidget(btn_refresh_mic)
        cfg_lay.addLayout(row2)

        # Collapsible advanced section
        self.btn_adv = QPushButton("▸ ตั้งค่าขั้นสูง (API Key / Wake Word / Fast-Path)")
        self.btn_adv.setObjectName("LinkBtn")
        self.btn_adv.setCheckable(True)
        self.btn_adv.toggled.connect(self._toggle_advanced)
        cfg_lay.addWidget(self.btn_adv)

        self.adv_frame = QWidget()
        self.adv_frame.setVisible(False)
        adv_lay = QVBoxLayout(self.adv_frame)
        adv_lay.setContentsMargins(0, 4, 0, 0)
        adv_lay.setSpacing(6)

        adv_r1 = QHBoxLayout()
        adv_r1.addWidget(QLabel("GEMINI_API_KEY:"))
        self.api_key_edit = QLineEdit(env_key)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("เว้นว่างได้หากใช้โหมด MCP Bridge + เสียงไทยฟรี")
        self.api_key_edit.textChanged.connect(lambda _: self._sync_config())
        self.api_key_edit.editingFinished.connect(self._sync_config)
        adv_r1.addWidget(self.api_key_edit, 2)

        btn_paste = QPushButton("วาง")
        btn_paste.clicked.connect(self._paste_api_key)
        adv_r1.addWidget(btn_paste)

        self.btn_show_key = QPushButton("แสดง")
        self.btn_show_key.clicked.connect(self._toggle_api_visible)
        adv_r1.addWidget(self.btn_show_key)

        adv_r1.addWidget(QLabel("โมเดล:"))
        self.model_combo = QComboBox()
        self.model_combo.addItems(VOICE_MODEL_CHOICES)
        self.model_combo.currentTextChanged.connect(lambda _: self._sync_config())
        adv_r1.addWidget(self.model_combo, 1)

        adv_r1.addWidget(QLabel("Thinking:"))
        self.thinking_combo = QComboBox()
        self.thinking_combo.addItems(THINKING_LEVEL_CHOICES)
        self.thinking_combo.currentTextChanged.connect(lambda _: self._sync_config())
        adv_r1.addWidget(self.thinking_combo)
        adv_lay.addLayout(adv_r1)

        adv_r2 = QHBoxLayout()
        self.wake_chk = QCheckBox("เปิดคำปลุก (Wake Word)")
        self.wake_chk.setChecked(True)
        self.wake_chk.toggled.connect(lambda _: self._sync_config())
        adv_r2.addWidget(self.wake_chk)

        self.wake_words_edit = QLineEdit(", ".join(DEFAULT_WAKE_WORDS))
        self.wake_words_edit.editingFinished.connect(self._sync_config)
        adv_r2.addWidget(self.wake_words_edit, 1)

        self.fast_chk = QCheckBox("Fast-Path สั่งไว")
        self.fast_chk.setChecked(True)
        self.fast_chk.toggled.connect(lambda _: self._sync_config())
        adv_r2.addWidget(self.fast_chk)

        self.dry_run_chk = QCheckBox("Dry-Run")
        self.dry_run_chk.setChecked(True)
        self.dry_run_chk.toggled.connect(lambda _: self._sync_config())
        adv_r2.addWidget(self.dry_run_chk)
        adv_lay.addLayout(adv_r2)

        cfg_lay.addWidget(self.adv_frame)
        root.addWidget(cfg_card)

        # Transcript Card
        log_card = QFrame()
        log_card.setObjectName("Card")
        log_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        log_lay = QVBoxLayout(log_card)
        log_lay.setContentsMargins(14, 12, 14, 12)
        log_lay.setSpacing(8)

        log_hdr = QHBoxLayout()
        lbl = QLabel("บทสนทนาและประวัติคำสั่ง (Transcript & Bridge Log)")
        lbl.setObjectName("SectionTitle")
        log_hdr.addWidget(lbl)
        log_hdr.addStretch()
        log_hint = QLabel("พูดว่า 'หยุดฉุกเฉิน' เพื่อล็อกระบบทันที")
        log_hint.setObjectName("Muted")
        log_hdr.addWidget(log_hint)
        log_lay.addLayout(log_hdr)

        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        log_lay.addWidget(self.log_view, 1)

        send_row = QHBoxLayout()
        send_row.setSpacing(8)
        self.cmd_edit = QLineEdit()
        self.cmd_edit.setPlaceholderText("พิมพ์คำสั่งทดสอบหรือข้อความคุยกับ AI ที่นี่แล้วกด Enter...")
        self.cmd_edit.setMinimumHeight(36)
        self.cmd_edit.returnPressed.connect(self._on_send_text)
        send_row.addWidget(self.cmd_edit, 1)

        self.btn_send = QPushButton("ส่งคำสั่ง")
        self.btn_send.setObjectName("PrimaryBtn")
        self.btn_send.setMinimumHeight(36)
        self.btn_send.clicked.connect(self._on_send_text)
        send_row.addWidget(self.btn_send)
        log_lay.addLayout(send_row)

        root.addWidget(log_card, 1)

    # ------------------------------------------------------------------ Helpers
    def _set_status(self, text: str) -> None:
        if self._status_callback is not None:
            self._status_callback(text)

    def _notify_safety_change(self) -> None:
        if self._on_safety_change is not None:
            self._on_safety_change()

    def _toggle_advanced(self, checked: bool) -> None:
        self.adv_frame.setVisible(checked)
        self.btn_adv.setText(
            ("▾ " if checked else "▸ ") + "ตั้งค่าขั้นสูง (API Key / Wake Word / Fast-Path)"
        )

    def _paste_api_key(self) -> None:
        text = QApplication.clipboard().text().strip()
        if text:
            self.api_key_edit.setText(text)
            self._sync_config()

    def _toggle_api_visible(self) -> None:
        self._api_visible = not self._api_visible
        self.api_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if self._api_visible else QLineEdit.EchoMode.Password
        )
        self.btn_show_key.setText("ซ่อน" if self._api_visible else "แสดง")

    @staticmethod
    def _format_chat_target_badge(cfg: ChatTargetConfig) -> str:
        name = (cfg.chat_name or "").strip()
        if cfg.target_x is not None and cfg.target_y is not None:
            label = (name or cfg.target_title or cfg.window_keyword or "target")[:18]
            return f"เป้า: {label} @ ({cfg.target_x},{cfg.target_y})"
        return f"เป้า: {name}" if name else f"เป้า: {cfg.window_keyword}"

    def _build_chat_target_config(self) -> ChatTargetConfig:
        kw = self.chat_win_edit.get_text() if hasattr(self.chat_win_edit, "get_text") else self.chat_win_edit.text().strip()
        return self._chat_target_cfg.model_copy(
            update={
                "command_text": self._chat_target_cfg.command_text or DEFAULT_CHAT_COMMAND,
                "window_keyword": kw or self._chat_target_cfg.window_keyword,
                "chat_name": self.chat_name_edit.text().strip(),
            }
        )

    def _sync_config(self) -> None:
        self._chat_target_cfg = self._build_chat_target_config()
        self.target_badge.setText(self._format_chat_target_badge(self._chat_target_cfg))
        wake_words = [w.strip() for w in self.wake_words_edit.text().split(",") if w.strip()] or list(DEFAULT_WAKE_WORDS)
        brain_mode = _BRAIN_MODE_LABELS.get(self.brain_mode_combo.currentText(), "chat_bridge")
        self.controller.update_config(
            api_key=self.api_key_edit.text().strip(),
            brain_mode=brain_mode,
            stt_engine=self.stt_combo.currentText().strip() or "google_free",
            brain_model=self.model_combo.currentText().strip() or VOICE_MODEL_CHOICES[0],
            thinking_level=self.thinking_combo.currentText().strip() or "auto",
            fast_router_enabled=self.fast_chk.isChecked(),
            wake_word_enabled=self.wake_chk.isChecked(),
            wake_words=wake_words,
            tts_engine=self.tts_combo.currentText().strip() or "gtts_thai",
            tts_voice=self.voice_combo.currentText().strip() or THAI_GOOGLE_FEMALE_VOICE,
            dry_run=self.dry_run_chk.isChecked(),
            device=self._mic_map.get(self.mic_combo.currentText()),
            auto_send_chat_enabled=self.auto_send_chk.isChecked(),
            chat_target_config=self._chat_target_cfg,
        )

    # ------------------------------------------------------------------ Actions
    def toggle_listening(self) -> None:
        if self.controller.is_listening:
            self.controller.stop_listening()
            self.btn_toggle.setText("เริ่มฟังต่อเนื่อง (Start)")
            return
        self._sync_config()
        if (self.controller.brain_mode == "gemini_direct" or self.controller.stt_engine == "gemini") and not self.controller.api_key:
            self.append_log("Error", "กรุณาใส่ GEMINI_API_KEY หรือเปลี่ยนโหมดเป็น 'เชื่อมแชต AI (MCP Bridge)' + STT 'google_free'")
            return
        try:
            self.controller.start_listening()
            self.btn_toggle.setText("หยุดฟัง (Stop)")
        except Exception as exc:
            self.append_log("Error", f"เปิดไมค์ไม่สำเร็จ: {exc}")

    def _on_ptt(self) -> None:
        self._sync_config()
        if (self.controller.brain_mode == "gemini_direct" or self.controller.stt_engine == "gemini") and not self.controller.api_key:
            self.append_log("Error", "กรุณาใส่ GEMINI_API_KEY หรือเปลี่ยน STT เป็น 'google_free'")
            return
        self.controller.listen_once(duration_s=4.0)

    def _on_test_tts(self) -> None:
        self._sync_config()
        if self.controller.tts_engine == "gemini" and not self.controller.api_key:
            self.append_log("Error", "ยังไม่ได้ใส่ GEMINI_API_KEY สำหรับ Gemini TTS — ระบบจะสลับไปเสียงไทยสำรองให้")
        self.append_log("System", f"กำลังทดสอบเสียง ({self.controller.tts_engine} / {self.controller.tts_voice})...")

        def _worker() -> None:
            try:
                self.controller._speak_safe("สวัสดีค่ะ ระบบเสียงภาษาไทยของ รูริ เอไอ พร้อมใช้งานแล้วค่ะ")
            except Exception as exc:
                self._signals.log_added.emit("Error", f"ทดสอบเสียงไม่สำเร็จ: {exc}")
            finally:
                self._signals.state_changed.emit(self.controller._default_idle_state())

        threading.Thread(target=_worker, daemon=True).start()

    def _on_dispatch_now(self) -> None:
        self._sync_config()

        def _worker() -> None:
            try:
                self.controller.dispatch_pending_to_chat()
            except Exception as exc:
                self._signals.log_added.emit("Error", f"ส่งเข้าแชตไม่สำเร็จ: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_reset_chat(self) -> None:
        self.log_view.clear()
        self.controller.reset_conversation()

    def _on_send_text(self) -> None:
        text = self.cmd_edit.text().strip()
        if not text:
            return
        self._sync_config()
        if self.controller.brain_mode == "gemini_direct" and not self.controller.api_key:
            self.append_log("Error", "กรุณาใส่ GEMINI_API_KEY ก่อนใช้โหมด Gemini API โดยตรง (หรือสลับเป็น MCP Bridge)")
            return
        self.cmd_edit.clear()

        def _worker() -> None:
            try:
                self.controller.handle_text_command(text)
            except Exception as exc:
                self._signals.log_added.emit("Error", f"ส่งคำสั่งไม่สำเร็จ: {exc}")
                self._signals.state_changed.emit(self.controller._default_idle_state())

        threading.Thread(target=_worker, daemon=True).start()

    def _refresh_mics(self) -> None:
        def _worker() -> None:
            try:
                from voice.audio import list_input_devices

                devs = list_input_devices()
                self._signals.mics_loaded.emit(devs)
            except Exception as exc:
                self._signals.log_added.emit("Error", f"ค้นหาไมโครโฟนไม่สำเร็จ: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_mic_list(self, devs: list) -> None:
        self._mic_map = {"Default Microphone (อัตโนมัติ)": None}
        for d in devs:
            label = f"[{d['index']}] {d['name']}"
            self._mic_map[label] = int(d["index"])
        current = self.mic_combo.currentText()
        self.mic_combo.blockSignals(True)
        self.mic_combo.clear()
        self.mic_combo.addItems(list(self._mic_map.keys()))
        if current in self._mic_map:
            self.mic_combo.setCurrentText(current)
        self.mic_combo.blockSignals(False)
        self.append_log("System", f"พบไมโครโฟน {len(devs)} อุปกรณ์")

    def _on_pick_target(self) -> None:
        self._sync_config()
        self.btn_pick_target.setEnabled(False)
        self.append_log("System", "วางเมาส์บนช่องพิมพ์ของแชต สมองAI ภายใน 3 วินาที...")

        def _worker() -> None:
            try:
                time.sleep(3.0)
                cfg = pick_chat_target_at_cursor(self._chat_target_cfg)
                self._signals.target_picked.emit(cfg, "")
            except Exception as exc:
                self._signals.target_picked.emit(None, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_target_picked(self, cfg: object, err: str) -> None:
        self.btn_pick_target.setEnabled(True)
        if cfg is None:
            self.append_log("Error", f"จับจุดช่องแชตไม่สำเร็จ: {err}")
            return
        assert isinstance(cfg, ChatTargetConfig)
        self._chat_target_cfg = cfg
        self.chat_win_edit.setText(cfg.window_keyword)
        self.chat_name_edit.setText(cfg.chat_name)
        self._sync_config()
        self.append_log("System", f"บันทึกพิกัดช่องแชตแล้ว: {self._format_chat_target_badge(cfg)}")

    # ------------------------------------------------------------------ Slots
    def _on_state_changed(self, text: str) -> None:
        self.state_badge.setText(text)
        speaking = "พูด" in text
        listening = self.controller.is_listening or "อัด" in text or "ฟัง" in text
        self.orb.set_state(listening=listening, speaking=speaking)
        if speaking:
            self.state_badge.setObjectName("BadgeInfo")
            self.hero_headline.setText("กำลังพูดตอบกลับ...")
        elif listening:
            self.state_badge.setObjectName("BadgeOk")
            self.hero_headline.setText("กำลังฟังคำสั่งเสียงของคุณ")
        else:
            self.state_badge.setObjectName("BadgeWarn")
            self.hero_headline.setText("พร้อมรับคำสั่งเสียงแล้ว")
        self.state_badge.style().unpolish(self.state_badge)
        self.state_badge.style().polish(self.state_badge)
        self._set_status(f"Voice: {text}")

    def _on_level_changed(self, val: float) -> None:
        self.orb.set_level(val)
        self.level_bar.setValue(int(max(0.0, min(1.0, val)) * 100))

    def append_log(self, role: str, message: str) -> None:
        color_map = {
            "คุณ": PALETTE["cyan"],
            "AI": PALETTE["emerald"],
            "Bridge": PALETTE["purple"],
            "Safety": PALETTE["rose"],
            "Error": PALETTE["rose"],
            "Perf": PALETTE["text_muted"],
            "Ambient": PALETTE["text_muted"],
            "System": "#CBD5E1",
        }
        col = color_map.get(role, PALETTE["text"])
        safe_role = html.escape(role)
        safe_msg = html.escape(message)
        self.log_view.append(
            f'<div style="margin:2px 0;"><b style="color:{col};">[{safe_role}]</b> '
            f'<span style="color:{PALETTE["text"]};">{safe_msg}</span></div>'
        )

    def _poll_replies(self) -> None:
        if self._closing or self._reply_busy:
            return
        if not self.controller._chat_bridge.has_unconsumed_replies():
            return
        self._reply_busy = True

        def _worker() -> None:
            try:
                self.controller.poll_chat_replies()
            finally:
                self._reply_busy = False

        threading.Thread(target=_worker, daemon=True).start()

    def shutdown(self) -> None:
        self._closing = True
        self._reply_timer.stop()
        self.controller.stop_listening()
