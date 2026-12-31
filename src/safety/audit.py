"""Privacy-safe in-memory and optional JSONL Audit Logger."""

from __future__ import annotations

import threading
from collections import deque
from pathlib import Path

from pydantic import BaseModel


class AuditEntry(BaseModel):
    """Audit record for a single action attempt. Never stores raw typed text."""

    timestamp_utc: str
    module: str
    action: str
    dry_run: bool
    allowed: bool
    target_process: str = ""
    target_window: str = ""
    reason: str = ""
    details: str = ""


class AuditLogger:
    """Thread-safe ring-buffer audit logger with optional JSONL persistence."""

    def __init__(
        self,
        log_path: str | Path | None = None,
        *,
        max_memory_entries: int = 500,
    ) -> None:
        self._lock = threading.RLock()
        self.log_path = Path(log_path) if log_path is not None else None
        self._entries: deque[AuditEntry] = deque(maxlen=max(1, int(max_memory_entries)))

    def log(self, entry: AuditEntry) -> None:
        with self._lock:
            self._entries.append(entry)
            if self.log_path is not None:
                try:
                    self.log_path.parent.mkdir(parents=True, exist_ok=True)
                    with self.log_path.open("a", encoding="utf-8") as fh:
                        fh.write(entry.model_dump_json() + "\n")
                except OSError:
                    pass

    def recent(self, limit: int = 50) -> list[AuditEntry]:
        with self._lock:
            items = list(self._entries)
        if limit > 0:
            items = items[-limit:]
        return items

    def clear_memory(self) -> None:
        with self._lock:
            self._entries.clear()
