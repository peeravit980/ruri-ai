"""Kill Switch, Corner Failsafe, and global emergency hotkey listener."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from datetime import datetime, timezone

# Virtual-key codes for default Kill Switch: Ctrl + Alt + Shift + Esc
_VK_SHIFT = 0x10
_VK_CONTROL = 0x11
_VK_MENU = 0x12  # Alt
_VK_ESCAPE = 0x1B


class SafetyBlockedError(RuntimeError):
    """Raised when the Safety Gate blocks a real mouse or keyboard action."""


def _is_vk_down(vk: int) -> bool:
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    return bool(user32.GetAsyncKeyState(int(vk)) & 0x8000)


class KillSwitchGuard:
    """Thread-safe emergency stop mechanism with optional corner failsafe and global hotkey."""

    def __init__(
        self,
        *,
        corner_failsafe_enabled: bool = False,
        corner_margin_px: int = 2,
    ) -> None:
        self._lock = threading.RLock()
        self._locked = False
        self._reason = ""
        self._locked_at_utc: str | None = None

        self.corner_failsafe_enabled = bool(corner_failsafe_enabled)
        self.corner_margin_px = max(0, int(corner_margin_px))

        self._stop_event = threading.Event()
        self._listener_thread: threading.Thread | None = None

    @property
    def locked(self) -> bool:
        with self._lock:
            return self._locked

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason

    def trigger(self, reason: str = "manual-lock") -> None:
        """Immediately engage the Kill Switch."""
        with self._lock:
            self._locked = True
            self._reason = reason
            self._locked_at_utc = datetime.now(timezone.utc).isoformat()

    def unlock(self) -> None:
        """Manually disengage the Kill Switch."""
        with self._lock:
            self._locked = False
            self._reason = ""
            self._locked_at_utc = None

    def status(self) -> dict[str, object]:
        with self._lock:
            return {
                "locked": self._locked,
                "reason": self._reason,
                "locked_at_utc": self._locked_at_utc,
                "corner_failsafe_enabled": self.corner_failsafe_enabled,
                "corner_margin_px": self.corner_margin_px,
            }

    def check_corner_failsafe(self) -> bool:
        """Check whether the cursor is tucked into the top-left corner of the virtual desktop."""
        if not self.corner_failsafe_enabled:
            return False

        from arms.mouse import get_cursor_position
        from eyes.dpi import get_virtual_screen_bounds

        bounds = get_virtual_screen_bounds()
        if bounds["width"] <= 0 or bounds["height"] <= 0:
            return False

        cx, cy = get_cursor_position()
        if cx <= bounds["left"] + self.corner_margin_px and cy <= bounds["top"] + self.corner_margin_px:
            self.trigger(f"corner-failsafe ({cx}, {cy})")
            return True
        return False

    def assert_ready(self) -> None:
        """Raise SafetyBlockedError if locked or if corner failsafe triggers."""
        with self._lock:
            if self._locked:
                raise SafetyBlockedError(f"Kill Switch is LOCKED ({self._reason}).")

        if self.check_corner_failsafe():
            raise SafetyBlockedError(f"Kill Switch triggered ({self.reason}).")

    def start_hotkey_listener(self, poll_interval_s: float = 0.05) -> None:
        """Start a background thread polling Ctrl+Alt+Shift+Esc to engage the Kill Switch."""
        if sys.platform != "win32":
            return
        with self._lock:
            if self._listener_thread is not None and self._listener_thread.is_alive():
                return
            self._stop_event.clear()

            def _loop() -> None:
                while not self._stop_event.is_set():
                    if (
                        _is_vk_down(_VK_CONTROL)
                        and _is_vk_down(_VK_MENU)
                        and _is_vk_down(_VK_SHIFT)
                        and _is_vk_down(_VK_ESCAPE)
                    ):
                        self.trigger("hotkey (Ctrl+Alt+Shift+Esc)")
                    time.sleep(poll_interval_s)

            thread = threading.Thread(target=_loop, daemon=True, name="kill-switch-hotkey")
            self._listener_thread = thread
            thread.start()

    def stop_hotkey_listener(self) -> None:
        """Stop the background hotkey listener thread."""
        self._stop_event.set()
        with self._lock:
            self._listener_thread = None
