"""Safety page: Kill Switch, Policy toggles, Allowlist, and Audit Log (PySide6)."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from safety import get_safety_controller


class SafetyPage(QWidget):
    """Central safety guardrails, allowlist management, and audit log viewer."""

    safety_changed = Signal()

    def __init__(self, *, status_callback: Callable[[str], None] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._status_callback = status_callback
        self._ctrl = get_safety_controller()
        self._build_ui()
        self.sync_state()
        self.refresh_audit()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        title = QLabel("ความปลอดภัย — Safety & Audit Log")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        # Action bar
        bar = QFrame()
        bar.setObjectName("Card")
        b_lay = QHBoxLayout(bar)
        b_lay.setContentsMargins(14, 12, 14, 12)
        self.state_badge = QLabel("UNLOCKED — ปกติ")
        self.state_badge.setObjectName("BadgeOk")
        b_lay.addWidget(self.state_badge)
        b_lay.addStretch()
        btn_lock = QPushButton("หยุดฉุกเฉิน (LOCK)")
        btn_lock.setObjectName("DangerBtn")
        btn_lock.clicked.connect(self.lock_now)
        b_lay.addWidget(btn_lock)
        btn_unlock = QPushButton("ปลดล็อก (UNLOCK)")
        btn_unlock.setObjectName("OkBtn")
        btn_unlock.clicked.connect(self.unlock_now)
        b_lay.addWidget(btn_unlock)
        root.addWidget(bar)

        # Policy + Allowlist
        mid = QHBoxLayout()
        mid.setSpacing(12)

        p_card = QFrame()
        p_card.setObjectName("Card")
        p_lay = QVBoxLayout(p_card)
        p_lay.setContentsMargins(14, 12, 14, 12)
        p_lbl = QLabel("นโยบายความปลอดภัย (Policy)")
        p_lbl.setObjectName("SectionTitle")
        p_lay.addWidget(p_lbl)
        self.corner_chk = QCheckBox("Corner Failsafe (ลากเมาส์ชิดมุมจอเพื่อล็อก)")
        self.corner_chk.toggled.connect(self._apply_policy)
        p_lay.addWidget(self.corner_chk)
        self.allowlist_chk = QCheckBox("Strict Allowlist (อนุญาตเฉพาะแอปในรายการ)")
        self.allowlist_chk.toggled.connect(self._apply_policy)
        p_lay.addWidget(self.allowlist_chk)
        self.see_chk = QCheckBox("Require Recent See (ต้องจับภาพก่อนลงมือ)")
        self.see_chk.toggled.connect(self._apply_policy)
        p_lay.addWidget(self.see_chk)
        p_lay.addStretch()
        mid.addWidget(p_card, 1)

        a_card = QFrame()
        a_card.setObjectName("Card")
        a_lay = QVBoxLayout(a_card)
        a_lay.setContentsMargins(14, 12, 14, 12)
        a_lbl = QLabel("Allowlist (ชื่อโปรเซส เช่น notepad.exe)")
        a_lbl.setObjectName("SectionTitle")
        a_lay.addWidget(a_lbl)
        add_row = QHBoxLayout()
        self.allow_edit = QLineEdit()
        self.allow_edit.setPlaceholderText("เช่น mspaint.exe")
        add_row.addWidget(self.allow_edit, 1)
        btn_add = QPushButton("เพิ่ม")
        btn_add.clicked.connect(self._add_allow)
        add_row.addWidget(btn_add)
        btn_rm = QPushButton("ลบที่เลือก")
        btn_rm.clicked.connect(self._remove_allow)
        add_row.addWidget(btn_rm)
        a_lay.addLayout(add_row)
        self.allow_list = QListWidget()
        self.allow_list.setMaximumHeight(110)
        a_lay.addWidget(self.allow_list)
        mid.addWidget(a_card, 1)
        root.addLayout(mid)

        # Audit Table
        aud_card = QFrame()
        aud_card.setObjectName("Card")
        au_lay = QVBoxLayout(aud_card)
        au_lay.setContentsMargins(14, 10, 14, 10)
        au_hdr = QHBoxLayout()
        au_lbl = QLabel("บันทึกตรวจสอบ (Audit Log)")
        au_lbl.setObjectName("SectionTitle")
        au_hdr.addWidget(au_lbl)
        au_hdr.addStretch()
        btn_ref = QPushButton("รีเฟรช Log")
        btn_ref.clicked.connect(self.refresh_audit)
        au_hdr.addWidget(btn_ref)
        au_lay.addLayout(au_hdr)

        self.audit_table = QTableWidget(0, 6)
        self.audit_table.setHorizontalHeaderLabels(["Time (UTC)", "Module", "Action", "Dry-Run", "Allowed", "Reason"])
        self.audit_table.horizontalHeader().setStretchLastSection(True)
        au_lay.addWidget(self.audit_table, 1)
        root.addWidget(aud_card, 1)

    def sync_state(self) -> None:
        locked = self._ctrl.guard.locked
        self.state_badge.setText("LOCKED — ล็อกฉุกเฉิน" if locked else "UNLOCKED — ปกติ")
        self.state_badge.setObjectName("BadgeDanger" if locked else "BadgeOk")
        self.state_badge.style().unpolish(self.state_badge)
        self.state_badge.style().polish(self.state_badge)

        for chk, val in (
            (self.corner_chk, self._ctrl.guard.corner_failsafe_enabled),
            (self.allowlist_chk, self._ctrl.policy.require_allowlist),
            (self.see_chk, self._ctrl.policy.require_recent_see),
        ):
            chk.blockSignals(True)
            chk.setChecked(bool(val))
            chk.blockSignals(False)

        self.allow_list.clear()
        for proc in sorted(self._ctrl.policy.allowlist):
            self.allow_list.addItem(proc)

    def _apply_policy(self) -> None:
        self._ctrl.guard.corner_failsafe_enabled = self.corner_chk.isChecked()
        self._ctrl.policy.require_allowlist = self.allowlist_chk.isChecked()
        self._ctrl.policy.require_recent_see = self.see_chk.isChecked()
        self.safety_changed.emit()

    def _add_allow(self) -> None:
        name = self.allow_edit.text().strip().lower()
        if name:
            self._ctrl.policy.allowlist.add(name)
            self.allow_edit.clear()
            self.sync_state()

    def _remove_allow(self) -> None:
        item = self.allow_list.currentItem()
        if item is not None:
            self._ctrl.policy.allowlist.discard(item.text())
            self.sync_state()

    def lock_now(self) -> None:
        self._ctrl.guard.trigger("ui-lock-button")
        self.sync_state()
        self.refresh_audit()
        self.safety_changed.emit()

    def unlock_now(self) -> None:
        self._ctrl.guard.unlock()
        self.sync_state()
        self.refresh_audit()
        self.safety_changed.emit()

    def refresh_audit(self) -> int:
        entries = self._ctrl.audit.recent(limit=80)
        self.audit_table.setRowCount(len(entries))
        for row, e in enumerate(reversed(entries)):
            vals = [
                e.timestamp_utc[:19],
                e.module,
                e.action,
                "yes" if e.dry_run else "no",
                "OK" if e.allowed else "BLOCKED",
                e.reason,
            ]
            for col, v in enumerate(vals):
                self.audit_table.setItem(row, col, QTableWidgetItem(v))
        return len(entries)
