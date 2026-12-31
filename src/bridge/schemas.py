"""Schemas, MCP config generator, and closed-loop verification helper for Bridge."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel

from arms import move as mouse_move
from eyes import capture_screen, list_windows
from keyboard import type_text as kb_type_text
from safety import get_safety_controller


class ClosedLoopStep(BaseModel):
    """Single stage result in a See -> Safety -> Act -> Verify run."""

    stage: str
    ok: bool
    summary: str


class ClosedLoopReport(BaseModel):
    """Full report returned by run_closed_loop_demo()."""

    dry_run: bool
    ok: bool
    steps: list[ClosedLoopStep]


def get_project_root() -> Path:
    """Resolve the repository root directory from src/bridge/schemas.py."""
    return Path(__file__).resolve().parents[2]


def get_mcp_config_dict(project_root: Path | None = None) -> dict[str, Any]:
    """Return an mcpServers JSON snippet ready to paste into an AI client config."""
    root = project_root or get_project_root()
    venv_python = root / ".venv" / "Scripts" / "python.exe"
    return {
        "mcpServers": {
            "ai-eyes-arms-legs": {
                "command": str(venv_python),
                "args": ["-m", "bridge"],
            }
        }
    }


def run_closed_loop_demo(dry_run: bool = True) -> ClosedLoopReport:
    """Run a safe closed-loop check: See -> Safety -> Act -> Verify."""
    steps: list[ClosedLoopStep] = []

    # 1. See
    try:
        cap = capture_screen(monitor_index=1, as_base64=False)
        wins = list_windows()
        steps.append(
            ClosedLoopStep(
                stage="See",
                ok=True,
                summary=f"Captured {cap.width}x{cap.height}, visible windows={len(wins)}",
            )
        )
    except Exception as exc:
        steps.append(ClosedLoopStep(stage="See", ok=False, summary=f"Failed: {exc}"))
        return ClosedLoopReport(dry_run=dry_run, ok=False, steps=steps)

    # 2. Safety
    try:
        ctrl = get_safety_controller()
        st = ctrl.guard.status()
        locked = bool(st["locked"])
        ok_safety = dry_run or (not locked)
        steps.append(
            ClosedLoopStep(
                stage="Safety",
                ok=ok_safety,
                summary=f"locked={locked}, strict_allowlist={ctrl.policy.require_allowlist}, recent_see={ctrl.policy.has_recent_see()}",
            )
        )
        if not ok_safety:
            return ClosedLoopReport(dry_run=dry_run, ok=False, steps=steps)
    except Exception as exc:
        steps.append(ClosedLoopStep(stage="Safety", ok=False, summary=f"Failed: {exc}"))
        return ClosedLoopReport(dry_run=dry_run, ok=False, steps=steps)

    # 3. Act
    try:
        m_res = mouse_move(100, 100, dry_run=dry_run)
        k_res = kb_type_text("test", dry_run=dry_run)
        steps.append(
            ClosedLoopStep(
                stage="Act",
                ok=True,
                summary=f"{m_res.message} | {k_res.message}",
            )
        )
    except Exception as exc:
        steps.append(ClosedLoopStep(stage="Act", ok=False, summary=f"Blocked/Failed: {exc}"))
        return ClosedLoopReport(dry_run=dry_run, ok=False, steps=steps)

    # 4. Verify
    try:
        cap2 = capture_screen(monitor_index=1, as_base64=False)
        steps.append(
            ClosedLoopStep(
                stage="Verify",
                ok=True,
                summary=f"Re-captured {cap2.width}x{cap2.height} at {cap2.timestamp_utc[:19]}Z",
            )
        )
    except Exception as exc:
        steps.append(ClosedLoopStep(stage="Verify", ok=False, summary=f"Failed: {exc}"))
        return ClosedLoopReport(dry_run=dry_run, ok=False, steps=steps)

    return ClosedLoopReport(
        dry_run=dry_run,
        ok=all(s.ok for s in steps),
        steps=steps,
    )
