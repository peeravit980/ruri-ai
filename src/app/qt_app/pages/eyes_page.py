"""Eyes page: Screen Capture, Window List & UI Automation Tree (PySide6)."""

from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from eyes import (
    CaptureResult,
    MonitorInfo,
    UIElementNode,
    WindowInfo,
    capture_screen,
    inspect_ui_tree,
    list_monitors,
    list_windows,
)


class _EyesSignals(QObject):
    captured = Signal(object)
    monitors_loaded = Signal(list)
    windows_loaded = Signal(list)
    ui_loaded = Signal(object)
    error = Signal(str)


class EyesPage(QWidget):
    """Screen perception, window listing, and UI Automation inspector."""

    send_coords_to_arms = Signal(int, int)

    def __init__(self, *, status_callback: Callable[[str], None] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._status_callback = status_callback
        self._monitors: list[MonitorInfo] = []
        self._windows: list[WindowInfo] = []
        self._last_capture: CaptureResult | None = None
        self._last_pixmap: QPixmap | None = None
        self._signals = _EyesSignals(self)
        self._signals.captured.connect(self._on_captured)
        self._signals.monitors_loaded.connect(self._populate_monitors)
        self._signals.windows_loaded.connect(self.populate_windows)
        self._signals.ui_loaded.connect(self.populate_ui_tree)
        self._signals.error.connect(self._set_status)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        title = QLabel("ตา — Screen Vision & UI Tree")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        bar = QFrame()
        bar.setObjectName("Card")
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(12, 10, 12, 10)
        bar_lay.setSpacing(8)
        bar_lay.addWidget(QLabel("จอ:"))
        self.monitor_combo = QComboBox()
        self.monitor_combo.addItem("Monitor 1")
        bar_lay.addWidget(self.monitor_combo)

        btn_cap = QPushButton("จับภาพหน้าจอ")
        btn_cap.setObjectName("PrimaryBtn")
        btn_cap.clicked.connect(self.capture_now)
        bar_lay.addWidget(btn_cap)

        btn_save = QPushButton("บันทึกภาพ")
        btn_save.clicked.connect(self._save_capture)
        bar_lay.addWidget(btn_save)

        btn_win = QPushButton("รีเฟรชหน้าต่าง")
        btn_win.clicked.connect(self.refresh_windows)
        bar_lay.addWidget(btn_win)

        btn_ui = QPushButton("อ่าน UI Tree")
        btn_ui.setObjectName("CyanBtn")
        btn_ui.clicked.connect(self.inspect_selected_window)
        bar_lay.addWidget(btn_ui)

        btn_send = QPushButton("ส่งพิกัดไปแขน (Arms)")
        btn_send.clicked.connect(self._send_selected_bbox)
        bar_lay.addWidget(btn_send)
        bar_lay.addStretch()
        root.addWidget(bar)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: screenshot preview
        preview_card = QFrame()
        preview_card.setObjectName("Card")
        p_lay = QVBoxLayout(preview_card)
        p_lay.setContentsMargins(12, 10, 12, 10)
        self.capture_meta = QLabel("ยังไม่มีภาพหน้าจอ — กด 'จับภาพหน้าจอ'")
        self.capture_meta.setObjectName("Muted")
        p_lay.addWidget(self.capture_meta)
        self.preview_lbl = QLabel("Screenshot Preview")
        self.preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_lbl.setMinimumSize(360, 260)
        self.preview_lbl.setStyleSheet("background-color: #131622; border-radius: 10px; color: #64748B;")
        p_lay.addWidget(self.preview_lbl, 1)
        splitter.addWidget(preview_card)

        # Right: Windows & UI Tree
        right = QSplitter(Qt.Orientation.Vertical)
        win_card = QFrame()
        win_card.setObjectName("Card")
        w_lay = QVBoxLayout(win_card)
        w_lay.setContentsMargins(10, 8, 10, 8)
        w_lbl = QLabel("หน้าต่างที่เปิดอยู่ (Windows)")
        w_lbl.setObjectName("SectionTitle")
        w_lay.addWidget(w_lbl)
        self.win_tree = QTreeWidget()
        self.win_tree.setHeaderLabels(["Title", "Process", "HWND", "BBox"])
        self.win_tree.setAlternatingRowColors(True)
        w_lay.addWidget(self.win_tree, 1)
        right.addWidget(win_card)

        ui_card = QFrame()
        ui_card.setObjectName("Card")
        u_lay = QVBoxLayout(ui_card)
        u_lay.setContentsMargins(10, 8, 10, 8)
        u_lbl = QLabel("โครงสร้าง UI Tree (UI Automation)")
        u_lbl.setObjectName("SectionTitle")
        u_lay.addWidget(u_lbl)
        self.ui_tree = QTreeWidget()
        self.ui_tree.setHeaderLabels(["Type", "Name", "AutomationId", "BBox"])
        self.ui_tree.setAlternatingRowColors(True)
        u_lay.addWidget(self.ui_tree, 1)
        right.addWidget(ui_card)

        splitter.addWidget(right)
        splitter.setSizes([520, 480])
        root.addWidget(splitter, 1)

    def _set_status(self, text: str) -> None:
        if self._status_callback is not None:
            self._status_callback(text)

    def initial_load(self) -> None:
        def _worker() -> None:
            try:
                self._signals.monitors_loaded.emit(list_monitors())
                self._signals.windows_loaded.emit(list_windows())
            except Exception as exc:
                self._signals.error.emit(f"Eyes error: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def _populate_monitors(self, monitors: list[MonitorInfo]) -> None:
        self._monitors = monitors
        self.monitor_combo.clear()
        for m in monitors:
            self.monitor_combo.addItem(f"Monitor {m.index} ({m.width}x{m.height})", m.index)

    def capture_now(self) -> None:
        idx = self.monitor_combo.currentData() or 1
        self._set_status(f"กำลังจับภาพ Monitor {idx}...")

        def _worker() -> None:
            try:
                res = capture_screen(monitor_index=int(idx))
                self._signals.captured.emit(res)
            except Exception as exc:
                self._signals.error.emit(f"จับภาพไม่สำเร็จ: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_captured(self, res: CaptureResult) -> None:
        self._last_capture = res
        pix = QPixmap()
        pix.loadFromData(res.png_bytes)
        self._last_pixmap = pix
        self._rescale_preview()
        self.capture_meta.setText(f"Monitor {res.monitor_index}: {res.width}x{res.height} | bbox={res.bbox}")
        self._set_status(f"จับภาพสำเร็จ ({res.width}x{res.height})")

    def _rescale_preview(self) -> None:
        if self._last_pixmap is None or self._last_pixmap.isNull():
            return
        scaled = self._last_pixmap.scaled(
            self.preview_lbl.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_lbl.setPixmap(scaled)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rescale_preview()

    def _save_capture(self) -> None:
        if self._last_capture is None:
            self._set_status("ยังไม่มีภาพหน้าจอให้บันทึก")
            return
        path, _ = QFileDialog.getSaveFileName(self, "บันทึกภาพหน้าจอ", "capture.png", "PNG (*.png)")
        if path:
            with open(path, "wb") as fh:
                fh.write(self._last_capture.png_bytes)
            self._set_status(f"บันทึกภาพแล้ว: {path}")

    def refresh_windows(self) -> None:
        threading.Thread(target=lambda: self._signals.windows_loaded.emit(list_windows()), daemon=True).start()

    def populate_windows(self, windows: list[WindowInfo]) -> int:
        self._windows = windows
        self.win_tree.clear()
        for w in windows:
            item = QTreeWidgetItem([w.title, w.process_name, str(w.hwnd), str(w.bbox)])
            item.setData(0, Qt.ItemDataRole.UserRole, w)
            self.win_tree.addTopLevelItem(item)
        self._set_status(f"พบหน้าต่าง {len(windows)} รายการ")
        return len(windows)

    def inspect_selected_window(self) -> None:
        item = self.win_tree.currentItem()
        hwnd = item.data(0, Qt.ItemDataRole.UserRole).hwnd if item is not None else None
        self._set_status("กำลังอ่าน UI Tree...")

        def _worker() -> None:
            try:
                node = inspect_ui_tree(hwnd=hwnd, max_depth=3, max_nodes=80, visible_only=True)
                self._signals.ui_loaded.emit(node)
            except Exception as exc:
                self._signals.error.emit(f"อ่าน UI Tree ไม่สำเร็จ: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def populate_ui_tree(self, root_node: UIElementNode | None) -> int:
        self.ui_tree.clear()
        if root_node is None:
            self._set_status("ไม่พบ UI Control")
            return 0
        count = 0

        def _add(parent_item: QTreeWidgetItem | None, node: UIElementNode) -> None:
            nonlocal count
            count += 1
            it = QTreeWidgetItem([node.control_type or "Control", node.name, node.automation_id, str(node.bbox)])
            it.setData(0, Qt.ItemDataRole.UserRole, node.bbox)
            if parent_item is None:
                self.ui_tree.addTopLevelItem(it)
            else:
                parent_item.addChild(it)
            for child in node.children:
                _add(it, child)

        _add(None, root_node)
        if self.ui_tree.topLevelItemCount() > 0:
            self.ui_tree.topLevelItem(0).setExpanded(True)
        self._set_status(f"อ่าน UI Tree สำเร็จ ({count} nodes)")
        return count

    def _send_selected_bbox(self) -> None:
        bbox = None
        ui_item = self.ui_tree.currentItem()
        if ui_item is not None:
            bbox = ui_item.data(0, Qt.ItemDataRole.UserRole)
        elif self.win_tree.currentItem() is not None:
            w = self.win_tree.currentItem().data(0, Qt.ItemDataRole.UserRole)
            bbox = w.bbox
        if bbox is None:
            self._set_status("กรุณาเลือกหน้าต่างหรือ UI Control ก่อนส่งพิกัด")
            return
        cx, cy = (bbox[0] + bbox[2]) // 2, (bbox[1] + bbox[3]) // 2
        self.send_coords_to_arms.emit(int(cx), int(cy))
