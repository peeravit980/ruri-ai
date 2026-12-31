"""Files page: Drives, Directory Browser, and File Search (PySide6)."""

from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from eyes import FileEntry, list_directory, list_drives, search_files


class _FilesSignals(QObject):
    entries_loaded = Signal(list, str)
    drives_loaded = Signal(list)
    error = Signal(str)


class FilesPage(QWidget):
    """Browse directories and search files across Windows drives."""

    send_path_to_keyboard = Signal(str)

    def __init__(self, *, status_callback: Callable[[str], None] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._status_callback = status_callback
        self._signals = _FilesSignals(self)
        self._signals.entries_loaded.connect(self._on_entries_loaded)
        self._signals.drives_loaded.connect(self._populate_drives)
        self._signals.error.connect(self._set_status)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        title = QLabel("ไฟล์ — Drive & File Explorer")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        bar = QFrame()
        bar.setObjectName("Card")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        lay.addWidget(QLabel("ขอบเขต:"))
        self.scope_combo = QComboBox()
        self.scope_combo.addItem("All Drives (ทั้งเครื่อง)", None)
        lay.addWidget(self.scope_combo)

        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("ชื่อไฟล์ที่ต้องการค้นหา...")
        self.query_edit.returnPressed.connect(self.run_search)
        lay.addWidget(self.query_edit, 2)

        self.ext_edit = QLineEdit()
        self.ext_edit.setPlaceholderText("นามสกุล เช่น .py")
        self.ext_edit.setFixedWidth(120)
        lay.addWidget(self.ext_edit)

        btn_search = QPushButton("ค้นหา")
        btn_search.setObjectName("PrimaryBtn")
        btn_search.clicked.connect(self.run_search)
        lay.addWidget(btn_search)

        btn_open = QPushButton("เปิดดูโฟลเดอร์")
        btn_open.clicked.connect(self.browse_scope)
        lay.addWidget(btn_open)
        root.addWidget(bar)

        card = QFrame()
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(12, 10, 12, 10)
        c_lay.setSpacing(8)

        act_row = QHBoxLayout()
        self.summary_lbl = QLabel("เลือกขอบเขตแล้วกด 'ค้นหา' หรือ 'เปิดดูโฟลเดอร์'")
        self.summary_lbl.setObjectName("Muted")
        act_row.addWidget(self.summary_lbl, 1)

        btn_copy = QPushButton("คัดลอกพาธ")
        btn_copy.clicked.connect(self._copy_path)
        act_row.addWidget(btn_copy)

        btn_send_kb = QPushButton("ส่งพาธไปคีย์บอร์ด")
        btn_send_kb.setObjectName("CyanBtn")
        btn_send_kb.clicked.connect(self._send_to_keyboard)
        act_row.addWidget(btn_send_kb)
        c_lay.addLayout(act_row)

        self.file_tree = QTreeWidget()
        self.file_tree.setHeaderLabels(["Name", "Type", "Size", "Modified", "Path"])
        self.file_tree.setAlternatingRowColors(True)
        self.file_tree.itemDoubleClicked.connect(self._on_double_click)
        c_lay.addWidget(self.file_tree, 1)
        root.addWidget(card, 1)

    def _set_status(self, text: str) -> None:
        if self._status_callback is not None:
            self._status_callback(text)

    def initial_load(self) -> None:
        threading.Thread(target=lambda: self._signals.drives_loaded.emit(list_drives()), daemon=True).start()

    def _populate_drives(self, drives: list) -> None:
        self.scope_combo.clear()
        self.scope_combo.addItem("All Drives (ทั้งเครื่อง)", None)
        for d in drives:
            self.scope_combo.addItem(f"{d.letter} (ว่าง {d.free_gb:.1f}/{d.total_gb:.1f} GB)", d.letter)

    def run_search(self) -> None:
        q = self.query_edit.text().strip()
        ext = self.ext_edit.text().strip() or None
        scope = self.scope_combo.currentData()
        roots = [scope] if scope else None
        self._set_status("กำลังค้นหาไฟล์...")

        def _worker() -> None:
            try:
                res = search_files(query=q, roots=roots, extensions=[ext] if ext else None, max_results=100)
                self._signals.entries_loaded.emit(res.entries, f"พบ {len(res.entries)} รายการ")
            except Exception as exc:
                self._signals.error.emit(f"ค้นหาไม่สำเร็จ: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def browse_scope(self) -> None:
        scope = self.scope_combo.currentData() or "C:\\"
        self._open_dir(scope)

    def _open_dir(self, path: str) -> None:
        def _worker() -> None:
            try:
                entries = list_directory(path)
                self._signals.entries_loaded.emit(entries, f"โฟลเดอร์: {path} ({len(entries)} รายการ)")
            except Exception as exc:
                self._signals.error.emit(f"เปิดโฟลเดอร์ไม่สำเร็จ: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_entries_loaded(self, entries: list[FileEntry], summary: str) -> None:
        self.populate_entries(entries)
        self.summary_lbl.setText(summary)
        self._set_status(summary)

    def populate_entries(self, entries: list[FileEntry]) -> int:
        self.file_tree.clear()
        for e in entries:
            kind = "Folder" if e.is_dir else (e.extension or "File")
            size = "-" if e.is_dir else f"{e.size_bytes:,} B"
            it = QTreeWidgetItem([e.name, kind, size, e.modified_utc[:19], e.path])
            it.setData(0, Qt.ItemDataRole.UserRole, e)
            self.file_tree.addTopLevelItem(it)
        return len(entries)

    def _on_double_click(self, item: QTreeWidgetItem) -> None:
        entry: FileEntry = item.data(0, Qt.ItemDataRole.UserRole)
        if entry and entry.is_dir:
            self._open_dir(entry.path)

    def _selected_path(self) -> str | None:
        item = self.file_tree.currentItem()
        if item is None:
            return None
        entry: FileEntry = item.data(0, Qt.ItemDataRole.UserRole)
        return entry.path if entry else None

    def _copy_path(self) -> None:
        path = self._selected_path()
        if path:
            QApplication.clipboard().setText(path)
            self._set_status(f"คัดลอกพาธแล้ว: {path}")

    def _send_to_keyboard(self) -> None:
        path = self._selected_path()
        if path:
            self.send_path_to_keyboard.emit(path)
