"""Keyboard page: Unicode Thai/English typing, keys, and hotkeys (PySide6)."""

from __future__ import annotations

import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from keyboard import hotkey as kb_hotkey, press_key as kb_press_key, type_text as kb_type_text


class _KbSignals(QObject):
    logged = Signal(str)


class KeyboardPage(QWidget):
    """Unicode-safe keyboard control panel with Dry-Run ON by default."""

    def __init__(self, *, status_callback: Callable[[str], None] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._status_callback = status_callback
        self._signals = _KbSignals(self)
        self._signals.logged.connect(self.log_view_append)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        title = QLabel("คีย์บอร์ด — Keyboard Control")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        safety_bar = QFrame()
        safety_bar.setObjectName("Card")
        s_lay = QHBoxLayout(safety_bar)
        s_lay.setContentsMargins(14, 10, 14, 10)
        self.dry_run_chk = QCheckBox("Dry-Run (จำลองเท่านั้น ไม่พิมพ์จริง)")
        self.dry_run_chk.setChecked(True)
        s_lay.addWidget(self.dry_run_chk)
        s_lay.addStretch()
        s_lay.addWidget(QLabel("หน่วงเวลา (วิ):"))
        self.delay_spin = QSpinBox()
        self.delay_spin.setRange(0, 10)
        self.delay_spin.setValue(2)
        s_lay.addWidget(self.delay_spin)
        root.addWidget(safety_bar)

        # Typing Card
        tc = QFrame()
        tc.setObjectName("Card")
        tc_lay = QVBoxLayout(tc)
        tc_lay.setContentsMargins(14, 12, 14, 12)
        t_lbl = QLabel("พิมพ์ข้อความภาษาไทย / อังกฤษ (Unicode)")
        t_lbl.setObjectName("SectionTitle")
        tc_lay.addWidget(t_lbl)
        r1 = QHBoxLayout()
        self.text_edit = QLineEdit("ทดสอบการพิมพ์ภาษาไทย กขคง 123 Hello!")
        r1.addWidget(self.text_edit, 1)
        self.method_combo = QComboBox()
        self.method_combo.addItems(["unicode", "clipboard"])
        r1.addWidget(self.method_combo)
        btn_type = QPushButton("พิมพ์ข้อความ")
        btn_type.setObjectName("PrimaryBtn")
        btn_type.clicked.connect(self._do_type)
        r1.addWidget(btn_type)
        tc_lay.addLayout(r1)
        root.addWidget(tc)

        # Special Key & Hotkey Card
        kc = QFrame()
        kc.setObjectName("Card")
        kc_lay = QVBoxLayout(kc)
        kc_lay.setContentsMargins(14, 12, 14, 12)
        k_lbl = QLabel("ปุ่มพิเศษ & Hotkeys")
        k_lbl.setObjectName("SectionTitle")
        kc_lay.addWidget(k_lbl)
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("ปุ่มพิเศษ:"))
        self.key_combo = QComboBox()
        self.key_combo.addItems(["enter", "tab", "esc", "backspace", "space", "up", "down", "left", "right", "f5"])
        r2.addWidget(self.key_combo)
        btn_key = QPushButton("กดปุ่ม")
        btn_key.clicked.connect(self._do_key)
        r2.addWidget(btn_key)
        r2.addSpacing(20)
        r2.addWidget(QLabel("Hotkey:"))
        self.hotkey_edit = QLineEdit("ctrl+a")
        self.hotkey_edit.setFixedWidth(140)
        r2.addWidget(self.hotkey_edit)
        btn_hk = QPushButton("กด Hotkey")
        btn_hk.clicked.connect(self._do_hotkey)
        r2.addWidget(btn_hk)
        r2.addStretch()
        kc_lay.addLayout(r2)
        root.addWidget(kc)

        # Log
        log_card = QFrame()
        log_card.setObjectName("Card")
        l_lay = QVBoxLayout(log_card)
        l_lay.setContentsMargins(14, 10, 14, 10)
        l_lbl = QLabel("บันทึกการทำงานคีย์บอร์ด (Keyboard Log)")
        l_lbl.setObjectName("SectionTitle")
        l_lay.addWidget(l_lbl)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        l_lay.addWidget(self.log_view, 1)
        root.addWidget(log_card, 1)

    def set_input_text(self, text: str) -> None:
        self.text_edit.setText(text)
        self.log_view.append(f"รับพาธจาก Files: {text}")

    def log_view_append(self, msg: str) -> None:
        self.log_view.append(msg)

    def _run_delayed(self, fn: Callable[[], str]) -> None:
        delay = 0 if self.dry_run_chk.isChecked() else self.delay_spin.value()

        def _worker() -> None:
            if delay > 0:
                self._signals.logged.emit(f"จะทำงานใน {delay} วินาที...")
                time.sleep(delay)
            self._signals.logged.emit(fn())

        threading.Thread(target=_worker, daemon=True).start()

    def _do_type(self) -> None:
        txt = self.text_edit.text()
        method = self.method_combo.currentText()
        dry = self.dry_run_chk.isChecked()
        self._run_delayed(lambda: kb_type_text(txt, method=method, dry_run=dry).message)

    def _do_key(self) -> None:
        key = self.key_combo.currentText()
        dry = self.dry_run_chk.isChecked()
        self._run_delayed(lambda: kb_press_key(key, dry_run=dry).message)

    def _do_hotkey(self) -> None:
        keys = [k.strip() for k in self.hotkey_edit.text().split("+") if k.strip()]
        dry = self.dry_run_chk.isChecked()
        self._run_delayed(lambda: kb_hotkey(keys, dry_run=dry).message)
