"""Safety module: Kill Switch, corner failsafe, policy engine, and audit logging."""

from safety.audit import AuditEntry, AuditLogger
from safety.controller import (
    SafetyController,
    get_safety_controller,
    reset_safety_controller,
    set_safety_controller,
)
from safety.guard import KillSwitchGuard, SafetyBlockedError
from safety.policy import (
    DEFAULT_ALLOWLIST,
    DEFAULT_HARD_BLOCK_KEYWORDS,
    PolicyDecision,
    SafetyPolicy,
)

__all__ = [
    "AuditEntry",
    "AuditLogger",
    "DEFAULT_ALLOWLIST",
    "DEFAULT_HARD_BLOCK_KEYWORDS",
    "KillSwitchGuard",
    "PolicyDecision",
    "SafetyBlockedError",
    "SafetyController",
    "SafetyPolicy",
    "get_safety_controller",
    "reset_safety_controller",
    "set_safety_controller",
]
