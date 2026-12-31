"""AI Bridge (MCP) page: Tools list, JSON config, and Closed-Loop Demo (PySide6)."""

from __future__ import annotations

import json
import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from bridge import TOOL_NAMES, get_mcp_config_dict, run_closed_loop_demo


class _BridgeSignals(QObject):
    demo_done = Signal(str)


class BridgePage(QWidget):
    """MCP Server tools catalog, configuration snippet, and demo runner."""

    def __init__(self, *, status_callback: Callable[[str], None] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._status_callback = status_callback
        self._signals = _BridgeSignals(self)
        self._build_ui()
        self._signals.demo_done.connect(self.output_view.append)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        title = QLabel("AI Bridge — MCP Server")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        row = QHBoxLayout()
        row.setSpacing(12)

        # Left: Tool list
        t_card = QFrame()
        t_card.setObjectName("Card")
        t_lay = QVBoxLayout(t_card)
        t_lay.setContentsMargins(14, 12, 14, 12)
        t_lbl = QLabel(f"เครื่องมือ MCP ทั้งหมด ({len(TOOL_NAMES)} tools)")
        t_lbl.setObjectName("SectionTitle")
        t_lay.addWidget(t_lbl)
        self.tool_list = QListWidget()
        self.tool_list.addItems(list(TOOL_NAMES))
        t_lay.addWidget(self.tool_list, 1)
        row.addWidget(t_card, 1)

        # Right: Config JSON + demo
        r_col = QVBoxLayout()
        r_col.setSpacing(12)

        cfg_card = QFrame()
        cfg_card.setObjectName("Card")
        c_lay = QVBoxLayout(cfg_card)
        c_lay.setContentsMargins(14, 12, 14, 12)
        c_hdr = QHBoxLayout()
        c_lbl = QLabel("การตั้งค่า MCP JSON")
        c_lbl.setObjectName("SectionTitle")
        c_hdr.addWidget(c_lbl)
        c_hdr.addStretch()
        btn_copy = QPushButton("คัดลอก JSON")
        btn_copy.clicked.connect(self._copy_config)
        c_hdr.addWidget(btn_copy)
        c_lay.addLayout(c_hdr)
        self.cfg_view = QTextEdit()
        self.cfg_view.setReadOnly(True)
        self.cfg_view.setPlainText(json.dumps(get_mcp_config_dict(), ensure_ascii=False, indent=2))
        c_lay.addWidget(self.cfg_view, 1)
        r_col.addWidget(cfg_card, 1)

        demo_card = QFrame()
        demo_card.setObjectName("Card")
        d_lay = QVBoxLayout(demo_card)
        d_lay.setContentsMargins(14, 12, 14, 12)
        d_hdr = QHBoxLayout()
        d_lbl = QLabel("ทดสอบ Closed-Loop Demo (See → Act → Verify)")
        d_lbl.setObjectName("SectionTitle")
        d_hdr.addWidget(d_lbl)
        d_hdr.addStretch()
        btn_demo = QPushButton("รัน Demo")
        btn_demo.setObjectName("PrimaryBtn")
        btn_demo.clicked.connect(self._run_demo)
        d_hdr.addWidget(btn_demo)
        d_lay.addLayout(d_hdr)
        self.output_view = QTextEdit()
        self.output_view.setReadOnly(True)
        d_lay.addWidget(self.output_view, 1)
        r_col.addWidget(demo_card, 1)

        row.addLayout(r_col, 2)
        root.addLayout(row, 1)

    def _copy_config(self) -> None:
        QApplication.clipboard().setText(self.cfg_view.toPlainText())
        if self._status_callback is not None:
            self._status_callback("คัดลอก MCP JSON แล้ว")

    def _run_demo(self) -> None:
        self.output_view.append("กำลังรัน Closed-Loop Demo...")

        def _worker() -> None:
            try:
                report = run_closed_loop_demo(dry_run=True)
                self._signals.demo_done.emit(json.dumps(report.model_dump(), ensure_ascii=False, indent=2))
            except Exception as exc:
                self._signals.demo_done.emit(f"Demo error: {exc}")

        threading.Thread(target=_worker, daemon=True).start()
