"""Audio capture, VAD continuous listener, WAV helpers, and Windows playback.

Heavy dependencies (``sounddevice``, ``numpy``) are lazily imported only when
microphone APIs are actually called so app startup stays fast and lightweight.
"""

from __future__ import annotations

import io
import os
import re
import sys
import tempfile
import threading
import uuid
import wave
from typing import Any, Callable

_RATE_PARAM_RE = re.compile(r"rate\s*=\s*(\d+)", re.IGNORECASE)
_PLAYBACK_LOCK = threading.Lock()


def _resolve_output_format(sd_module: Any) -> tuple[int, int]:
    """Query default output device native (sample_rate, channels) safely."""
    sample_rate = 44100
    channels = 2
    try:
        dev = sd_module.query_devices(kind="output")
        if isinstance(dev, dict):
            raw_rate = float(dev.get("default_samplerate", 0) or 0)
            if 8000.0 <= raw_rate <= 192000.0:
                sample_rate = int(round(raw_rate))
            max_out = int(dev.get("max_output_channels", 0) or 0)
            channels = 2 if max_out >= 2 else (1 if max_out == 1 else 2)
    except Exception:
        pass
    return sample_rate, channels


def _play_decoded_bytes(audio_bytes: bytes) -> None:
    """Decode & resample audio bytes to native output format and play smoothly.

    Uses ``FLOAT32``, silence padding (40 ms lead / 80 ms tail), high output
    latency, and a process-wide playback lock to prevent Windows MME underruns,
    start crackle, resampling echo, and overlapping audio streams.
    """
    import miniaudio
    import numpy as np
    import sounddevice as sd

    target_rate, target_ch = _resolve_output_format(sd)
    decoded = miniaudio.decode(
        audio_bytes,
        output_format=miniaudio.SampleFormat.FLOAT32,
        nchannels=target_ch,
        sample_rate=target_rate,
    )
    samples = np.asarray(decoded.samples, dtype=np.float32)
    if target_ch > 1:
        samples = samples.reshape(-1, target_ch)

    lead_pad = max(1, int(target_rate * 0.04))
    tail_pad = max(1, int(target_rate * 0.08))
    if target_ch > 1:
        padded = np.concatenate(
            [
                np.zeros((lead_pad, target_ch), dtype=np.float32),
                samples,
                np.zeros((tail_pad, target_ch), dtype=np.float32),
            ],
            axis=0,
        )
    else:
        padded = np.concatenate(
            [
                np.zeros(lead_pad, dtype=np.float32),
                samples,
                np.zeros(tail_pad, dtype=np.float32),
            ]
        )

    with _PLAYBACK_LOCK:
        try:
            sd.play(
                padded,
                samplerate=target_rate,
                blocking=True,
                latency="high",
                blocksize=2048,
            )
        except TypeError:
            sd.play(padded, samplerate=target_rate, blocking=True)
        except Exception:
            sd.play(padded, samplerate=target_rate, blocking=True)

try:
    import winsound
except ImportError:  # pragma: no cover - non-Windows fallback
    winsound = None  # type: ignore[assignment]


def list_input_devices() -> list[dict[str, Any]]:
    """Return available audio input (microphone) devices."""
    import sounddevice as sd

    devices = sd.query_devices()
    results: list[dict[str, Any]] = []
    for idx, dev in enumerate(devices):
        max_in = int(dev.get("max_input_channels", 0))
        if max_in > 0:
            results.append(
                {
                    "index": idx,
                    "name": str(dev.get("name", f"Device {idx}")),
                    "channels": max_in,
                    "default_samplerate": float(dev.get("default_samplerate", 16000.0)),
                }
            )
    return results


