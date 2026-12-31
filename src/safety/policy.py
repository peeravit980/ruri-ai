"""App Allowlist, Hard Blocklist, and See-Before-Acting policy evaluation."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    from eyes.windows import WindowInfo

DEFAULT_HARD_BLOCK_KEYWORDS: set[str] = {
    "registry editor",
    "task manager",
    "user account control",
    "password",
    "1password",
    "bitwarden",
    "keepass",
    "credential",
    "banking",
    "payment",
    "checkout",
}

DEFAULT_ALLOWLIST: set[str] = {
    "notepad.exe",
    "mspaint.exe",
}


class PolicyDecision(BaseModel):
    """Decision returned when evaluating whether a desktop action is allowed."""

    allowed: bool
    reason: str
    target_window: str = ""
    target_process: str = ""
    requires_permission: bool = False


class SafetyPolicy:
    """Thread-safe policy gate enforcing Hard Blocklist, Allowlist, and See-Before-Acting."""

    def __init__(
        self,
        *,
        hard_block_keywords: set[str] | None = None,
        allowlist: set[str] | None = None,
        require_allowlist: bool = False,
        require_recent_see: bool = False,
        see_ttl_seconds: float = 30.0,
    ) -> None:
        self._lock = threading.RLock()
        self.hard_block_keywords = {
            k.strip().casefold() for k in (hard_block_keywords if hard_block_keywords is not None else DEFAULT_HARD_BLOCK_KEYWORDS)
        }
        self.allowlist = {
            a.strip().casefold() for a in (allowlist if allowlist is not None else DEFAULT_ALLOWLIST)
        }
        self.require_allowlist = bool(require_allowlist)
        self.require_recent_see = bool(require_recent_see)
        self.see_ttl_seconds = float(see_ttl_seconds)
        self._last_see_monotonic: float | None = None
        self._last_see_source: str = ""

    def record_see(self, source: str = "eyes") -> None:
        """Record that a fresh visual/UI snapshot was just observed."""
        with self._lock:
            self._last_see_monotonic = time.monotonic()
            self._last_see_source = source

    def has_recent_see(self) -> bool:
        with self._lock:
            if self._last_see_monotonic is None:
                return False
            return (time.monotonic() - self._last_see_monotonic) <= self.see_ttl_seconds

    def allow_app(self, name: str) -> None:
        cleaned = name.strip().casefold()
        if not cleaned:
            return
        with self._lock:
            self.allowlist.add(cleaned)

    def remove_app(self, name: str) -> None:
        cleaned = name.strip().casefold()
        with self._lock:
            self.allowlist.discard(cleaned)

    def list_allowlist(self) -> list[str]:
        with self._lock:
            return sorted(self.allowlist)

    def evaluate(self, window: WindowInfo | None, *, action: str) -> PolicyDecision:
        """Evaluate whether `action` may run against `window`."""
        title = (window.title if window else "").strip()
        proc = (window.process_name if window else "").strip()
        title_cf = title.casefold()
        proc_cf = proc.casefold()

        with self._lock:
            if self.require_recent_see and not self.has_recent_see():
                return PolicyDecision(
                    allowed=False,
                    reason=f"see-before-acting: no recent screen/UI snapshot within {self.see_ttl_seconds:.0f}s",
                    target_window=title,
                    target_process=proc,
                    requires_permission=False,
                )

            for kw in self.hard_block_keywords:
                if kw and (kw in title_cf or kw in proc_cf):
                    return PolicyDecision(
                        allowed=False,
                        reason=f"hard-blocklist match ({kw!r})",
                        target_window=title,
                        target_process=proc,
                        requires_permission=False,
                    )

            if self.require_allowlist:
                if not proc_cf:
                    return PolicyDecision(
                        allowed=False,
                        reason="strict-allowlist: target process unknown",
                        target_window=title,
                        target_process=proc,
                        requires_permission=True,
                    )
                if proc_cf not in self.allowlist:
                    return PolicyDecision(
                        allowed=False,
                        reason=f"strict-allowlist: {proc!r} is not in allowlist",
                        target_window=title,
                        target_process=proc,
                        requires_permission=True,
                    )

        return PolicyDecision(
            allowed=True,
            reason=f"allowed ({action})",
            target_window=title,
            target_process=proc,
            requires_permission=False,
        )
