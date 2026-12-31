"""Arms page: Safe mouse control with Dry-Run ON by default (PySide6)."""

from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from arms import click as mouse_click, drag as mouse_drag, get_cursor_position, move as mouse_move, scroll as mouse_scroll


class ArmsPage(QWidget):
    """Mouse move, click, drag, and scroll control panel."""

    def __init__(self, *, status_callback: Callable[[str], None] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._status_callback = status_callback
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        title = QLabel("แขน — Mouse Control")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        safety_bar = QFrame()
        safety_bar.setObjectName("Card")
        s_lay = QHBoxLayout(safety_bar)
        s_lay.setContentsMargins(14, 10, 14, 10)
        self.dry_run_chk = QCheckBox("Dry-Run (จำลองคำสั่งอย่างเดียว ไม่ขยับเมาส์จริง)")
        self.dry_run_chk.setChecked(True)
        s_lay.addWidget(self.dry_run_chk)
        s_lay.addStretch()
        self.cursor_lbl = QLabel("Cursor: (?, ?)")
        self.cursor_lbl.setObjectName("BadgeInfo")
        s_lay.addWidget(self.cursor_lbl)
        btn_cur = QPushButton("อ่านตำแหน่งเมาส์")
        btn_cur.clicked.connect(self._read_cursor)
        s_lay.addWidget(btn_cur)
        root.addWidget(safety_bar)

        # Move / Click Card
        mc = QFrame()
        mc.setObjectName("Card")
        mc_lay = QVBoxLayout(mc)
        mc_lay.setContentsMargins(14, 12, 14, 12)
        lbl1 = QLabel("เลื่อนและคลิก (Move & Click)")
        lbl1.setObjectName("SectionTitle")
        mc_lay.addWidget(lbl1)
        r1 = QHBoxLayout()
        r1.addWidget(QLabel("X:"))
        self.x_spin = QSpinBox()
        self.x_spin.setRange(-10000, 10000)
        self.x_spin.setValue(200)
        r1.addWidget(self.x_spin)
        r1.addWidget(QLabel("Y:"))
        self.y_spin = QSpinBox()
        self.y_spin.setRange(-10000, 10000)
        self.y_spin.setValue(200)
        r1.addWidget(self.y_spin)
        r1.addWidget(QLabel("ปุ่ม:"))
        self.btn_combo = QComboBox()
        self.btn_combo.addItems(["left", "right", "middle"])
        r1.addWidget(self.btn_combo)
        r1.addWidget(QLabel("จำนวนคลิก:"))
        self.clicks_spin = QSpinBox()
        self.clicks_spin.setRange(1, 5)
        self.clicks_spin.setValue(1)
        r1.addWidget(self.clicks_spin)
        btn_move = QPushButton("Move")
        btn_move.clicked.connect(self._do_move)
        r1.addWidget(btn_move)
        btn_click = QPushButton("Click")
        btn_click.setObjectName("PrimaryBtn")
        btn_click.clicked.connect(self._do_click)
        r1.addWidget(btn_click)
        r1.addStretch()
        mc_lay.addLayout(r1)
        root.addWidget(mc)

        # Drag Card
        dc = QFrame()
        dc.setObjectName("Card")
        dc_lay = QVBoxLayout(dc)
        dc_lay.setContentsMargins(14, 12, 14, 12)
        lbl2 = QLabel("ลากและวาง (Drag & Drop)")
        lbl2.setObjectName("SectionTitle")
        dc_lay.addWidget(lbl2)
        r2 = QHBoxLayout()
        self.dx1 = QSpinBox(); self.dx1.setRange(-10000, 10000); self.dx1.setValue(200)
        self.dy1 = QSpinBox(); self.dy1.setRange(-10000, 10000); self.dy1.setValue(200)
        self.dx2 = QSpinBox(); self.dx2.setRange(-10000, 10000); self.dx2.setValue(400)
        self.dy2 = QSpinBox(); self.dy2.setRange(-10000, 10000); self.dy2.setValue(350)
        for text, w in (("X1:", self.dx1), ("Y1:", self.dy1), ("X2:", self.dx2), ("Y2:", self.dy2)):
            r2.addWidget(QLabel(text))
            r2.addWidget(w)
        btn_drag = QPushButton("Drag")
        btn_drag.clicked.connect(self._do_drag)
        r2.addWidget(btn_drag)
        r2.addStretch()
        dc_lay.addLayout(r2)
        root.addWidget(dc)

        # Scroll Card
        sc = QFrame()
        sc.setObjectName("Card")
        sc_lay = QVBoxLayout(sc)
        sc_lay.setContentsMargins(14, 12, 14, 12)
        lbl3 = QLabel("เลื่อนหน้าจอ (Scroll)")
        lbl3.setObjectName("SectionTitle")
        sc_lay.addWidget(lbl3)
        r3 = QHBoxLayout()
        self.sdy = QSpinBox(); self.sdy.setRange(-50, 50); self.sdy.setValue(-3)
        self.sdx = QSpinBox(); self.sdx.setRange(-50, 50); self.sdx.setValue(0)
        r3.addWidget(QLabel("แนวตั้ง (dy):")); r3.addWidget(self.sdy)
        r3.addWidget(QLabel("แนวนอน (dx):")); r3.addWidget(self.sdx)
        btn_scroll = QPushButton("Scroll")
        btn_scroll.clicked.connect(self._do_scroll)
        r3.addWidget(btn_scroll)
        r3.addStretch()
        sc_lay.addLayout(r3)
        root.addWidget(sc)

        # Log
        log_card = QFrame()
        log_card.setObjectName("Card")
        l_lay = QVBoxLayout(log_card)
        l_lay.setContentsMargins(14, 10, 14, 10)
        l_lbl = QLabel("บันทึกการทำงานเมาส์ (Arms Log)")
        l_lbl.setObjectName("SectionTitle")
        l_lay.addWidget(l_lbl)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        l_lay.addWidget(self.log_view, 1)
        root.addWidget(log_card, 1)

    def set_target_coords(self, x: int, y: int) -> None:
        self.x_spin.setValue(int(x))
        self.y_spin.setValue(int(y))
        self.log_view.append(f"รับพิกัดจาก Eyes: ({x}, {y})")

    def _read_cursor(self) -> None:
        x, y = get_cursor_position()
        self.cursor_lbl.setText(f"Cursor: ({x}, {y})")

    def _do_move(self) -> None:
        res = mouse_move(self.x_spin.value(), self.y_spin.value(), dry_run=self.dry_run_chk.isChecked())
        self.log_view.append(res.message)

    def _do_click(self) -> None:
        res = mouse_click(
            self.x_spin.value(),
            self.y_spin.value(),
            button=self.btn_combo.currentText(),
            clicks=self.clicks_spin.value(),
            dry_run=self.dry_run_chk.isChecked(),
        )
        self.log_view.append(res.message)

    def _do_drag(self) -> None:
        res = mouse_drag(
            self.dx1.value(),
            self.dy1.value(),
            self.dx2.value(),
            self.dy2.value(),
            dry_run=self.dry_run_chk.isChecked(),
        )
        self.log_view.append(res.message)

    def _do_scroll(self) -> None:
        res = mouse_scroll(dy=self.sdy.value(), dx=self.sdx.value(), dry_run=self.dry_run_chk.isChecked())
        self.log_view.append(res.message)