def pcm16_to_wav_bytes(
    pcm_bytes: bytes,
    sample_rate: int = 16000,
    channels: int = 1,
) -> bytes:
    """Wrap raw signed 16-bit little-endian PCM bytes in a valid WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)  # int16 = 2 bytes
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def ensure_wav_bytes(
    audio_bytes: bytes,
    *,
    mime_type: str | None = None,
    sample_rate: int | None = None,
    channels: int | None = None,
) -> bytes:
    """Wrap raw L16/PCM audio bytes into a valid WAV container when needed.

    Already-packaged ``RIFF`` WAV bytes or compressed formats (MP3/OGG/FLAC) are
    returned unchanged.
    """
    if not audio_bytes:
        return b""
    if audio_bytes[:4] == b"RIFF":
        return audio_bytes

    mt = (mime_type or "").lower()
    if "l16" in mt or "pcm" in mt:
        rate = int(sample_rate) if sample_rate else 0
        if rate <= 0:
            m = _RATE_PARAM_RE.search(mt)
            rate = int(m.group(1)) if m else 24000
        ch = int(channels) if channels and int(channels) > 0 else 1
        return pcm16_to_wav_bytes(audio_bytes, sample_rate=rate, channels=ch)

    return audio_bytes


def play_wav_bytes(wav_bytes: bytes) -> None:
    """Play WAV (or encoded audio) bytes synchronously via ``miniaudio`` + ``sounddevice``.

    Raises ``ValueError`` / ``RuntimeError`` when audio bytes cannot be decoded
    or played instead of failing silently.
    """
    if not wav_bytes:
        raise ValueError("Audio bytes are empty")

    errors: list[str] = []

    # Primary: decode & resample to native output rate/channels with high-latency FLOAT32 buffer
    try:
        _play_decoded_bytes(wav_bytes)
        return
    except Exception as exc:
        errors.append(f"miniaudio: {exc}")

    # Secondary: stdlib wave + sounddevice (only valid RIFF WAV)
    if wav_bytes[:4] == b"RIFF":
        try:
            import numpy as np
            import sounddevice as sd

            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                channels = wf.getnchannels()
                sample_width = wf.getsampwidth()
                sample_rate = wf.getframerate()
                frames = wf.readframes(wf.getnframes())
            if sample_width == 2:
                samples = np.frombuffer(frames, dtype=np.int16)
                if channels > 1:
                    samples = samples.reshape(-1, channels)
                sd.play(samples, samplerate=sample_rate, blocking=True)
                return
            errors.append(f"wave: unsupported sample width {sample_width}")
        except Exception as exc:
            errors.append(f"wave: {exc}")

        if winsound is not None:
            try:
                winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)
                return
            except Exception as exc:
                errors.append(f"winsound: {exc}")
        raise RuntimeError("WAV playback failed: " + " | ".join(errors))

    raise ValueError("Invalid WAV audio bytes: " + " | ".join(errors))


def play_mp3_bytes(mp3_bytes: bytes) -> None:
    """Play MP3 bytes synchronously via in-memory ``miniaudio`` + ``sounddevice``.

    Falls back to Windows ``winmm`` MCI API if ``miniaudio`` / ``sounddevice``
    are unavailable.
    """
    if not mp3_bytes:
        return

    try:
        _play_decoded_bytes(mp3_bytes)
        return
    except Exception:
        pass

    if sys.platform != "win32":
        return

    import ctypes
    import ctypes.wintypes as wintypes

    winmm = ctypes.windll.winmm
    winmm.mciSendStringW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.UINT,
        wintypes.HANDLE,
    ]
    winmm.mciSendStringW.restype = wintypes.DWORD

    alias = f"voice_tts_{uuid.uuid4().hex[:10]}"
    tmp_path = os.path.join(tempfile.gettempdir(), f"{alias}.mp3")
    with open(tmp_path, "wb") as f:
        f.write(mp3_bytes)

    opened = False
    try:
        err = winmm.mciSendStringW(f'open "{tmp_path}" type mpegvideo alias {alias}', None, 0, None)
        if err != 0:
            raise RuntimeError(f"MCI open failed with code {err}")
        opened = True
        play_err = winmm.mciSendStringW(f"play {alias} wait", None, 0, None)
        if play_err != 0:
            raise RuntimeError(f"MCI play failed with code {play_err}")
    finally:
        if opened:
            try:
                winmm.mciSendStringW(f"close {alias}", None, 0, None)
            except Exception:
                pass
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def play_chime(kind: str = "wake") -> None:
    """Play a short audible feedback chime without raising on audio errors."""
    if winsound is None:
        return
    try:
        if kind == "wake":
            winsound.Beep(880, 120)
        elif kind == "lock":
            winsound.Beep(440, 180)
            winsound.Beep(330, 180)
        else:
            winsound.Beep(520, 120)
    except Exception:
        pass


def record_once(
    duration_s: float = 5.0,
    device: int | None = None,
    sample_rate: int = 16000,
) -> bytes:
    """Record a single audio clip for Push-to-Talk and return WAV bytes."""
    import numpy as np
    import sounddevice as sd

    frames = max(1, int(duration_s * sample_rate))
    recording = sd.rec(
        frames,
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
        device=device,
    )
    sd.wait()
    pcm_bytes = np.asarray(recording, dtype=np.int16).tobytes()
    return pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate, channels=1)


class VadAudioListener:
    """Continuous background microphone listener using RMS-based VAD.

    Automatically segments spoken utterances when RMS crosses ``rms_threshold``
    and closes the utterance after ``silence_timeout_s`` of quiet audio or
    ``max_speech_s`` continuous speech. When ``pause()`` is active (for example
    during TTS playback), incoming frames are dropped to avoid echo loops.
    """

    def __init__(
        self,
        on_utterance: Callable[[bytes], None],
        on_level: Callable[[float], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        *,
        device: int | None = None,
        rms_threshold: float = 0.015,
        silence_timeout_s: float = 0.95,
        min_speech_s: float = 0.25,
        max_speech_s: float = 12.0,
        sample_rate: int = 16000,
        block_ms: int = 30,
    ) -> None:
        self.on_utterance = on_utterance
        self.on_level = on_level
        self.on_error = on_error
        self.device = device
        self.rms_threshold = rms_threshold
        self.silence_timeout_s = silence_timeout_s
        self.min_speech_s = min_speech_s
        self.max_speech_s = max_speech_s
        self.sample_rate = sample_rate
        self.block_ms = max(20, min(100, block_ms))

        self._lock = threading.Lock()
        self._stream: Any = None
        self._running = False
        self._paused = False
        self._in_speech = False
        self._buffer: list[bytes] = []
        self._speech_frames = 0
        self._silence_frames = 0
        self._pre_roll: list[bytes] = []
        self._pre_roll_max = max(1, int(250 / self.block_ms))
        self._noise_floor: float = 0.0

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_paused(self) -> bool:
        return self._paused

    def start(self) -> None:
        """Open the microphone input stream and begin listening."""
        import numpy as np
        import sounddevice as sd

        with self._lock:
            if self._running:
                return
            self._running = True
            self._paused = False
            self._reset_vad_state()

        blocksize = int(self.sample_rate * self.block_ms / 1000)

        def _callback(indata, frames, _time_info, status) -> None:
            if not self._running:
                return
            if status and self.on_error is not None:
                # Non-fatal overflow/underflow notifications are ignored unless serious
                pass
            try:
                with self._lock:
                    if self._paused:
                        self._reset_vad_state()
                        if self.on_level is not None:
                            self.on_level(0.0)
                        return

                arr = np.asarray(indata, dtype=np.int16).reshape(-1)
                pcm_chunk = arr.tobytes()
                norm = arr.astype(np.float32) / 32768.0
                rms = float(np.sqrt(np.mean(norm * norm))) if norm.size else 0.0

                if self.on_level is not None:
                    self.on_level(min(1.0, rms * 10.0))

                utterance_to_emit: bytes | None = None
                with self._lock:
                    if not self._running or self._paused:
                        return
                    utterance_to_emit = self._process_chunk(pcm_chunk, len(arr), rms)

                if utterance_to_emit is not None:
                    wav_bytes = pcm16_to_wav_bytes(
                        utterance_to_emit,
                        sample_rate=self.sample_rate,
                        channels=1,
                    )
                    self.on_utterance(wav_bytes)
            except Exception as exc:
                if self.on_error is not None:
                    self.on_error(exc)

        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                blocksize=blocksize,
                device=self.device,
                channels=1,
                dtype="int16",
                callback=_callback,
            )
            self._stream.start()
        except Exception:
            with self._lock:
                self._running = False
                self._stream = None
            raise

    def stop(self) -> None:
        """Stop and close the microphone input stream."""
        with self._lock:
            self._running = False
            self._paused = False
            stream = self._stream
            self._stream = None
            self._reset_vad_state()
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

    def pause(self) -> None:
        """Temporarily drop incoming frames (e.g., while TTS is speaking)."""
        with self._lock:
            self._paused = True
            self._reset_vad_state()

    def resume(self) -> None:
        """Resume processing incoming microphone frames."""
        with self._lock:
            self._paused = False
            self._reset_vad_state()

    def _reset_vad_state(self) -> None:
        self._in_speech = False
        self._buffer = []
        self._speech_frames = 0
        self._silence_frames = 0
        self._pre_roll = []

    def _process_chunk(self, pcm_chunk: bytes, frame_count: int, rms: float) -> bytes | None:
        effective_threshold = max(self.rms_threshold, self._noise_floor * 2.5)
        is_voiced = rms >= effective_threshold
        min_speech_frames = int(self.min_speech_s * self.sample_rate)
        max_speech_frames = int(self.max_speech_s * self.sample_rate)
        silence_limit_frames = int(self.silence_timeout_s * self.sample_rate)

        if not self._in_speech:
            self._pre_roll.append(pcm_chunk)
            if len(self._pre_roll) > self._pre_roll_max:
                self._pre_roll.pop(0)
            if is_voiced:
                self._in_speech = True
                self._buffer = list(self._pre_roll)
                self._pre_roll = []
                self._speech_frames = frame_count
                self._silence_frames = 0
            else:
                # Track ambient noise floor via EMA during quiet non-speech frames
                self._noise_floor = (0.95 * self._noise_floor) + (0.05 * rms)
            return None

        # Currently capturing speech
        self._buffer.append(pcm_chunk)
        self._speech_frames += frame_count
        if is_voiced:
            self._silence_frames = 0
        else:
            self._silence_frames += frame_count

        if self._speech_frames >= max_speech_frames or self._silence_frames >= silence_limit_frames:
            pcm_all = b"".join(self._buffer)
            speech_len = self._speech_frames
            self._reset_vad_state()
            if speech_len >= min_speech_frames:
                return pcm_all
        return None
