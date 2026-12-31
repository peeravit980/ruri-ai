"""VoiceController coordinating fast-path routing, VAD listener, STT, Brain/Chat Bridge, and TTS."""

from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable

from voice.audio import VadAudioListener, play_chime, record_once
from voice.brain import VoiceBrain, VoiceTurnResult
from voice.chat_bridge import VoiceChatBridge, VoiceReplyItem, get_voice_chat_bridge
from voice.chat_sender import (
    ChatDispatchResult,
    ChatTargetConfig,
    load_chat_target_config,
    send_command_to_chat,
)
from voice.fast_router import try_fast_route
from voice.stt import FreeGoogleTranscriber, GeminiTranscriber
from voice.tts import EdgeThaiTTS, GeminiTTS, GoogleThaiFemaleTTS, resolve_voice_for_engine, speak_text
from voice.wake import DEFAULT_WAKE_WORDS, is_emergency_stop, match_wake_word


class VoiceController:
    """Orchestrates the low-latency voice interaction loop with Safety-first behavior.

    Supports two brain modes:
    - ``"gemini_direct"``: calls ``VoiceBrain`` (Gemini API) directly.
    - ``"chat_bridge"``: queues commands via ``VoiceChatBridge`` so the connected
      AI Chat (via MCP tools ``voice_get_pending_commands`` / ``voice_reply_and_speak``)
      analyzes the command and sends back a reply to display and speak aloud.

    Supports two STT engines:
    - ``"gemini"``: ``GeminiTranscriber`` (requires ``GEMINI_API_KEY``).
    - ``"google_free"``: ``FreeGoogleTranscriber`` (Thai/English, no API key needed).
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        brain_mode: str = "gemini_direct",
        stt_engine: str = "gemini",
        brain_model: str = "gemini-helium",
        thinking_level: str = "auto",
        fast_router_enabled: bool = True,
        wake_word_enabled: bool = True,
        wake_words: list[str] | None = None,
        active_window_s: float = 12.0,
        silence_timeout_s: float = 0.95,
        tts_engine: str = "gemini",
        tts_voice: str = "Kore",
        dry_run: bool = True,
        device: int | None = None,
        rms_threshold: float = 0.015,
        on_state: Callable[[str], None] | None = None,
        on_log: Callable[[str, str], None] | None = None,
        on_level: Callable[[float], None] | None = None,
        on_safety_change: Callable[[], None] | None = None,
        transcriber: GeminiTranscriber | None = None,
        free_transcriber: FreeGoogleTranscriber | None = None,
        brain: VoiceBrain | None = None,
        speaker: Callable[..., str] | None = None,
        tts_instance: GeminiTTS | None = None,
        edge_tts_instance: EdgeThaiTTS | None = None,
        gtts_instance: GoogleThaiFemaleTTS | None = None,
        chat_bridge: VoiceChatBridge | None = None,
        auto_send_chat_enabled: bool = False,
        chat_target_config: ChatTargetConfig | None = None,
        chat_dispatcher: Callable[[ChatTargetConfig], ChatDispatchResult] | None = None,
        fast_tool_executor: Any = None,
    ) -> None:
        self.api_key = api_key or ""
        self.brain_mode = brain_mode
        self.stt_engine = stt_engine
        self.brain_model = brain_model
        self.thinking_level = thinking_level
        self.fast_router_enabled = fast_router_enabled
        self.wake_word_enabled = wake_word_enabled
        self.wake_words = list(wake_words) if wake_words is not None else list(DEFAULT_WAKE_WORDS)
        self.active_window_s = active_window_s
        self.silence_timeout_s = silence_timeout_s
        self.tts_engine = tts_engine
        self.tts_voice = tts_voice
        self.dry_run = dry_run
        self.device = device
        self.rms_threshold = rms_threshold

        self.on_state = on_state
        self.on_log = on_log
        self.on_level = on_level
        self.on_safety_change = on_safety_change

        self._transcriber = transcriber or GeminiTranscriber(api_key=self.api_key or None)
        self._free_transcriber = free_transcriber or FreeGoogleTranscriber(language="th-TH")
        self._brain = brain or VoiceBrain(
            api_key=self.api_key or None,
            model=self.brain_model,
            thinking_level=self.thinking_level,
            dry_run=self.dry_run,
        )
        self._tts = tts_instance or GeminiTTS(
            api_key=self.api_key or None,
            voice=resolve_voice_for_engine("gemini", self.tts_voice),
        )
        self._edge_tts = edge_tts_instance or EdgeThaiTTS(
            voice=resolve_voice_for_engine("edge_thai", self.tts_voice),
        )
        self._gtts = gtts_instance or GoogleThaiFemaleTTS()
        self._speaker = speaker or speak_text
        self._chat_bridge = chat_bridge or get_voice_chat_bridge()
        self.auto_send_chat_enabled = auto_send_chat_enabled
        self.chat_target_config = chat_target_config or load_chat_target_config()
        self._chat_dispatcher = chat_dispatcher or (lambda cfg: send_command_to_chat(cfg, dry_run=False))
        self._fast_tool_executor = fast_tool_executor

        self._listener: VadAudioListener | None = None
        # Bounded queue prevents stale audio backlog from piling up latency
        self._utterance_queue: queue.Queue[bytes | None] = queue.Queue(maxsize=3)
        self._worker_thread: threading.Thread | None = None
        self._active_until: float = 0.0
        self._running = False
        self._lock = threading.Lock()
        self._speak_lock = threading.Lock()
        self.post_tts_cooldown_s: float = 0.25

    @property
    def is_listening(self) -> bool:
        return self._running

    def update_config(
        self,
        *,
        api_key: str | None = None,
        brain_mode: str | None = None,
        stt_engine: str | None = None,
        brain_model: str | None = None,
        thinking_level: str | None = None,
        fast_router_enabled: bool | None = None,
        wake_word_enabled: bool | None = None,
        wake_words: list[str] | None = None,
        silence_timeout_s: float | None = None,
        tts_engine: str | None = None,
        tts_voice: str | None = None,
        dry_run: bool | None = None,
        device: int | None = None,
        auto_send_chat_enabled: bool | None = None,
        chat_target_config: ChatTargetConfig | None = None,
    ) -> None:
        """Update runtime configuration safely without recreating the controller."""
        if api_key is not None and api_key != self.api_key:
            self.api_key = api_key
            self._transcriber.api_key = api_key
            self._brain.api_key = api_key
            self._tts.api_key = api_key
            # Reset cached clients only when API key actually changes
            if getattr(self._transcriber, "_client", None) is not None:
                self._transcriber._client = None
            if getattr(self._brain, "_client", None) is not None:
                self._brain._client = None
            if getattr(self._tts, "_client", None) is not None:
                self._tts._client = None
        if brain_mode is not None:
            self.brain_mode = brain_mode
        if stt_engine is not None:
            self.stt_engine = stt_engine
        if brain_model is not None:
            self.brain_model = brain_model
            self._brain.model = brain_model
        if thinking_level is not None:
            self.thinking_level = thinking_level
            if hasattr(self._brain, "thinking_level"):
                self._brain.thinking_level = thinking_level
        if fast_router_enabled is not None:
            self.fast_router_enabled = fast_router_enabled
        if wake_word_enabled is not None:
            self.wake_word_enabled = wake_word_enabled
        if wake_words is not None:
            self.wake_words = [w.strip() for w in wake_words if w.strip()]
        if silence_timeout_s is not None:
            self.silence_timeout_s = max(0.3, float(silence_timeout_s))
            if self._listener is not None:
                self._listener.silence_timeout_s = self.silence_timeout_s
        if tts_engine is not None:
            self.tts_engine = tts_engine
        if tts_voice is not None:
            self.tts_voice = tts_voice
            self._tts.voice = resolve_voice_for_engine("gemini", tts_voice)
            self._edge_tts.voice = resolve_voice_for_engine("edge_thai", tts_voice)
        if dry_run is not None:
            self.dry_run = dry_run
            self._brain.dry_run = dry_run
        if device is not None:
            self.device = device
        if auto_send_chat_enabled is not None:
            self.auto_send_chat_enabled = auto_send_chat_enabled
        if chat_target_config is not None:
            self.chat_target_config = chat_target_config

    def reset_conversation(self) -> None:
        self._brain.reset_conversation()
        self._active_until = 0.0
        self._emit_log("System", "ล้างประวัติบทสนทนาแล้ว")

    def _emit_state(self, text: str) -> None:
        if self.on_state is not None:
            self.on_state(text)

    def _emit_log(self, role: str, text: str) -> None:
        if self.on_log is not None:
            self.on_log(role, text)

    def _emit_safety_change(self) -> None:
        if self.on_safety_change is not None:
            self.on_safety_change()

    def _speak_safe(self, text: str) -> float:
        """Speak ``text`` serially while pausing the mic listener; returns elapsed TTS ms."""
        if not text or self.tts_engine == "off":
            return 0.0
        with self._speak_lock:
            listener = self._listener
            if listener is not None and listener.is_running:
                listener.pause()
            t0 = time.perf_counter()
            try:
                self._emit_state("กำลังพูด...")
                self._speaker(
                    text,
                    engine=self.tts_engine,
                    api_key=self.api_key or None,
                    voice=self.tts_voice,
                    tts_instance=self._tts,
                    edge_tts_instance=self._edge_tts,
                    gtts_instance=self._gtts,
                    on_error=lambda msg: self._emit_log("Error", f"พูดออกเสียงไม่สำเร็จ: {msg}"),
                    on_fallback=lambda msg: self._emit_log("System", msg),
                )
            except Exception as exc:
                self._emit_log("Error", f"พูดออกเสียงไม่สำเร็จ: {exc}")
            finally:
                if listener is not None and listener.is_running:
                    if self.post_tts_cooldown_s > 0:
                        time.sleep(self.post_tts_cooldown_s)
                    listener.resume()
            return (time.perf_counter() - t0) * 1000.0

    def _default_idle_state(self) -> str:
        if not self._running:
            return "ปิดไมค์"
        if self.wake_word_enabled and time.monotonic() >= self._active_until:
            return "รอคำปลุก..."
        return "กำลังฟังคำสั่ง..."

    def start_listening(self) -> None:
        """Start continuous VAD microphone listening and processing worker."""
        with self._lock:
            if self._running:
                return
            self._running = True

        # Drain stale queue items
        while not self._utterance_queue.empty():
            try:
                self._utterance_queue.get_nowait()
            except queue.Empty:
                break

        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()

        self._listener = VadAudioListener(
            on_utterance=self._on_utterance,
            on_level=self.on_level,
            on_error=lambda exc: self._emit_log("Error", f"ไมโครโฟนผิดพลาด: {exc}"),
            device=self.device,
            rms_threshold=self.rms_threshold,
            silence_timeout_s=self.silence_timeout_s,
        )
        try:
            self._listener.start()
        except Exception:
            self.stop_listening()
            raise

        self._emit_state(self._default_idle_state())
        mode_desc = "เชื่อมแชต AI" if self.brain_mode == "chat_bridge" else "Gemini โดยตรง"
        self._emit_log(
            "System",
            f"เริ่มฟังเสียงต่อเนื่องแล้ว [{mode_desc} | STT: {self.stt_engine}]"
            + (" (โหมดคำปลุกเปิดอยู่)" if self.wake_word_enabled else " (รับทุกคำสั่งทันที)"),
        )

    def stop_listening(self) -> None:
        """Stop continuous listening and exit worker thread cleanly."""
        with self._lock:
            was_running = self._running
            self._running = False
            listener = self._listener
            self._listener = None

        if listener is not None:
            listener.stop()
        if was_running:
            try:
                self._utterance_queue.put_nowait(None)
            except queue.Full:
                try:
                    self._utterance_queue.get_nowait()
                    self._utterance_queue.put_nowait(None)
                except (queue.Empty, queue.Full):
                    pass
            self._emit_log("System", "หยุดฟังเสียงแล้ว")
        if self.on_level is not None:
            self.on_level(0.0)
        self._emit_state("ปิดไมค์")

    def listen_once(self, duration_s: float = 4.0) -> None:
        """Capture a single Push-to-Talk utterance in a background thread."""

        def _ptt_worker() -> None:
            listener = self._listener
            if listener is not None and listener.is_running:
                listener.pause()
            try:
                self._emit_state(f"กำลังอัดเสียง ({duration_s:.0f} วิ)...")
                wav_bytes = record_once(duration_s=duration_s, device=self.device)
                self.process_wav_utterance(wav_bytes, bypass_wake_word=True)
            except Exception as exc:
                self._emit_log("Error", f"อัดเสียงไม่สำเร็จ: {exc}")
            finally:
                if listener is not None and listener.is_running:
                    listener.resume()
                self._emit_state(self._default_idle_state())

        threading.Thread(target=_ptt_worker, daemon=True).start()

    def _on_utterance(self, wav_bytes: bytes) -> None:
        if not self._running:
            return
        try:
            self._utterance_queue.put_nowait(wav_bytes)
        except queue.Full:
            # Drop oldest stale utterance so newest command runs without backlog lag
            try:
                self._utterance_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._utterance_queue.put_nowait(wav_bytes)
            except queue.Full:
                pass

    def _worker_loop(self) -> None:
        while self._running:
            try:
                item = self._utterance_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            try:
                self.process_wav_utterance(item, bypass_wake_word=False)
            except Exception as exc:
                self._emit_log("Error", f"ประมวลผลเสียงไม่สำเร็จ: {exc}")
            finally:
                self._emit_state(self._default_idle_state())

    def process_wav_utterance(
        self,
        wav_bytes: bytes,
        *,
        bypass_wake_word: bool = False,
    ) -> VoiceTurnResult | None:
        """Transcribe a WAV clip and run wake/safety/fast-route/brain-or-bridge/TTS handling."""
        if not wav_bytes:
            return None

        self._emit_state("กำลังถอดเสียง...")
        t_stt = time.perf_counter()
        if self.stt_engine == "google_free":
            transcript = self._free_transcriber.transcribe_wav(wav_bytes).strip()
        else:
            transcript = self._transcriber.transcribe_wav(wav_bytes).strip()
        stt_ms = (time.perf_counter() - t_stt) * 1000.0
        if not transcript:
            return None

        return self.process_transcript(
            transcript,
            bypass_wake_word=bypass_wake_word,
            stt_ms=stt_ms,
            wav_bytes=wav_bytes,
        )

    def process_transcript(
        self,
        transcript: str,
        *,
        bypass_wake_word: bool = False,
        stt_ms: float | None = None,
        wav_bytes: bytes | None = None,
    ) -> VoiceTurnResult | None:
        """Process a transcribed utterance through Safety, Wake Word, Fast-Route, Brain/Bridge, and TTS."""
        text = (transcript or "").strip()
        if not text:
            return None

        # 1. Emergency stop ALWAYS takes priority over wake word and AI
        if is_emergency_stop(text):
            from safety import get_safety_controller

            get_safety_controller().guard.trigger("voice-emergency-stop")
            play_chime("lock")
            self._emit_log("Safety", f"ตรวจพบคำสั่งหยุดฉุกเฉิน: {text}")
            self._emit_safety_change()
            self._speak_safe("ล็อกระบบฉุกเฉินแล้วครับ")
            self._active_until = 0.0
            return VoiceTurnResult(
                user_text=text,
                reply_text="ล็อกระบบฉุกเฉินแล้วครับ",
                blocked_by_safety=True,
                route="emergency_stop",
            )

        command_text = text
        now = time.monotonic()
        in_active_window = now < self._active_until

        # 2. Wake word gate (unless bypassed or inside active conversation window)
        if self.wake_word_enabled and not bypass_wake_word and not in_active_window:
            match = match_wake_word(text, self.wake_words)
            if not match.matched:
                self._emit_log("Ambient", f"(ข้ามเสียงรอบข้าง) {text}")
                return None
            if not match.command_text:
                self._active_until = time.monotonic() + self.active_window_s
                play_chime("wake")
                self._emit_log("คุณ", text)
                self._emit_log("AI", "ครับ ฟังอยู่ครับ")
                self._speak_safe("ครับ ฟังอยู่ครับ")
                return VoiceTurnResult(user_text=text, reply_text="ครับ ฟังอยู่ครับ", route="wake_ack")
            command_text = match.command_text
            play_chime("wake")

        return self.handle_text_command(command_text, stt_ms=stt_ms, wav_bytes=wav_bytes)

    def handle_text_command(
        self,
        text: str,
        *,
        stt_ms: float | None = None,
        wav_bytes: bytes | None = None,
    ) -> VoiceTurnResult:
        """Execute a direct command (Emergency Stop -> Fast-Route -> Chat Bridge or Gemini Brain)."""
        clean = (text or "").strip()
        if not clean:
            return VoiceTurnResult(user_text="", reply_text="")

        # 1. Always check emergency stop for direct text commands too
        if is_emergency_stop(clean):
            from safety import get_safety_controller

            get_safety_controller().guard.trigger("voice-emergency-stop")
            play_chime("lock")
            self._emit_log("Safety", f"ล็อกฉุกเฉินจากคำสั่ง: {clean}")
            self._emit_safety_change()
            self._speak_safe("ล็อกระบบฉุกเฉินแล้วครับ")
            return VoiceTurnResult(
                user_text=clean,
                reply_text="ล็อกระบบฉุกเฉินแล้วครับ",
                blocked_by_safety=True,
                route="emergency_stop",
            )

        self._emit_log("คุณ", clean)

        result: VoiceTurnResult | None = None
        if self.fast_router_enabled:
            result = try_fast_route(
                clean,
                dry_run=self.dry_run,
                tool_executor=self._fast_tool_executor,
            )

        if result is None and self.brain_mode == "chat_bridge":
            item = self._chat_bridge.submit_command(clean, wav_bytes=wav_bytes)
            self._emit_log(
                "Bridge",
                f"ส่งคำสั่งไปที่แชต AI แล้ว (ID: {item.id[:8]}) — รอคำตอบจากแชต...",
            )
            if self.auto_send_chat_enabled:
                self.dispatch_pending_to_chat()
            self._emit_state("รอคำตอบจากแชต...")
            if stt_ms is not None:
                self._emit_log("Perf", f"STT {stt_ms:.0f}ms | Bridge queued")
            if self._running:
                self._active_until = time.monotonic() + self.active_window_s
            return VoiceTurnResult(
                user_text=clean,
                reply_text="",
                interaction_id=item.id,
                route="chat_bridge",
            )

        if result is None:
            self._emit_state("กำลังคิด...")
            t_brain = time.perf_counter()
            result = self._brain.process_command(clean)
            if not result.decision_ms:
                result.decision_ms = round((time.perf_counter() - t_brain) * 1000.0, 2)

        for tc in result.tool_calls:
            tag = "Safety" if tc.get("blocked") else "Tool"
            self._emit_log(tag, f"{tc.get('name')}({tc.get('args', {})})")
        if result.tool_calls:
            self._emit_safety_change()

        tts_ms = 0.0
        if result.reply_text:
            self._emit_log("AI", result.reply_text)
            tts_ms = self._speak_safe(result.reply_text)

        # Log concise performance breakdown
        perf_parts: list[str] = []
        if stt_ms is not None:
            perf_parts.append(f"STT {stt_ms:.0f}ms")
        route_label = "Fast-Route (0-Token)" if result.route == "fast_local" else "Brain"
        perf_parts.append(f"{route_label} {result.decision_ms:.0f}ms")
        if self.tts_engine != "off":
            perf_parts.append(f"TTS {tts_ms:.0f}ms")
        self._emit_log("Perf", " | ".join(perf_parts))

        if self._running:
            self._active_until = time.monotonic() + self.active_window_s
        self._emit_state(self._default_idle_state())
        return result

    def dispatch_pending_to_chat(self) -> ChatDispatchResult:
        """Dispatch the configured command (default: ``voice_get_pending_commands``) to AI Brain Chat."""
        cfg = self.chat_target_config
        res = self._chat_dispatcher(cfg)
        if res.ok:
            self._emit_log(
                "Bridge",
                f"ส่ง '{cfg.command_text}' ไปยังแชต สมองAI แล้ว ({res.target_window or 'target'} @ {res.x},{res.y})",
            )
        else:
            tag = "Safety" if res.blocked_by_safety else "Error"
            self._emit_log(tag, f"ส่งไปแชตไม่สำเร็จ: {res.message}")
        return res

    def poll_chat_replies(self) -> list[VoiceReplyItem]:
        """Consume any replies posted by the AI Chat, display them, and speak aloud."""
        replies = self._chat_bridge.pop_unconsumed_replies()
        if not replies:
            return []
        for reply in replies:
            self._emit_log("AI", f"(จากแชต) {reply.text}")
            if reply.speak:
                self._speak_safe(reply.text)
        self._emit_state(self._default_idle_state())
        return replies
