"""Main PySide6 window with left sidebar navigation and System Tray support."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QIcon, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from app.qt_app.icon import generate_app_icon, get_icon_path
from app.qt_app.pages import (
    ArmsPage,
    BridgePage,
    EyesPage,
    FilesPage,
    KeyboardPage,
    SafetyPage,
    VoicePage,
)
from app.qt_app.theme import STYLESHEET
from eyes import enable_dpi_awareness
from safety import get_safety_controller

# Window title MUST retain "Ruri AI" so chat_sender.py never types into itself
# (chat_sender.py also skips the legacy "AI Eyes, Arms & Keyboard" title).
APP_WINDOW_TITLE = "Ruri AI — Desktop Assistant"
_COMPACT_SIDEBAR_THRESHOLD = 680


class ControlCenterWindow(QMainWindow):
    """Modern Native Qt6 desktop shell for AI Eyes, Arms & Keyboard."""

    def __init__(
        self,
        *,
        dpi_mode: str = "unknown",
        auto_refresh: bool = True,
        enable_tray: bool = True,
    ) -> None:
        super().__init__()
        self.dpi_mode = dpi_mode
        self._force_quit = False
        self._tray_notified = False
        self._sidebar_manual_override: bool | None = None
        self._safety_ctrl = get_safety_controller()

        self.setWindowTitle(APP_WINDOW_TITLE)
        self.resize(1120, 720)
        self.setMinimumSize(360, 300)

        icon_path = get_icon_path()
        if not icon_path.exists():
            try:
                generate_app_icon(icon_path)
            except Exception:
                pass
        self._app_icon = QIcon(str(icon_path)) if icon_path.exists() else QIcon()
        if not self._app_icon.isNull():
            self.setWindowIcon(self._app_icon)

        self._build_ui()
        self._wire_pages()

        self._tray: QSystemTrayIcon | None = None
        if enable_tray and QSystemTrayIcon.isSystemTrayAvailable():
            self._setup_tray()

        self._safety_timer: QTimer | None = None
        if auto_refresh:
            self._safety_ctrl.guard.start_hotkey_listener()
            self._safety_timer = QTimer(self)
            self._safety_timer.setInterval(500)
            self._safety_timer.timeout.connect(self._update_safety_ui)
            self._safety_timer.start()
            QTimer.singleShot(180, self.eyes_page.initial_load)
            QTimer.singleShot(260, self.files_page.initial_load)

        self._update_safety_ui()

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # Left Sidebar (wrapped in vertical scroll area so height can shrink freely)
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        self.sidebar = sidebar
        s_lay = QVBoxLayout(sidebar)
        s_lay.setContentsMargins(14, 18, 14, 14)
        s_lay.setSpacing(6)

        brand = QLabel("Ruri AI")
        brand.setObjectName("BrandTitle")
        s_lay.addWidget(brand)
        sub = QLabel("Voice & Desktop Assistant")
        sub.setObjectName("BrandSubtitle")
        s_lay.addWidget(sub)
        s_lay.addSpacing(10)

        self.sidebar_safety_badge = QLabel("UNLOCKED — ปกติ")
        self.sidebar_safety_badge.setObjectName("BadgeOk")
        self.sidebar_safety_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s_lay.addWidget(self.sidebar_safety_badge)
        s_lay.addSpacing(12)

        self.stack = QStackedWidget()
        self.voice_page = VoicePage(status_callback=self.set_status, on_safety_change=self._update_safety_ui)
        self.eyes_page = EyesPage(status_callback=self.set_status)
        self.files_page = FilesPage(status_callback=self.set_status)
        self.arms_page = ArmsPage(status_callback=self.set_status)
        self.keyboard_page = KeyboardPage(status_callback=self.set_status)
        self.safety_page = SafetyPage(status_callback=self.set_status)
        self.bridge_page = BridgePage(status_callback=self.set_status)

        self._pages = [
            ("ผู้ช่วยเสียง AI", self.voice_page),
            ("ตา — หน้าจอ / UI", self.eyes_page),
            ("ไฟล์ — ค้นหา / ไดรฟ์", self.files_page),
            ("แขน — เมาส์", self.arms_page),
            ("คีย์บอร์ด — พิมพ์", self.keyboard_page),
            ("ความปลอดภัย", self.safety_page),
            ("AI Bridge (MCP)", self.bridge_page),
        ]

        self.nav_buttons: list[QPushButton] = []
        for idx, (label, widget) in enumerate(self._pages):
            scroll = QScrollArea()
            scroll.setObjectName("PageScroll")
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setMinimumSize(0, 0)
            scroll.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            scroll.setWidget(widget)
            self.stack.addWidget(scroll)
            btn = QPushButton(label)
            btn.setObjectName("NavBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, i=idx: self.switch_page(i))
            s_lay.addWidget(btn)
            self.nav_buttons.append(btn)

        s_lay.addStretch()

        self.btn_kill = QPushButton("หยุดฉุกเฉิน (LOCK)")
        self.btn_kill.setObjectName("DangerBtn")
        self.btn_kill.clicked.connect(self._toggle_kill_switch)
        s_lay.addWidget(self.btn_kill)

        hint = QLabel("Hotkey: Ctrl+Alt+Shift+Esc")
        hint.setObjectName("Muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s_lay.addWidget(hint)

        self.sidebar_scroll = QScrollArea()
        self.sidebar_scroll.setObjectName("SidebarScroll")
        self.sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.sidebar_scroll.setWidgetResizable(True)
        self.sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sidebar_scroll.setFixedWidth(228)
        self.sidebar_scroll.setMinimumHeight(0)
        self.sidebar_scroll.setWidget(sidebar)

        self.stack.setMinimumSize(0, 0)
        body.addWidget(self.sidebar_scroll)
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)

        # Bottom status bar
        status_bar = QFrame()
        status_bar.setObjectName("StatusBar")
        status_bar.setFixedHeight(28)
        st_lay = QHBoxLayout(status_bar)
        st_lay.setContentsMargins(8, 0, 12, 0)
        st_lay.setSpacing(8)
        self.btn_toggle_sidebar = QPushButton("☰")
        self.btn_toggle_sidebar.setToolTip("ซ่อน / แสดงแถบเมนูด้านข้าง")
        self.btn_toggle_sidebar.setFixedSize(26, 22)
        self.btn_toggle_sidebar.setStyleSheet("padding: 0px; font-size: 10pt; border-radius: 5px;")
        self.btn_toggle_sidebar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_sidebar.clicked.connect(self.toggle_sidebar)
        st_lay.addWidget(self.btn_toggle_sidebar)
        self.status_lbl = QLabel("พร้อมใช้งาน (Ready)")
        self.status_lbl.setObjectName("Muted")
        self.status_lbl.setMinimumWidth(0)
        st_lay.addWidget(self.status_lbl, 1)
        dpi_lbl = QLabel(f"DPI: {self.dpi_mode}")
        dpi_lbl.setObjectName("Muted")
        st_lay.addWidget(dpi_lbl)
        outer.addWidget(status_bar)

        self.switch_page(0)

    def _wire_pages(self) -> None:
        self.eyes_page.send_coords_to_arms.connect(self._on_eyes_to_arms)
        self.files_page.send_path_to_keyboard.connect(self._on_files_to_keyboard)
        self.safety_page.safety_changed.connect(self._update_safety_ui)

    def _setup_tray(self) -> None:
        tray = QSystemTrayIcon(self._app_icon, self)
        tray.setToolTip(APP_WINDOW_TITLE)
        menu = QMenu()

        act_show = QAction("เปิดหน้าต่างหลัก", self)
        act_show.triggered.connect(self.show_and_raise)
        menu.addAction(act_show)

        act_mic = QAction("เริ่ม / หยุดฟังเสียง", self)
        act_mic.triggered.connect(self.voice_page.toggle_listening)
        menu.addAction(act_mic)

        act_lock = QAction("หยุดฉุกเฉิน / ปลดล็อก", self)
        act_lock.triggered.connect(self._toggle_kill_switch)
        menu.addAction(act_lock)

        menu.addSeparator()
        act_quit = QAction("ออกจากแอป (Quit)", self)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_quit)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            self.show_and_raise()

    def show_and_raise(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def toggle_sidebar(self) -> None:
        """Toggle sidebar visibility and record manual user preference."""
        new_visible = self.sidebar_scroll.isHidden()
        self._sidebar_manual_override = new_visible
        self.sidebar_scroll.setVisible(new_visible)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._sidebar_manual_override is None and hasattr(self, "sidebar_scroll"):
            self.sidebar_scroll.setVisible(event.size().width() >= _COMPACT_SIDEBAR_THRESHOLD)

    def switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setProperty("active", "true" if i == index else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def set_status(self, text: str) -> None:
        self.status_lbl.setText(text)

    def _on_eyes_to_arms(self, x: int, y: int) -> None:
        self.arms_page.set_target_coords(x, y)
        self.switch_page(3)
        self.set_status(f"ส่งพิกัด ({x}, {y}) ไปหน้า แขน (Arms) แล้ว")

    def _on_files_to_keyboard(self, path: str) -> None:
        self.keyboard_page.set_input_text(path)
        self.switch_page(4)
        self.set_status("ส่งพาธไฟล์ไปหน้า คีย์บอร์ด แล้ว")

    def _toggle_kill_switch(self) -> None:
        if self._safety_ctrl.guard.locked:
            self.safety_page.unlock_now()
        else:
            self.safety_page.lock_now()
        self._update_safety_ui()

    def _update_safety_ui(self) -> None:
        locked = self._safety_ctrl.guard.locked
        self.sidebar_safety_badge.setText("LOCKED — ล็อกอยู่" if locked else "UNLOCKED — ปกติ")
        self.sidebar_safety_badge.setObjectName("BadgeDanger" if locked else "BadgeOk")
        self.sidebar_safety_badge.style().unpolish(self.sidebar_safety_badge)
        self.sidebar_safety_badge.style().polish(self.sidebar_safety_badge)
        self.btn_kill.setText("ปลดล็อก (UNLOCK)" if locked else "หยุดฉุกเฉิน (LOCK)")
        self.btn_kill.setObjectName("OkBtn" if locked else "DangerBtn")
        self.btn_kill.style().unpolish(self.btn_kill)
        self.btn_kill.style().polish(self.btn_kill)
        self.safety_page.sync_state()

    def shutdown(self) -> None:
        if self._safety_timer is not None:
            self._safety_timer.stop()
        self.voice_page.shutdown()
        self._safety_ctrl.guard.stop_hotkey_listener()
        if self._tray is not None:
            self._tray.hide()

    def quit_app(self) -> None:
        self._force_quit = True
        self.shutdown()
        QApplication.quit()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._force_quit and self._tray is not None and self._tray.isVisible():
            event.ignore()
            self.hide()
            if not self._tray_notified:
                self._tray_notified = True
                self._tray.showMessage(
                    "Ruri AI",
                    "ยังทำงานอยู่ใน System Tray — คลิกไอคอนเพื่อเปิดหน้าต่างหรือกด Quit เพื่อออก",
                    QSystemTrayIcon.MessageIcon.Information,
                    3000,
                )
            return
        self.shutdown()
        event.accept()


def run_qt_app(auto_refresh: bool = True) -> None:
    """Launch the modern PySide6 Ruri AI desktop application."""
    dpi_mode = enable_dpi_awareness()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Ruri AI")
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(STYLESHEET)

    win = ControlCenterWindow(dpi_mode=dpi_mode, auto_refresh=auto_refresh, enable_tray=True)
    win.show()
    sys.exit(app.exec())
