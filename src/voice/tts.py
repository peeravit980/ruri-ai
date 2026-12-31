"""Text-to-Speech engines: Google Thai Female TTS, Edge Thai Neural TTS, Gemini TTS, and SAPI.

All heavy dependencies (``gtts``, ``edge_tts``, ``google.genai``, ``win32com``)
are lazily imported only when synthesizing/speaking so app startup stays instant.
"""

from __future__ import annotations

import asyncio
import base64
import io
import os
import re
import threading
from collections import OrderedDict
from typing import Any, Callable

from voice.audio import ensure_wav_bytes, play_mp3_bytes, play_wav_bytes

THAI_GOOGLE_FEMALE_VOICE = "th-TH-GoogleFemale"
THAI_EDGE_VOICES: list[str] = [
    "th-TH-NiwatNeural",
    "th-TH-PremwadeeNeural",
]
THAI_VOICES: list[str] = [THAI_GOOGLE_FEMALE_VOICE, *THAI_EDGE_VOICES]
GEMINI_TTS_VOICES: list[str] = ["Kore", "Puck", "Aoede", "Fenrir", "Leda"]
ALL_TTS_VOICES: list[str] = THAI_VOICES + GEMINI_TTS_VOICES

_MARKDOWN_NOISE_RE = re.compile(r"[*`#_~]+")
_WS_RE = re.compile(r"\s+")


def clean_text_for_speech(text: str) -> str:
    """Strip markdown markers and collapse whitespace before TTS synthesis."""
    if not text:
        return ""
    cleaned = _MARKDOWN_NOISE_RE.sub("", text)
    return _WS_RE.sub(" ", cleaned).strip()


def resolve_voice_for_engine(engine: str, voice: str | None) -> str:
    """Return a valid voice ID for the target TTS engine."""
    v = (voice or "").strip()
    if engine == "gtts_thai":
        return THAI_GOOGLE_FEMALE_VOICE
    if engine == "edge_thai":
        if v in THAI_EDGE_VOICES or (v.startswith("th-TH-") and v != THAI_GOOGLE_FEMALE_VOICE) or "Neural" in v:
            return v
        return THAI_EDGE_VOICES[0]
    if engine == "gemini":
        if v in GEMINI_TTS_VOICES:
            return v
        return GEMINI_TTS_VOICES[0]
    return v or THAI_GOOGLE_FEMALE_VOICE


class GoogleThaiFemaleTTS:
    """Free, reliable Thai female TTS via ``gTTS`` (zero API key required).

    Includes a thread-safe in-memory LRU cache so repeated Thai phrases play
    instantly without a network roundtrip.
    """

    def __init__(
        self,
        *,
        lang: str = "th",
        cache_size: int = 32,
        synthesizer: Callable[[str, str], bytes] | None = None,
    ) -> None:
        self.lang = lang
        self._cache_size = max(0, cache_size)
        self._cache: OrderedDict[tuple[str, str], bytes] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._synthesizer = synthesizer

    def clear_cache(self) -> None:
        """Clear the in-memory MP3 cache."""
        with self._cache_lock:
            self._cache.clear()

    def _synthesize_remote(self, text: str, lang: str) -> bytes:
        from gtts import gTTS

        buf = io.BytesIO()
        tts = gTTS(text=text, lang=lang)
        tts.write_to_fp(buf)
        return buf.getvalue()

    def synthesize_mp3(self, text: str, lang: str | None = None) -> bytes:
        """Convert text into MP3 audio bytes using Google Thai female voice (with LRU cache)."""
        clean = clean_text_for_speech(text)
        if not clean:
            return b""

        selected_lang = lang or self.lang
        cache_key = (selected_lang, clean)

        if self._cache_size > 0:
            with self._cache_lock:
                cached = self._cache.get(cache_key)
                if cached is not None:
                    self._cache.move_to_end(cache_key)
                    return cached

        if self._synthesizer is not None:
            mp3_bytes = self._synthesizer(clean, selected_lang)
        else:
            mp3_bytes = self._synthesize_remote(clean, selected_lang)

        if not mp3_bytes:
            raise RuntimeError("Google Thai Female TTS did not return audio data")

        if self._cache_size > 0:
            with self._cache_lock:
                self._cache[cache_key] = mp3_bytes
                self._cache.move_to_end(cache_key)
                while len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
        return mp3_bytes


