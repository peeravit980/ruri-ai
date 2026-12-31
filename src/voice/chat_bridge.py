"""Cross-process file IPC queue linking the Desktop App voice tab and AI Chat (MCP).

Stores JSON state atomically under ``<project>/.voice_bridge/`` using only
Python stdlib and Pydantic so startup stays instant and zero external brokers
are needed.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

_MAX_HISTORY = 30


def resolve_default_bridge_dir() -> Path:
    """Resolve the shared `.voice_bridge` directory safely in dev, frozen, and wheel modes."""
    env_dir = os.environ.get("AI_CONTROL_BRIDGE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    if getattr(sys, "frozen", False):
        shared_dir = Path.home() / ".gemini" / "antigravity" / "scratch" / "ai-eyes-arms-legs" / ".voice_bridge"
        if shared_dir.parent.exists():
            return shared_dir
        return Path(sys.executable).resolve().parent / ".voice_bridge"
    dev_root = Path(__file__).resolve().parents[2]
    if (dev_root / "pyproject.toml").is_file():
        return dev_root / ".voice_bridge"
    return Path.home() / ".ruri_ai" / ".voice_bridge"


_DEFAULT_BRIDGE_DIR = resolve_default_bridge_dir()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class VoiceCommandItem(BaseModel):
    """A spoken/typed command waiting for the AI Chat to analyze."""

    id: str
    text: str
    created_at: str
    status: Literal["pending", "answered"] = "pending"
    audio_path: str | None = None


class VoiceReplyItem(BaseModel):
    """A reply posted by the AI Chat for the Desktop App to display and speak."""

    id: str
    command_id: str | None = None
    text: str
    speak: bool = True
    created_at: str
    consumed: bool = False


class VoiceChatBridge:
    """Thread-safe atomic JSON queue connecting the Voice UI and MCP server."""

    def __init__(self, bridge_dir: Path | None = None) -> None:
        self.bridge_dir = Path(bridge_dir) if bridge_dir is not None else _DEFAULT_BRIDGE_DIR
        self._commands_file = self.bridge_dir / "commands.json"
        self._replies_file = self.bridge_dir / "replies.json"
        self._audio_file = self.bridge_dir / "last_utterance.wav"
        self._lock = threading.Lock()

    def _ensure_dir(self) -> None:
        self.bridge_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _read_json_list(path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _write_json_atomic(self, path: Path, payload: Any) -> None:
        self._ensure_dir()
        tmp = path.with_suffix(f".{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def submit_command(
        self,
        text: str,
        *,
        wav_bytes: bytes | None = None,
        dedupe_window_s: float = 5.0,
    ) -> VoiceCommandItem:
        """Enqueue a pending voice command (and optionally save last audio WAV).

        Coalesces identical pending commands received within ``dedupe_window_s``
        seconds so repeated mic triggers do not waste AI chat tokens.
        """
        clean = (text or "").strip()
        if not clean:
            raise ValueError("Command text must not be empty")

        with self._lock:
            self._ensure_dir()
            saved_audio_path: str | None = None
            if wav_bytes:
                tmp_wav = self._audio_file.with_suffix(f".{uuid.uuid4().hex[:6]}.tmp")
                tmp_wav.write_bytes(wav_bytes)
                os.replace(tmp_wav, self._audio_file)
                saved_audio_path = str(self._audio_file)

            rows = self._read_json_list(self._commands_file)
            if dedupe_window_s > 0 and rows:
                now_utc = datetime.now(timezone.utc)
                clean_cf = clean.casefold()
                for row in reversed(rows):
                    if row.get("status") != "pending":
                        continue
                    prev_text = str(row.get("text") or "").strip().casefold()
                    if prev_text == clean_cf:
                        created_raw = str(row.get("created_at") or "")
                        try:
                            created_dt = datetime.fromisoformat(created_raw)
                            if created_dt.tzinfo is None:
                                created_dt = created_dt.replace(tzinfo=timezone.utc)
                            age_s = (now_utc - created_dt).total_seconds()
                        except ValueError:
                            age_s = dedupe_window_s + 1.0
                        if 0.0 <= age_s <= dedupe_window_s:
                            if saved_audio_path is not None:
                                row["audio_path"] = saved_audio_path
                                self._write_json_atomic(self._commands_file, rows)
                            return VoiceCommandItem(**row)
                    break

            item = VoiceCommandItem(
                id=uuid.uuid4().hex[:12],
                text=clean,
                created_at=_utc_now_iso(),
                status="pending",
                audio_path=saved_audio_path,
            )
            rows.append(item.model_dump())
            rows = rows[-_MAX_HISTORY:]
            self._write_json_atomic(self._commands_file, rows)
            return item

    def get_pending_commands(self, limit: int = 10) -> list[VoiceCommandItem]:
        """Return pending commands waiting to be handled by the AI Chat."""
        with self._lock:
            rows = self._read_json_list(self._commands_file)
            pending = [VoiceCommandItem(**r) for r in rows if r.get("status") == "pending"]
            if limit > 0:
                return pending[-limit:]
            return pending

    def post_reply(
        self,
        text: str,
        *,
        command_id: str | None = None,
        speak: bool = True,
    ) -> VoiceReplyItem:
        """Post a reply from the AI Chat and mark matching command(s) answered."""
        clean = (text or "").strip()
        if not clean:
            raise ValueError("Reply text must not be empty")

        with self._lock:
            self._ensure_dir()
            # Mark target command(s) answered
            cmd_rows = self._read_json_list(self._commands_file)
            changed = False
            for r in cmd_rows:
                if r.get("status") != "pending":
                    continue
                if command_id is None or r.get("id") == command_id:
                    r["status"] = "answered"
                    changed = True
            if changed:
                self._write_json_atomic(self._commands_file, cmd_rows)

            reply = VoiceReplyItem(
                id=uuid.uuid4().hex[:12],
                command_id=command_id,
                text=clean,
                speak=bool(speak),
                created_at=_utc_now_iso(),
                consumed=False,
            )
            rep_rows = self._read_json_list(self._replies_file)
            rep_rows.append(reply.model_dump())
            rep_rows = rep_rows[-_MAX_HISTORY:]
            self._write_json_atomic(self._replies_file, rep_rows)
            return reply

    def has_unconsumed_replies(self) -> bool:
        """Cheap non-mutating check used by the GUI poller."""
        rows = self._read_json_list(self._replies_file)
        return any(not r.get("consumed", False) for r in rows)

    def pop_unconsumed_replies(self) -> list[VoiceReplyItem]:
        """Atomically consume and return all unconsumed replies in FIFO order."""
        with self._lock:
            rows = self._read_json_list(self._replies_file)
            items: list[VoiceReplyItem] = []
            changed = False
            for r in rows:
                if not r.get("consumed", False):
                    r["consumed"] = True
                    changed = True
                    items.append(VoiceReplyItem(**r))
            if changed:
                self._write_json_atomic(self._replies_file, rows)
            return items

    def status(self) -> dict[str, Any]:
        """Return summary statistics for the Voice Chat Bridge queues."""
        with self._lock:
            cmd_rows = self._read_json_list(self._commands_file)
            rep_rows = self._read_json_list(self._replies_file)
            pending_count = sum(1 for r in cmd_rows if r.get("status") == "pending")
            unconsumed_count = sum(1 for r in rep_rows if not r.get("consumed", False))
            return {
                "bridge_dir": str(self.bridge_dir),
                "pending_count": pending_count,
                "unconsumed_reply_count": unconsumed_count,
                "last_command": cmd_rows[-1] if cmd_rows else None,
                "last_reply": rep_rows[-1] if rep_rows else None,
            }


_singleton_bridge: VoiceChatBridge | None = None
_singleton_lock = threading.Lock()


def get_voice_chat_bridge(bridge_dir: Path | None = None) -> VoiceChatBridge:
    """Return the process-wide ``VoiceChatBridge`` singleton (or a custom-dir instance)."""
    if bridge_dir is not None:
        return VoiceChatBridge(bridge_dir=bridge_dir)
    global _singleton_bridge
    with _singleton_lock:
        if _singleton_bridge is None:
            _singleton_bridge = VoiceChatBridge()
        return _singleton_bridge
