"""Wake word and emergency stop phrase detection (zero external audio deps)."""

from __future__ import annotations

import re

from pydantic import BaseModel

DEFAULT_WAKE_WORDS: list[str] = [
    "รูริ เอไอ",
    "รูริ",
    "สวัสดีรูริ",
    "ruri ai",
    "ruri",
    "hey ruri",
    "เอไอ",
    "เอ ไอ",
    "ai",
    "สวัสดีเอไอ",
    "hey ai",
]

EMERGENCY_STOP_PHRASES: list[str] = [
    "หยุดฉุกเฉิน",
    "ล็อกระบบ",
    "ล็อกฉุกเฉิน",
    "emergency stop",
    "kill switch",
]

_WS_RE = re.compile(r"\s+")
_PUNCT_STRIP_RE = re.compile(r"^[\s,.:;!?\"'“”‘’\-—–]+|[\s,.:;!?\"'“”‘’\-—–]+$")


class WakeMatchResult(BaseModel):
    """Outcome of checking a transcript against configured wake words."""

    matched: bool
    wake_word: str | None = None
    command_text: str = ""


def _normalize_text(text: str) -> str:
    return _WS_RE.sub(" ", text.strip()).lower()


def _clean_command(text: str) -> str:
    return _PUNCT_STRIP_RE.sub("", text).strip()


def match_wake_word(
    transcript: str,
    wake_words: list[str] | None = None,
) -> WakeMatchResult:
    """Match a wake word at the start or inside a transcript.

    Strips the matched wake word and returns any trailing command text.
    If the transcript contains only the wake word (plus punctuation/filler
    whitespace), ``matched=True`` and ``command_text=""`` indicates wake-only
    activation.
    """
    raw = transcript.strip()
    if not raw:
        return WakeMatchResult(matched=False)

    candidates = wake_words if wake_words is not None else DEFAULT_WAKE_WORDS
    # Sort longest first so "สวัสดีเอไอ" / "hey ai" match before "เอไอ" / "ai"
    ordered = sorted(
        (w.strip() for w in candidates if w and w.strip()),
        key=len,
        reverse=True,
    )
    if not ordered:
        return WakeMatchResult(matched=False)

    norm_raw = _normalize_text(raw)

    # 1. Prefer prefix match (most natural for spoken commands)
    for word in ordered:
        norm_word = _normalize_text(word)
        if not norm_word:
            continue
        pattern = re.compile(rf"^{re.escape(norm_word)}(?=$|[\s,.:;!?]|[^\x00-\x7f])", re.IGNORECASE)
        if pattern.search(norm_raw):
            # Enforce word boundary for pure ASCII wake words (e.g. avoid matching "aim" for "ai")
            if norm_word.isascii():
                ascii_pat = re.compile(rf"^{re.escape(norm_word)}(?=$|[\s,.:;!?])", re.IGNORECASE)
                m = ascii_pat.search(norm_raw)
                if not m:
                    continue
                tail = raw[len(raw) - len(norm_raw[m.end() :]):] if len(raw) == len(norm_raw) else norm_raw[m.end():]
                return WakeMatchResult(matched=True, wake_word=word, command_text=_clean_command(tail))
            # Thai/Unicode wake word: allow direct continuation without space
            # Locate end index in case-folded normalized string
            match_end = len(norm_word)
            tail = norm_raw[match_end:]
            return WakeMatchResult(matched=True, wake_word=word, command_text=_clean_command(tail))

    # 2. Substring match (e.g. "นี่ครับ เอไอ เปิดโน้ตแพดหน่อย")
    for word in ordered:
        norm_word = _normalize_text(word)
        if not norm_word:
            continue
        if norm_word.isascii():
            ascii_pat = re.compile(rf"(?:^|[\s,.:;!?])({re.escape(norm_word)})(?=$|[\s,.:;!?])", re.IGNORECASE)
            m = ascii_pat.search(norm_raw)
            if m:
                tail = norm_raw[m.end(1):]
                return WakeMatchResult(matched=True, wake_word=word, command_text=_clean_command(tail))
        else:
            idx = norm_raw.find(norm_word)
            if idx != -1:
                tail = norm_raw[idx + len(norm_word):]
                return WakeMatchResult(matched=True, wake_word=word, command_text=_clean_command(tail))

    return WakeMatchResult(matched=False)


def is_emergency_stop(transcript: str) -> bool:
    """Return True if the transcript contains an emergency stop phrase."""
    norm = _normalize_text(transcript)
    if not norm:
        return False
    for phrase in EMERGENCY_STOP_PHRASES:
        norm_phrase = _normalize_text(phrase)
        if norm_phrase and norm_phrase in norm:
            return True
    return False