class EdgeThaiTTS:
    """Free natural Thai neural TTS via ``edge-tts`` (no API key required).

    Includes a thread-safe in-memory LRU cache so repeated Thai phrases play
    instantly without a network roundtrip.
    """

    def __init__(
        self,
        *,
        voice: str = "th-TH-NiwatNeural",
        rate: str = "+5%",
        cache_size: int = 32,
        synthesizer: Callable[[str, str, str], bytes] | None = None,
    ) -> None:
        self.voice = resolve_voice_for_engine("edge_thai", voice)
        self.rate = rate
        self._cache_size = max(0, cache_size)
        self._cache: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._synthesizer = synthesizer

    def clear_cache(self) -> None:
        """Clear the in-memory MP3 cache."""
        with self._cache_lock:
            self._cache.clear()

    def _synthesize_remote(self, text: str, voice: str, rate: str) -> bytes:
        async def _run() -> bytes:
            import edge_tts

            communicate = edge_tts.Communicate(text, voice=voice, rate=rate)
            chunks: list[bytes] = []
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio":
                    data = chunk.get("data")
                    if data:
                        chunks.append(bytes(data))
            return b"".join(chunks)

        return asyncio.run(_run())

    def synthesize_mp3(
        self,
        text: str,
        voice: str | None = None,
        rate: str | None = None,
    ) -> bytes:
        """Convert text into MP3 audio bytes using Thai Neural TTS (with LRU cache)."""
        clean = clean_text_for_speech(text)
        if not clean:
            return b""

        selected_voice = resolve_voice_for_engine("edge_thai", voice or self.voice)
        selected_rate = rate if rate is not None else self.rate
        cache_key = (selected_voice, selected_rate, clean)

        if self._cache_size > 0:
            with self._cache_lock:
                cached = self._cache.get(cache_key)
                if cached is not None:
                    self._cache.move_to_end(cache_key)
                    return cached

        if self._synthesizer is not None:
            mp3_bytes = self._synthesizer(clean, selected_voice, selected_rate)
        else:
            mp3_bytes = self._synthesize_remote(clean, selected_voice, selected_rate)

        if not mp3_bytes:
            raise RuntimeError("Edge Thai TTS did not return audio data")

        if self._cache_size > 0:
            with self._cache_lock:
                self._cache[cache_key] = mp3_bytes
                self._cache.move_to_end(cache_key)
                while len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
        return mp3_bytes


