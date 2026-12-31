"""Central SafetyController coordinating KillSwitchGuard, SafetyPolicy, and AuditLogger."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from safety.audit import AuditEntry, AuditLogger
from safety.guard import KillSwitchGuard, SafetyBlockedError
from safety.policy import PolicyDecision, SafetyPolicy

if TYPE_CHECKING:
    from eyes.windows import WindowInfo


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


class SafetyController:
    """Unified safety gate invoked before real desktop control actions."""

    def __init__(
        self,
        *,
        guard: KillSwitchGuard | None = None,
        policy: SafetyPolicy | None = None,
        audit: AuditLogger | None = None,
    ) -> None:
        self.guard = guard or KillSwitchGuard()
        self.policy = policy or SafetyPolicy()
        self.audit = audit or AuditLogger()

    def _resolve_target_window(self, window: WindowInfo | None) -> WindowInfo | None:
        if window is not None:
            return window
        try:
            from eyes.windows import get_active_window

            return get_active_window()
        except Exception:
            return None

    def check_and_log(
        self,
        module: str,
        action: str,
        *,
        dry_run: bool = False,
        window: WindowInfo | None = None,
        details: str = "",
    ) -> PolicyDecision:
        """Check safety rules and record an audit log entry.

        Dry-run actions are always logged as allowed and never raise.
        Real actions raise SafetyBlockedError if locked or denied by policy.
        """
        target = self._resolve_target_window(window)
        proc = (target.process_name if target else "").strip()
        title = (target.title if target else "").strip()

        if dry_run:
            decision = PolicyDecision(
                allowed=True,
                reason="dry-run",
                target_window=title,
                target_process=proc,
            )
            self.audit.log(
                AuditEntry(
                    timestamp_utc=_now_utc(),
                    module=module,
                    action=action,
                    dry_run=True,
                    allowed=True,
                    target_process=proc,
                    target_window=title,
                    reason="dry-run",
                    details=details,
                )
            )
            return decision

        try:
            self.guard.assert_ready()
        except SafetyBlockedError as exc:
            self.audit.log(
                AuditEntry(
                    timestamp_utc=_now_utc(),
                    module=module,
                    action=action,
                    dry_run=False,
                    allowed=False,
                    target_process=proc,
                    target_window=title,
                    reason=str(exc),
                    details=details,
                )
            )
            raise

        decision = self.policy.evaluate(target, action=action)
        self.audit.log(
            AuditEntry(
                timestamp_utc=_now_utc(),
                module=module,
                action=action,
                dry_run=False,
                allowed=decision.allowed,
                target_process=decision.target_process,
                target_window=decision.target_window,
                reason=decision.reason,
                details=details,
            )
        )
        if not decision.allowed:
            raise SafetyBlockedError(f"Action blocked by safety policy: {decision.reason}")
        return decision


_DEFAULT_LOCK = threading.RLock()
_DEFAULT_CONTROLLER: SafetyController | None = None


def get_safety_controller() -> SafetyController:
    global _DEFAULT_CONTROLLER
    with _DEFAULT_LOCK:
        if _DEFAULT_CONTROLLER is None:
            _DEFAULT_CONTROLLER = SafetyController()
        return _DEFAULT_CONTROLLER


def set_safety_controller(controller: SafetyController) -> None:
    global _DEFAULT_CONTROLLER
    with _DEFAULT_LOCK:
        _DEFAULT_CONTROLLER = controller


def reset_safety_controller() -> SafetyController:
    global _DEFAULT_CONTROLLER
    with _DEFAULT_LOCK:
        if _DEFAULT_CONTROLLER is not None:
            _DEFAULT_CONTROLLER.guard.stop_hotkey_listener()
        _DEFAULT_CONTROLLER = SafetyController()
        return _DEFAULT_CONTROLLER
