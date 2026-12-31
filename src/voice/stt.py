"""Speech-to-Text engines (Gemini Transcribe 1 + Free Google Web Speech STT).

Both engines lazily import their heavy dependencies so app startup stays fast.
"""

from __future__ import annotations

import base64
import io
import os
from typing import Any


class GeminiTranscriber:
    """Transcribe WAV audio bytes using ``gemini-transcribe-1`` on ``v1beta``."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str = "gemini-transcribe-1",
        client: Any = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or ""
        self.model = model
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise ValueError("กรุณาระบุ GEMINI_API_KEY ก่อนใช้งาน Gemini STT")
            from google import genai

            self._client = genai.Client(
                api_key=self.api_key,
                http_options={"api_version": "v1beta"},
            )
        return self._client

    def transcribe_wav(
        self,
        wav_bytes: bytes,
        language_codes: list[str] | None = None,
    ) -> str:
        """Transcribe WAV audio bytes into text (Thai/English by default)."""
        if not wav_bytes:
            return ""
        client = self._get_client()
        b64_audio = base64.b64encode(wav_bytes).decode("ascii")
        interaction = client.interactions.create(
            model=self.model,
            input=[
                {
                    "type": "audio",
                    "data": b64_audio,
                    "mime_type": "audio/wav",
                }
            ],
            generation_config={
                "transcription_config": {
                    "mode": "smart",
                    "language_codes": language_codes or ["th-TH", "en-US"],
                }
            },
        )
        return (getattr(interaction, "output_text", None) or "").strip()


class FreeGoogleTranscriber:
    """Free Thai/English STT via ``SpeechRecognition`` (no API key required)."""

    def __init__(self, *, language: str = "th-TH") -> None:
        self.language = language

    def transcribe_wav(self, wav_bytes: bytes, language: str | None = None) -> str:
        """Transcribe WAV bytes via Google Web Speech recognizer (free)."""
        if not wav_bytes:
            return ""
        import speech_recognition as sr

        recognizer = sr.Recognizer()
        with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
            audio_data = recognizer.record(source)
        try:
            text = recognizer.recognize_google(audio_data, language=language or self.language)
            return (text or "").strip()
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as exc:
            raise RuntimeError(f"บริการถอดเสียงฟรีเชื่อมต่อไม่สำเร็จ: {exc}") from exc