class GeminiTTS:
    """Synthesize speech WAV audio using ``gemini-3.8-flash-lite-tts`` on ``v1beta``.

    Includes a thread-safe in-memory LRU cache so repeated short acknowledgements
    synthesize in 0ms without a network roundtrip.
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str = "gemini-3.8-flash-lite-tts",
        voice: str = "Kore",
        client: Any = None,
        cache_size: int = 32,
    ) -> None:
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or ""
        self.model = model
        self.voice = resolve_voice_for_engine("gemini", voice)
        self._client = client
        self._cache_size = max(0, cache_size)
        self._cache: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()
        self._cache_lock = threading.Lock()

    def clear_cache(self) -> None:
        """Clear the in-memory TTS WAV cache."""
        with self._cache_lock:
            self._cache.clear()

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise ValueError("กรุณาระบุ GEMINI_API_KEY ก่อนใช้งาน Gemini TTS")
            from google import genai

            self._client = genai.Client(
                api_key=self.api_key,
                http_options={"api_version": "v1beta"},
            )
        return self._client

    def synthesize_wav(
        self,
        text: str,
        voice: str | None = None,
        style: str = "friendly, natural, concise",
    ) -> bytes:
        """Convert text into WAV bytes using Gemini TTS (with LRU cache)."""
        clean = clean_text_for_speech(text)
        if not clean:
            return b""

        selected_voice = resolve_voice_for_engine("gemini", voice or self.voice)
        cache_key = (self.model, selected_voice, clean)

        if self._cache_size > 0:
            with self._cache_lock:
                cached = self._cache.get(cache_key)
                if cached is not None:
                    self._cache.move_to_end(cache_key)
                    return cached

        client = self._get_client()
        interaction = client.interactions.create(
            model=self.model,
            input=[
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": clean,
                            "annotations": [
                                {
                                    "type": "speech_metadata",
                                    "style": style,
                                }
                            ],
                        }
                    ],
                }
            ],
            response_format={"type": "audio"},
            generation_config={
                "speech_config": [
                    {"voice": selected_voice},
                ]
            },
        )
        output_audio = getattr(interaction, "output_audio", None)
        raw_data = getattr(output_audio, "data", None) if output_audio is not None else None
        if not raw_data:
            raise RuntimeError("Gemini TTS did not return audio data")

        if isinstance(raw_data, (bytes, bytearray)):
            decoded_bytes = bytes(raw_data)
        else:
            decoded_bytes = base64.b64decode(raw_data)

        wav_bytes = ensure_wav_bytes(
            decoded_bytes,
            mime_type=getattr(output_audio, "mime_type", None),
            sample_rate=getattr(output_audio, "sample_rate", None),
            channels=getattr(output_audio, "channels", None),
        )
        if not wav_bytes:
            raise RuntimeError("Gemini TTS returned empty audio bytes")

        if self._cache_size > 0:
            with self._cache_lock:
                self._cache[cache_key] = wav_bytes
                self._cache.move_to_end(cache_key)
                while len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
        return wav_bytes


class WindowsSapiTTS:
    """Offline Windows SAPI speech synthesis fallback (lazy-imports ``win32com``)."""

    def speak(self, text: str) -> None:
        clean = clean_text_for_speech(text)
        if not clean:
            return
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            speaker.Speak(clean)
        finally:
            pythoncom.CoUninitialize()


def speak_text(
    text: str,
    *,
    engine: str = "edge_thai",
    api_key: str | None = None,
    voice: str = THAI_GOOGLE_FEMALE_VOICE,
    client: Any = None,
    tts_instance: GeminiTTS | None = None,
    edge_tts_instance: EdgeThaiTTS | None = None,
    gtts_instance: GoogleThaiFemaleTTS | None = None,
    on_error: Callable[[str], None] | None = None,
    on_fallback: Callable[[str], None] | None = None,
) -> str:
    """Speak ``text`` using the requested engine and return the engine actually used.

    Supported engines: ``"edge_thai"``, ``"gtts_thai"``, ``"gemini"``, ``"sapi"``, ``"off"``.
    Fallback chain:
    - ``voice == "th-TH-GoogleFemale"`` or ``engine == "gtts_thai"`` -> ``GoogleThaiFemaleTTS`` -> ``WindowsSapiTTS``
    - ``engine == "gemini"`` -> ``GeminiTTS`` -> fast ``GoogleThaiFemaleTTS`` (when available & not male Edge voice) -> ``EdgeThaiTTS`` -> ``WindowsSapiTTS``
    - ``engine == "edge_thai"`` -> ``EdgeThaiTTS`` -> ``GoogleThaiFemaleTTS`` -> ``WindowsSapiTTS``
    - ``engine == "sapi"`` -> ``WindowsSapiTTS``
    """
    clean = clean_text_for_speech(text)
    if not clean or engine == "off":
        return "off"

    errors: list[str] = []

    if engine == "gemini":
        try:
            tts = tts_instance or GeminiTTS(api_key=api_key, voice=voice, client=client)
            wav_bytes = tts.synthesize_wav(clean, voice=resolve_voice_for_engine("gemini", voice))
            if wav_bytes:
                play_wav_bytes(wav_bytes)
                return "gemini"
        except Exception as exc:
            errors.append(f"gemini: {exc}")
            if on_fallback is not None:
                on_fallback(f"Gemini TTS ไม่พร้อม ({exc}) → สลับใช้เสียงไทยสำรอง")

    # Direct fast path for Google Thai Female voice (skips Edge retrying)
    if engine == "gtts_thai" or (engine in ("edge_thai", "gemini") and voice == THAI_GOOGLE_FEMALE_VOICE):
        try:
            gtts_engine = gtts_instance or GoogleThaiFemaleTTS()
            mp3_bytes = gtts_engine.synthesize_mp3(clean)
            if mp3_bytes:
                play_mp3_bytes(mp3_bytes)
                return "gtts_thai"
        except Exception as exc:
            errors.append(f"gtts_thai: {exc}")

    # On Gemini failure, prefer fast reliable gtts_thai before Edge when gtts_instance is wired
    # (unless an explicit male Edge voice is requested or only edge_tts_instance was injected).
    prefer_gtts_first = (
        engine == "gemini"
        and voice != THAI_GOOGLE_FEMALE_VOICE
        and voice != "th-TH-NiwatNeural"
        and (gtts_instance is not None or edge_tts_instance is None)
    )
    if prefer_gtts_first:
        try:
            gtts_engine = gtts_instance or GoogleThaiFemaleTTS()
            mp3_bytes = gtts_engine.synthesize_mp3(clean)
            if mp3_bytes:
                play_mp3_bytes(mp3_bytes)
                return "gtts_thai"
        except Exception as exc:
            errors.append(f"gtts_thai: {exc}")

    if engine in ("edge_thai", "gemini") and voice != THAI_GOOGLE_FEMALE_VOICE:
        try:
            edge = edge_tts_instance or EdgeThaiTTS(voice=voice)
            mp3_bytes = edge.synthesize_mp3(clean, voice=resolve_voice_for_engine("edge_thai", voice))
            if mp3_bytes:
                play_mp3_bytes(mp3_bytes)
                return "edge_thai"
        except Exception as exc:
            errors.append(f"edge_thai: {exc}")

        if not prefer_gtts_first:
            # Automatic reliable Thai female fallback when Edge returns 1006 / fails
            try:
                gtts_engine = gtts_instance or GoogleThaiFemaleTTS()
                mp3_bytes = gtts_engine.synthesize_mp3(clean)
                if mp3_bytes:
                    play_mp3_bytes(mp3_bytes)
                    return "gtts_thai"
            except Exception as exc:
                errors.append(f"gtts_thai: {exc}")

    # Final fallback (or explicit engine="sapi")
    try:
        WindowsSapiTTS().speak(clean)
        return "sapi"
    except Exception as exc:
        errors.append(f"sapi: {exc}")
        if on_error is not None and errors:
            on_error(" | ".join(errors))
        return "off"
