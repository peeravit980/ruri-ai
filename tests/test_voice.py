"""Unit and integration tests for the modular lazy-loaded voice package."""

from __future__ import annotations

import base64
import io
import subprocess
import sys
import wave
from types import SimpleNamespace

from safety import SafetyBlockedError, get_safety_controller
from voice import (
    ChatDispatchResult,
    ChatTargetConfig,
    DEFAULT_CHAT_COMMAND,
    VoiceChatBridge,
    is_emergency_stop,
    match_wake_word,
    send_command_to_chat,
    try_fast_route,
)
from voice.audio import ensure_wav_bytes, pcm16_to_wav_bytes
from voice.brain import VoiceBrain, resolve_thinking_level
from voice.chat_sender import (
    extract_chat_input_point_from_tree,
    find_chat_window,
    load_chat_target_config,
    save_chat_target_config,
)
from voice.controller import VoiceController
from voice.stt import GeminiTranscriber
from voice.tts import (
    EdgeThaiTTS,
    GeminiTTS,
    GoogleThaiFemaleTTS,
    clean_text_for_speech,
    resolve_voice_for_engine,
    speak_text,
)


def _make_fake_interaction(
    *,
    interaction_id: str = "int-1",
    output_text: str | None = "",
    output_audio_b64: str | None = None,
    steps: list | None = None,
):
    audio_obj = SimpleNamespace(data=output_audio_b64, mime_type="audio/wav") if output_audio_b64 else None
    return SimpleNamespace(
        id=interaction_id,
        output_text=output_text,
        output_audio=audio_obj,
        steps=steps or [],
    )


def test_match_wake_word_thai_and_english() -> None:
    # Thai wake word only
    r1 = match_wake_word("เอไอ")
    assert r1.matched is True
    assert r1.wake_word == "เอไอ"
    assert r1.command_text == ""

    # Thai wake word + command (no space)
    r2 = match_wake_word("สวัสดีเอไอ ดูหน้าต่างที่เปิดอยู่ให้หน่อย")
    assert r2.matched is True
    assert r2.wake_word == "สวัสดีเอไอ"
    assert r2.command_text == "ดูหน้าต่างที่เปิดอยู่ให้หน่อย"

    # English wake word with punctuation
    r3 = match_wake_word("Hey AI, list open windows!")
    assert r3.matched is True
    assert r3.wake_word == "hey ai"
    assert r3.command_text == "list open windows"

    # Non-matching ambient speech (and avoid matching "aim" for "ai")
    assert match_wake_word("วันนี้ฝนตกหนักมาก").matched is False
    assert match_wake_word("aim high today").matched is False


def test_is_emergency_stop_phrases() -> None:
    assert is_emergency_stop("หยุดฉุกเฉิน") is True
    assert is_emergency_stop("ช่วยล็อกระบบเดี๋ยวนี้") is True
    assert is_emergency_stop("please do emergency stop now") is True
    assert is_emergency_stop("Kill Switch") is True
    assert is_emergency_stop("สวัสดีเอไอ จับภาพหน้าจอ") is False


def test_pcm16_to_wav_bytes_valid_header() -> None:
    pcm = (b"\x00\x00" * 1600)  # 0.1s @ 16 kHz mono
    wav_bytes = pcm16_to_wav_bytes(pcm, sample_rate=16000, channels=1)
    assert wav_bytes[:4] == b"RIFF"
    assert wav_bytes[8:12] == b"WAVE"
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 16000
        assert wf.getnframes() == 1600


def test_gemini_transcriber_with_mock_client() -> None:
    captured_calls: list[dict] = []

    class MockClient:
        class interactions:
            @staticmethod
            def create(**kwargs):
                captured_calls.append(kwargs)
                return _make_fake_interaction(output_text="เอไอ ดูหน้าจอหน่อย")

    transcriber = GeminiTranscriber(api_key="test-key", client=MockClient())
    wav = pcm16_to_wav_bytes(b"\x01\x00" * 100)
    text = transcriber.transcribe_wav(wav)

    assert text == "เอไอ ดูหน้าจอหน่อย"
    assert len(captured_calls) == 1
    assert captured_calls[0]["model"] == "gemini-transcribe-1"
    assert captured_calls[0]["input"][0]["mime_type"] == "audio/wav"
    assert captured_calls[0]["generation_config"]["transcription_config"]["mode"] == "smart"


def test_gemini_tts_with_mock_client() -> None:
    raw_wav = pcm16_to_wav_bytes(b"\x00\x00" * 50)
    b64_wav = base64.b64encode(raw_wav).decode("ascii")
    captured_calls: list[dict] = []

    class MockClient:
        class interactions:
            @staticmethod
            def create(**kwargs):
                captured_calls.append(kwargs)
                return _make_fake_interaction(output_audio_b64=b64_wav)

    tts = GeminiTTS(api_key="test-key", voice="Kore", client=MockClient())
    out = tts.synthesize_wav("สวัสดีครับ")

    assert out == raw_wav
    assert len(captured_calls) == 1
    assert captured_calls[0]["model"] == "gemini-3.8-flash-lite-tts"
    assert captured_calls[0]["response_format"] == {"type": "audio"}
    assert captured_calls[0]["generation_config"]["speech_config"] == [{"voice": "Kore"}]


def test_voice_brain_function_calling_loop_and_safety_block() -> None:
    calls: list[dict] = []
    responses = [
        _make_fake_interaction(
            interaction_id="int-turn1",
            steps=[
                SimpleNamespace(
                    type="function_call",
                    id="call-1",
                    name="arms_click",
                    arguments={"x": 100, "y": 200},
                )
            ],
        ),
        _make_fake_interaction(
            interaction_id="int-turn2",
            output_text="ขออภัยครับ คำสั่งคลิกถูกบล็อกโดยระบบความปลอดภัย",
            steps=[],
        ),
    ]

    class MockClient:
        class interactions:
            @staticmethod
            def create(**kwargs):
                calls.append(kwargs)
                return responses[len(calls) - 1]

    def fake_executor(name: str, args: dict, *, dry_run: bool):
        assert name == "arms_click"
        assert args == {"x": 100, "y": 200}
        assert dry_run is True
        return {"blocked": True, "reason": "Kill switch locked"}, True

    brain = VoiceBrain(api_key="test-key", dry_run=True, client=MockClient(), tool_executor=fake_executor)
    result = brain.process_command("คลิกที่ 100 200")

    assert result.blocked_by_safety is True
    assert result.interaction_id == "int-turn2"
    assert brain.previous_interaction_id == "int-turn2"
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0]["name"] == "arms_click"
    assert "บล็อก" in result.reply_text
    assert calls[1]["previous_interaction_id"] == "int-turn1"
    assert calls[1]["input"][0]["type"] == "function_result"
    assert calls[1]["input"][0]["call_id"] == "call-1"


def test_voice_controller_wake_filter_emergency_stop_and_text() -> None:
    safety = get_safety_controller()
    safety.guard.unlock()
    spoken: list[str] = []
    logs: list[tuple[str, str]] = []

    class FakeBrain:
        def __init__(self) -> None:
            self.api_key = "k"
            self.model = "gemini-helium"
            self.dry_run = True
            self.received: list[str] = []

        def reset_conversation(self) -> None:
            pass

        def process_command(self, text: str):
            self.received.append(text)
            from voice.brain import VoiceTurnResult

            return VoiceTurnResult(user_text=text, reply_text=f"รับทราบ: {text}")

    fake_brain = FakeBrain()
    ctrl = VoiceController(
        api_key="k",
        wake_word_enabled=True,
        tts_engine="gemini",
        brain=fake_brain,  # type: ignore[arg-type]
        speaker=lambda text, **kw: spoken.append(text) or "gemini",
        on_log=lambda r, m: logs.append((r, m)),
    )

    try:
        # 1. Ambient speech without wake word is ignored
        assert ctrl.process_transcript("เสียงทีวีดังมากวันนี้") is None
        assert fake_brain.received == []
        assert spoken == []

        # 2. Wake word alone activates active window and responds
        wake_res = ctrl.process_transcript("เอไอ")
        assert wake_res is not None
        assert spoken[-1] == "ครับ ฟังอยู่ครับ"
        assert fake_brain.received == []

        # 3. Follow-up inside active window skips wake word requirement
        cmd_res = ctrl.process_transcript("ดูหน้าต่างที่เปิดอยู่")
        assert cmd_res is not None
        assert fake_brain.received == ["ดูหน้าต่างที่เปิดอยู่"]
        assert spoken[-1] == "รับทราบ: ดูหน้าต่างที่เปิดอยู่"

        # 4. Emergency stop locks safety guard immediately
        stop_res = ctrl.process_transcript("หยุดฉุกเฉิน")
        assert stop_res is not None
        assert stop_res.blocked_by_safety is True
        assert safety.guard.status()["locked"] is True
        assert spoken[-1] == "ล็อกระบบฉุกเฉินแล้วครับ"
    finally:
        safety.guard.unlock()


def test_lazy_imports_on_startup() -> None:
    """Importing app.main or voice must NOT eagerly import heavy voice libs."""
    code = (
        "import sys; "
        "import app.main; "
        "import voice; "
        "assert 'sounddevice' not in sys.modules, 'sounddevice eagerly imported'; "
        "assert 'google.genai' not in sys.modules, 'google.genai eagerly imported'; "
        "assert 'speech_recognition' not in sys.modules, 'speech_recognition eagerly imported'; "
        "assert 'edge_tts' not in sys.modules, 'edge_tts eagerly imported'; "
        "assert 'miniaudio' not in sys.modules, 'miniaudio eagerly imported'; "
        "assert 'gtts' not in sys.modules, 'gtts eagerly imported'; "
        "print('OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "OK" in proc.stdout


def test_lazy_imports_on_startup() -> None:
    """Importing app.main or voice must NOT eagerly import heavy voice libs."""
    code = (
        "import sys; "
        "import app.main; "
        "import voice; "
        "assert 'sounddevice' not in sys.modules, 'sounddevice eagerly imported'; "
        "assert 'google.genai' not in sys.modules, 'google.genai eagerly imported'; "
        "assert 'speech_recognition' not in sys.modules, 'speech_recognition eagerly imported'; "
        "assert 'edge_tts' not in sys.modules, 'edge_tts eagerly imported'; "
        "assert 'miniaudio' not in sys.modules, 'miniaudio eagerly imported'; "
        "assert 'gtts' not in sys.modules, 'gtts eagerly imported'; "
        "print('OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "OK" in proc.stdout


def test_fast_router_matches_common_commands_and_respects_safety() -> None:
    executed: list[tuple[str, dict, bool]] = []

    def fake_exec(name: str, args: dict, *, dry_run: bool):
        executed.append((name, dict(args), dry_run))
        if name == "eyes_capture_screen":
            return {"width": 1920, "height": 1080}, False
        if name == "eyes_list_windows":
            return {"count": 2, "windows": [{"process": "Notepad.exe"}, {"process": "chrome.exe"}]}, False
        if name == "arms_scroll":
            return {"ok": True}, False
        if name == "keyboard_press_key":
            return {"ok": True}, True  # simulate safety block
        if name == "keyboard_hotkey":
            return {"ok": True}, False
        if name == "keyboard_type_text":
            return {"ok": True}, False
        return {"ok": True}, False

    # Screen capture
    r_cap = try_fast_route("จับภาพหน้าจอหน่อยครับ", dry_run=True, tool_executor=fake_exec)
    assert r_cap is not None
    assert r_cap.route == "fast_local"
    assert "1920" in r_cap.reply_text

    # List windows
    r_win = try_fast_route("มีหน้าต่างอะไรบ้าง", dry_run=True, tool_executor=fake_exec)
    assert r_win is not None
    assert "2 หน้าต่าง" in r_win.reply_text
    assert "Notepad.exe" in r_win.reply_text

    # Scroll with count
    r_scr = try_fast_route("เลื่อนลง 5", dry_run=True, tool_executor=fake_exec)
    assert r_scr is not None
    assert executed[-1] == ("arms_scroll", {"dy": -5, "dx": 0}, True)

    # Press key blocked by safety
    r_key = try_fast_route("กด enter", dry_run=False, tool_executor=fake_exec)
    assert r_key is not None
    assert r_key.blocked_by_safety is True
    assert "บล็อก" in r_key.reply_text

    # Hotkey
    r_hk = try_fast_route("คัดลอก", dry_run=True, tool_executor=fake_exec)
    assert r_hk is not None
    assert executed[-1] == ("keyboard_hotkey", {"keys": ["ctrl", "c"]}, True)

    # Type text hides raw text in log args
    r_type = try_fast_route("พิมพ์ว่า ความลับ123", dry_run=True, tool_executor=fake_exec)
    assert r_type is not None
    assert "text" not in r_type.tool_calls[0]["args"]
    assert r_type.tool_calls[0]["args"]["text_length"] == len("ความลับ123")

    # Complex / conversational prompt falls through to Gemini
    assert try_fast_route("ช่วยวิเคราะห์หน้าต่างที่เปิดอยู่แล้วสรุปให้ฟังหน่อย", tool_executor=fake_exec) is None


def test_resolve_thinking_level_and_parallel_tools() -> None:
    assert resolve_thinking_level("gemini-3.5-flash-lite", "auto") == "minimal"
    assert resolve_thinking_level("gemini-helium", "auto") == "low"
    assert resolve_thinking_level("gemini-4-neon", "auto") == "low"
    assert resolve_thinking_level("gemini-4-neon", "minimal") == "low"
    assert resolve_thinking_level("gemini-helium", "medium") == "medium"

    calls: list[dict] = []
    responses = [
        _make_fake_interaction(
            interaction_id="p-1",
            steps=[
                SimpleNamespace(type="function_call", id="c1", name="eyes_list_drives", arguments={}),
                SimpleNamespace(type="function_call", id="c2", name="arms_get_cursor", arguments={}),
            ],
        ),
        _make_fake_interaction(
            interaction_id="p-2",
            output_text="ตรวจสอบเสร็จแล้วครับ",
            steps=[],
        ),
    ]

    class MockClient:
        class interactions:
            @staticmethod
            def create(**kwargs):
                calls.append(kwargs)
                return responses[len(calls) - 1]

    def fake_exec(name: str, args: dict, *, dry_run: bool):
        return {"tool": name, "ok": True}, False

    brain = VoiceBrain(
        api_key="k",
        model="gemini-helium",
        thinking_level="auto",
        client=MockClient(),
        tool_executor=fake_exec,
    )
    res = brain.process_command("เช็กไดรฟ์กับตำแหน่งเมาส์พร้อมกัน")
    assert res.route == "gemini"
    assert res.decision_ms >= 0.0
    assert calls[0]["generation_config"] == {"thinking_level": "low"}
    assert [tc["name"] for tc in res.tool_calls] == ["eyes_list_drives", "arms_get_cursor"]
    assert [item["call_id"] for item in calls[1]["input"]] == ["c1", "c2"]


def test_tts_lru_cache_and_cleanup() -> None:
    assert clean_text_for_speech("  **สวัสดี** `ครับ` #1  ") == "สวัสดี ครับ 1"

    raw_wav = pcm16_to_wav_bytes(b"\x00\x00" * 40)
    b64_wav = base64.b64encode(raw_wav).decode("ascii")
    api_calls = 0

    class MockClient:
        class interactions:
            @staticmethod
            def create(**kwargs):
                nonlocal api_calls
                api_calls += 1
                return _make_fake_interaction(output_audio_b64=b64_wav)

    tts = GeminiTTS(api_key="k", voice="Kore", client=MockClient(), cache_size=8)
    wav1 = tts.synthesize_wav("**ครับ** ฟังอยู่ครับ")
    wav2 = tts.synthesize_wav("ครับ ฟังอยู่ครับ")
    assert wav1 == raw_wav
    assert wav2 == raw_wav
    assert api_calls == 1  # Second call hit LRU cache!


def test_controller_uses_fast_path_before_brain() -> None:
    brain_calls: list[str] = []
    perf_logs: list[str] = []

    class FakeBrain:
        api_key = "k"
        model = "gemini-helium"
        thinking_level = "auto"
        dry_run = True

        def reset_conversation(self) -> None:
            pass

        def process_command(self, text: str):
            brain_calls.append(text)
            from voice.brain import VoiceTurnResult

            return VoiceTurnResult(user_text=text, reply_text="ตอบจาก Gemini")

    def fake_exec(name: str, args: dict, *, dry_run: bool):
        return {"width": 1280, "height": 720}, False

    ctrl = VoiceController(
        api_key="k",
        fast_router_enabled=True,
        tts_engine="off",
        brain=FakeBrain(),  # type: ignore[arg-type]
        fast_tool_executor=fake_exec,
        on_log=lambda role, msg: perf_logs.append(msg) if role == "Perf" else None,
    )

    r_fast = ctrl.handle_text_command("แคปจอ")
    assert r_fast.route == "fast_local"
    assert brain_calls == []
    assert any("Fast-Route" in p for p in perf_logs)

    r_llm = ctrl.handle_text_command("ช่วยแนะนำวิธีจัดระเบียบหน้าต่างบนจอ")
    assert r_llm.route == "gemini"
    assert brain_calls == ["ช่วยแนะนำวิธีจัดระเบียบหน้าต่างบนจอ"]
    assert any("Brain" in p for p in perf_logs)


def test_voice_chat_bridge_roundtrip(tmp_path) -> None:
    bridge = VoiceChatBridge(bridge_dir=tmp_path / "bridge")
    wav = pcm16_to_wav_bytes(b"\x01\x00" * 40)

    cmd = bridge.submit_command("ช่วยวิเคราะห์หน้าจอให้หน่อย", wav_bytes=wav)
    assert cmd.status == "pending"
    assert cmd.audio_path is not None

    pending = bridge.get_pending_commands()
    assert len(pending) == 1
    assert pending[0].id == cmd.id
    assert pending[0].text == "ช่วยวิเคราะห์หน้าจอให้หน่อย"

    st = bridge.status()
    assert st["pending_count"] == 1
    assert st["unconsumed_reply_count"] == 0

    reply = bridge.post_reply("กำลังดูหน้าจอให้นะครับ", command_id=cmd.id, speak=True)
    assert bridge.get_pending_commands() == []
    assert bridge.has_unconsumed_replies() is True

    popped = bridge.pop_unconsumed_replies()
    assert len(popped) == 1
    assert popped[0].id == reply.id
    assert popped[0].text == "กำลังดูหน้าจอให้นะครับ"
    assert bridge.has_unconsumed_replies() is False
    assert bridge.pop_unconsumed_replies() == []


def test_controller_chat_bridge_submit_and_poll_reply(tmp_path) -> None:
    bridge = VoiceChatBridge(bridge_dir=tmp_path / "ctrl_bridge")
    spoken: list[str] = []
    logs: list[tuple[str, str]] = []

    ctrl = VoiceController(
        brain_mode="chat_bridge",
        stt_engine="google_free",
        fast_router_enabled=True,
        tts_engine="sapi",
        chat_bridge=bridge,
        speaker=lambda text, **kw: spoken.append(text) or "sapi",
        on_log=lambda r, m: logs.append((r, m)),
    )

    # Complex command goes to chat_bridge queue instead of Gemini API
    res = ctrl.handle_text_command("ช่วยสรุปงานบนหน้าจอนี้ให้ทีครับ")
    assert res.route == "chat_bridge"
    assert res.interaction_id is not None
    assert any(r == "Bridge" for r, _ in logs)

    pending = bridge.get_pending_commands()
    assert len(pending) == 1
    assert pending[0].text == "ช่วยสรุปงานบนหน้าจอนี้ให้ทีครับ"

    # AI Chat sends reply back via bridge; controller displays & speaks it aloud
    bridge.post_reply("บนหน้าจอตอนนี้เปิดโปรแกรมแชตกับ Notepad อยู่ครับ", command_id=pending[0].id, speak=True)
    replies = ctrl.poll_chat_replies()
    assert len(replies) == 1
    assert spoken == ["บนหน้าจอตอนนี้เปิดโปรแกรมแชตกับ Notepad อยู่ครับ"]
    assert any("(จากแชต)" in m for r, m in logs if r == "AI")


def test_find_chat_window_skips_control_center_and_persists_config(tmp_path) -> None:
    windows = [
        SimpleNamespace(
            hwnd=100,
            title="AI Eyes, Arms & Keyboard — Control Center",
            process_name="pythonw.exe",
            bbox=(0, 0, 1200, 760),
            is_active=True,
        ),
        SimpleNamespace(
            hwnd=200,
            title="Antigravity — Voice Chat",
            process_name="Antigravity.exe",
            bbox=(100, 50, 1100, 850),
            is_active=False,
        ),
    ]
    found = find_chat_window(keyword="Antigravity", windows=windows)
    assert found is not None
    assert found.hwnd == 200

    # Even if preferred_hwnd points to self window, it must be ignored
    found_self = find_chat_window(keyword="AI Eyes", preferred_hwnd=100, windows=windows)
    assert found_self is None

    # Config save/load roundtrip
    cfg_path = tmp_path / "chat_target.json"
    cfg = ChatTargetConfig(
        command_text=DEFAULT_CHAT_COMMAND,
        window_keyword="Antigravity",
        target_hwnd=200,
        target_title="Antigravity — Voice Chat",
        target_x=600,
        target_y=790,
    )
    save_chat_target_config(cfg, path=cfg_path)
    loaded = load_chat_target_config(path=cfg_path)
    assert loaded == cfg


def test_send_command_to_chat_order_and_kill_switch() -> None:
    safety = get_safety_controller()
    safety.guard.unlock()
    events: list[tuple] = []

    class FakeActions:
        def focus(self, hwnd: int) -> None:
            events.append(("focus", hwnd))

        def click(self, x: int, y: int, *, dry_run: bool) -> None:
            events.append(("click", x, y, dry_run))

        def type_text(self, text: str, *, dry_run: bool) -> None:
            events.append(("type_text", text, dry_run))

        def press_key(self, key: str, *, dry_run: bool) -> None:
            events.append(("press_key", key, dry_run))

    windows = [
        SimpleNamespace(
            hwnd=555,
            title="Antigravity",
            process_name="Antigravity.exe",
            bbox=(100, 100, 900, 700),
            is_active=False,
        )
    ]
    cfg = ChatTargetConfig(window_keyword="Antigravity", chat_name="", command_text="voice_get_pending_commands")

    try:
        res = send_command_to_chat(cfg, dry_run=True, actions=FakeActions(), windows=windows)
        assert res.ok is True
        assert res.x == 620
        assert res.y == 590
        assert events == [
            ("focus", 555),
            ("click", 620, 590, True),
            ("type_text", "voice_get_pending_commands", True),
            ("press_key", "enter", True),
        ]

        # When Kill Switch is locked, dispatch must be blocked immediately
        events.clear()
        safety.guard.trigger("test-lock")
        blocked = send_command_to_chat(cfg, dry_run=False, actions=FakeActions(), windows=windows)
        assert blocked.ok is False
        assert blocked.blocked_by_safety is True
        assert events == []
    finally:
        safety.guard.unlock()


def test_controller_auto_dispatches_pending_command_every_round(tmp_path) -> None:
    bridge = VoiceChatBridge(bridge_dir=tmp_path / "auto_bridge")
    dispatched: list[str] = []
    logs: list[tuple[str, str]] = []

    def fake_dispatcher(cfg: ChatTargetConfig) -> ChatDispatchResult:
        dispatched.append(cfg.command_text)
        return ChatDispatchResult(
            ok=True,
            message="ok",
            target_window="Antigravity",
            x=600,
            y=780,
        )

    ctrl = VoiceController(
        brain_mode="chat_bridge",
        stt_engine="google_free",
        fast_router_enabled=True,
        tts_engine="off",
        chat_bridge=bridge,
        auto_send_chat_enabled=True,
        chat_target_config=ChatTargetConfig(command_text="voice_get_pending_commands"),
        chat_dispatcher=fake_dispatcher,
        on_log=lambda r, m: logs.append((r, m)),
    )

    r1 = ctrl.handle_text_command("ช่วยเปิดดูไฟล์รายงานล่าสุดให้หน่อยครับ")
    r2 = ctrl.handle_text_command("สรุปสิ่งที่เห็นบนหน้าจอให้ทีครับ")
    assert r1.route == "chat_bridge"
    assert r2.route == "chat_bridge"
    assert dispatched == ["voice_get_pending_commands", "voice_get_pending_commands"]
    assert len(bridge.get_pending_commands()) == 2
    assert any("สมองAI" in m for r, m in logs if r == "Bridge")


def test_extract_chat_input_point_avoids_select_model_button() -> None:
    win_bbox = (-8, 0, 1006, 1028)
    node = SimpleNamespace(
        control_type="WindowControl",
        name="Project Guidelines And Sa...",
        bbox=win_bbox,
        is_enabled=True,
        is_offscreen=False,
        children=[
            SimpleNamespace(
                control_type="GroupControl",
                name="",
                bbox=(348, 893, 962, 944),
                is_enabled=True,
                is_offscreen=False,
                children=[],
            ),
            SimpleNamespace(
                control_type="ButtonControl",
                name="Add Context",
                bbox=(351, 946, 386, 982),
                is_enabled=True,
                is_offscreen=False,
                children=[],
            ),
            SimpleNamespace(
                control_type="ButtonControl",
                name="Select model, current: Orchestrator Gemini Neon Medium.",
                bbox=(386, 946, 671, 982),
                is_enabled=True,
                is_offscreen=False,
                children=[],
            ),
            SimpleNamespace(
                control_type="ButtonControl",
                name="Record voice memo",
                bbox=(831, 946, 867, 982),
                is_enabled=True,
                is_offscreen=False,
                children=[],
            ),
            SimpleNamespace(
                control_type="ButtonControl",
                name="Start Voice mode",
                bbox=(874, 946, 910, 982),
                is_enabled=True,
                is_offscreen=False,
                children=[],
            ),
        ],
    )

    pt = extract_chat_input_point_from_tree(node, win_bbox)
    assert pt == (655, 918)
    assert 348 <= pt[0] <= 962
    assert 893 <= pt[1] <= 944
    assert pt[1] < 946  # strictly above Select model button

    # Anchor-only fallback (without explicit GroupControl) must still stay above toolbar
    anchor_only = SimpleNamespace(
        control_type="WindowControl",
        name="Antigravity",
        bbox=win_bbox,
        is_enabled=True,
        is_offscreen=False,
        children=[c for c in node.children if c.control_type == "ButtonControl"],
    )
    pt_anchor = extract_chat_input_point_from_tree(anchor_only, win_bbox)
    assert pt_anchor is not None
    assert pt_anchor[1] == 946 - 26

    # Verify send_command_to_chat uses ui_tree point instead of geometric fallback
    safety = get_safety_controller()
    safety.guard.unlock()
    events: list[tuple] = []

    class FakeActions:
        def focus(self, hwnd: int) -> None:
            events.append(("focus", hwnd))

        def click(self, x: int, y: int, *, dry_run: bool) -> None:
            events.append(("click", x, y, dry_run))

        def type_text(self, text: str, *, dry_run: bool) -> None:
            events.append(("type_text", text, dry_run))

        def press_key(self, key: str, *, dry_run: bool) -> None:
            events.append(("press_key", key, dry_run))

    windows = [
        SimpleNamespace(
            hwnd=854114,
            title="Project Guidelines And Sa...",
            process_name="Antigravity.exe",
            bbox=win_bbox,
            is_active=True,
        )
    ]
    res = send_command_to_chat(
        ChatTargetConfig(window_keyword="Antigravity", chat_name=""),
        dry_run=True,
        actions=FakeActions(),
        windows=windows,
        ui_tree=node,
    )
    assert res.ok is True
    assert (res.x, res.y) == (655, 918)
    assert events == [
        ("focus", 854114),
        ("click", 655, 918, True),
        ("type_text", "voice_get_pending_commands", True),
        ("press_key", "enter", True),
    ]


def test_auto_switch_to_named_chat_and_abort_when_missing() -> None:
    safety = get_safety_controller()
    safety.guard.unlock()
    win_bbox = (-8, 0, 1006, 1028)
    windows = [
        SimpleNamespace(
            hwnd=854114,
            title="Project Guidelines And Sa...",
            process_name="Antigravity.exe",
            bbox=win_bbox,
            is_active=True,
        )
    ]

    def _build_tree(active_header: str):
        return SimpleNamespace(
            control_type="WindowControl",
            name="Antigravity",
            bbox=win_bbox,
            is_enabled=True,
            is_offscreen=False,
            children=[
                SimpleNamespace(
                    control_type="ButtonControl",
                    name=active_header,
                    bbox=(332, 13, 629, 49),
                    is_enabled=True,
                    is_offscreen=False,
                    children=[],
                ),
                SimpleNamespace(
                    control_type="HyperlinkControl",
                    name="สมองAI",
                    bbox=(11, 291, 311, 330),
                    is_enabled=True,
                    is_offscreen=False,
                    children=[],
                ),
                SimpleNamespace(
                    control_type="ButtonControl",
                    name="Archive conversation",
                    bbox=(243, 294, 274, 325),
                    is_enabled=True,
                    is_offscreen=False,
                    children=[],
                ),
                SimpleNamespace(
                    control_type="GroupControl",
                    name="",
                    bbox=(348, 893, 962, 944),
                    is_enabled=True,
                    is_offscreen=False,
                    children=[],
                ),
                SimpleNamespace(
                    control_type="ButtonControl",
                    name="Select model, current: Orchestrator Gemini Neon Medium.",
                    bbox=(386, 946, 671, 982),
                    is_enabled=True,
                    is_offscreen=False,
                    children=[],
                ),
            ],
        )

    events: list[tuple] = []

    class FakeActions:
        def focus(self, hwnd: int) -> None:
            events.append(("focus", hwnd))

        def click(self, x: int, y: int, *, dry_run: bool) -> None:
            events.append(("click", x, y, dry_run))

        def type_text(self, text: str, *, dry_run: bool) -> None:
            events.append(("type_text", text, dry_run))

        def press_key(self, key: str, *, dry_run: bool) -> None:
            events.append(("press_key", key, dry_run))

    # Case 1: Currently on another chat -> must focus & click safe left side of สมองAI
    other_tree = _build_tree("Conversation: Project Guidelines And Safety Rules")
    res_switch = send_command_to_chat(
        ChatTargetConfig(window_keyword="Antigravity", chat_name="สมองAI"),
        dry_run=True,
        actions=FakeActions(),
        windows=windows,
        ui_tree=other_tree,
    )
    assert res_switch.ok is True
    assert res_switch.switched_chat is True
    assert events == [
        ("focus", 854114),
        ("click", 91, 310, True),  # safe left side of [11..311, 291..330], well left of Archive (243)
        ("click", 655, 918, True),
        ("type_text", "voice_get_pending_commands", True),
        ("press_key", "enter", True),
    ]

    # Case 2: Already on สมองAI -> skip sidebar click
    events.clear()
    same_tree = _build_tree("Conversation: สมองAI")
    res_same = send_command_to_chat(
        ChatTargetConfig(window_keyword="Antigravity", chat_name="สมองAI"),
        dry_run=True,
        actions=FakeActions(),
        windows=windows,
        ui_tree=same_tree,
    )
    assert res_same.ok is True
    assert res_same.switched_chat is False
    assert events == [
        ("focus", 854114),
        ("click", 655, 918, True),
        ("type_text", "voice_get_pending_commands", True),
        ("press_key", "enter", True),
    ]

    # Case 3: Target chat not found -> abort with zero clicks/keystrokes
    events.clear()
    res_missing = send_command_to_chat(
        ChatTargetConfig(window_keyword="Antigravity", chat_name="แชตที่ไม่มีอยู่จริง"),
        dry_run=True,
        actions=FakeActions(),
        windows=windows,
        ui_tree=other_tree,
    )
    assert res_missing.ok is False
    assert "ไม่พบแชต" in res_missing.message
    assert events == []


def test_edge_thai_tts_lru_cache_and_voice_resolution(monkeypatch) -> None:
    assert resolve_voice_for_engine("edge_thai", "Kore") == "th-TH-NiwatNeural"
    assert resolve_voice_for_engine("edge_thai", "th-TH-PremwadeeNeural") == "th-TH-PremwadeeNeural"
    assert resolve_voice_for_engine("gemini", "th-TH-NiwatNeural") == "Kore"
    assert resolve_voice_for_engine("gemini", "Aoede") == "Aoede"

    synth_calls: list[tuple[str, str, str]] = []

    def fake_synth(text: str, voice: str, rate: str) -> bytes:
        synth_calls.append((text, voice, rate))
        return b"FAKE-MP3-DATA"

    edge = EdgeThaiTTS(voice="th-TH-NiwatNeural", synthesizer=fake_synth, cache_size=8)
    b1 = edge.synthesize_mp3("**สวัสดี**ครับ")
    b2 = edge.synthesize_mp3("สวัสดีครับ")
    assert b1 == b"FAKE-MP3-DATA"
    assert b2 == b"FAKE-MP3-DATA"
    assert len(synth_calls) == 1  # second call hit LRU cache

    # When engine="gemini" fails, speak_text falls back to edge_thai
    played: list[bytes] = []
    monkeypatch.setattr("voice.tts.play_mp3_bytes", lambda data: played.append(data))

    class FailingGeminiTTS:
        def synthesize_wav(self, *args, **kwargs):
            raise RuntimeError("no api key")

    used = speak_text(
        "สวัสดีครับ",
        engine="gemini",
        voice="Kore",
        tts_instance=FailingGeminiTTS(),  # type: ignore[arg-type]
        edge_tts_instance=edge,
    )
    assert used == "edge_thai"
    assert played == [b"FAKE-MP3-DATA"]


def test_google_thai_female_tts_and_premwadee_fallback(monkeypatch) -> None:
    calls: list[tuple[str, str]] = []

    def fake_gtts_synth(text: str, lang: str) -> bytes:
        calls.append((text, lang))
        return b"FAKE-GTTS-MP3"

    gtts_engine = GoogleThaiFemaleTTS(synthesizer=fake_gtts_synth, cache_size=8)
    m1 = gtts_engine.synthesize_mp3("**สวัสดีค่ะ**")
    m2 = gtts_engine.synthesize_mp3("สวัสดีค่ะ")
    assert m1 == b"FAKE-GTTS-MP3"
    assert m2 == b"FAKE-GTTS-MP3"
    assert len(calls) == 1  # second call hit LRU cache

    played: list[bytes] = []
    monkeypatch.setattr("voice.tts.play_mp3_bytes", lambda data: played.append(data))

    # 1. Direct route for th-TH-GoogleFemale (skips Edge completely)
    used_direct = speak_text(
        "สวัสดีค่ะ",
        engine="edge_thai",
        voice="th-TH-GoogleFemale",
        gtts_instance=gtts_engine,
    )
    assert used_direct == "gtts_thai"
    assert played[-1] == b"FAKE-GTTS-MP3"

    # 2. Automatic fallback when th-TH-PremwadeeNeural fails (e.g. Microsoft 1006)
    class FailingEdge:
        def synthesize_mp3(self, *args, **kwargs):
            raise RuntimeError("ConnectionClosedBeforeAudio 1006")

    used_fallback = speak_text(
        "ทดสอบเสียงผู้หญิงค่ะ",
        engine="edge_thai",
        voice="th-TH-PremwadeeNeural",
        edge_tts_instance=FailingEdge(),  # type: ignore[arg-type]
        gtts_instance=gtts_engine,
    )
    assert used_fallback == "gtts_thai"
    assert played[-1] == b"FAKE-GTTS-MP3"


def test_ensure_wav_bytes_wraps_raw_l16_pcm() -> None:
    raw_pcm = b"\x00\x00" * 1200  # 50ms @ 24kHz mono int16
    wav = ensure_wav_bytes(raw_pcm, mime_type="audio/l16;rate=24000")
    assert wav[:4] == b"RIFF"
    with wave.open(io.BytesIO(wav), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 24000
        assert wf.getnframes() == 1200

    # Existing RIFF WAV is returned unchanged
    assert ensure_wav_bytes(wav, mime_type="audio/l16;rate=16000") == wav


def test_gemini_tts_wraps_l16_pcm_output() -> None:
    raw_pcm = b"\x01\x00" * 480
    b64_pcm = base64.b64encode(raw_pcm).decode("ascii")

    class MockClient:
        class interactions:
            @staticmethod
            def create(**kwargs):
                return SimpleNamespace(
                    id="tts-1",
                    output_text="",
                    output_audio=SimpleNamespace(data=b64_pcm, mime_type="audio/l16;rate=24000"),
                    steps=[],
                )

    tts = GeminiTTS(api_key="test-key", voice="Kore", client=MockClient())
    out = tts.synthesize_wav("ทดสอบค่ะ")
    assert out[:4] == b"RIFF"
    with wave.open(io.BytesIO(out), "rb") as wf:
        assert wf.getframerate() == 24000
        assert wf.getnframes() == 480


def test_speak_text_gemini_prefers_fast_gtts_fallback_and_reports(monkeypatch) -> None:
    fallback_msgs: list[str] = []
    played: list[bytes] = []
    monkeypatch.setattr("voice.tts.play_mp3_bytes", lambda data: played.append(data))

    class FailingGeminiTTS:
        def synthesize_wav(self, *args, **kwargs):
            raise RuntimeError("403 API key invalid")

    class ExplodingEdge:
        def synthesize_mp3(self, *args, **kwargs):
            raise AssertionError("Should not stall on Edge when gtts_instance is available")

    gtts_engine = GoogleThaiFemaleTTS(synthesizer=lambda t, l: b"FAST-GTTS-MP3", cache_size=4)
    used = speak_text(
        "สวัสดีค่ะ",
        engine="gemini",
        voice="Kore",
        tts_instance=FailingGeminiTTS(),  # type: ignore[arg-type]
        edge_tts_instance=ExplodingEdge(),  # type: ignore[arg-type]
        gtts_instance=gtts_engine,
        on_fallback=fallback_msgs.append,
    )
    assert used == "gtts_thai"
    assert played == [b"FAST-GTTS-MP3"]
    assert len(fallback_msgs) == 1
    assert "403 API key invalid" in fallback_msgs[0]


def test_voice_brain_extracts_reply_from_steps_when_output_text_empty() -> None:
    class MockClient:
        class interactions:
            @staticmethod
            def create(**kwargs):
                return SimpleNamespace(
                    id="b-1",
                    output_text="",
                    output_audio=None,
                    steps=[
                        SimpleNamespace(
                            type="model_output",
                            content=[SimpleNamespace(type="text", text="สวัสดีค่ะ จาก steps")],
                        )
                    ],
                )

    brain = VoiceBrain(api_key="test-key", client=MockClient())
    res = brain.process_command("สวัสดี")
    assert res.reply_text == "สวัสดีค่ะ จาก steps"


def test_fast_router_zero_token_replies_web_and_window_focus() -> None:
    safety = get_safety_controller()
    safety.guard.unlock()
    opened_urls: list[str] = []
    focused_hwnds: list[int] = []
    tool_calls: list[tuple[str, dict, bool]] = []

    def fake_exec(name: str, args: dict, *, dry_run: bool):
        tool_calls.append((name, dict(args), dry_run))
        if name == "safety_status":
            return {"locked": False}, False
        if name == "eyes_list_windows":
            return {
                "count": 2,
                "windows": [
                    {"hwnd": 111, "process": "Notepad.exe", "title": "Untitled - Notepad"},
                    {"hwnd": 222, "process": "chrome.exe", "title": "YouTube - Google Chrome"},
                ],
            }, False
        return {"ok": True}, False

    # Instant greetings, tests, thanks, time, date (0 tool calls)
    r_greet = try_fast_route("สวัสดีครับ", dry_run=True, tool_executor=fake_exec)
    assert r_greet is not None and r_greet.route == "fast_local" and "สวัสดี" in r_greet.reply_text
    r_test = try_fast_route("ทดสอบทดสอบ", dry_run=True, tool_executor=fake_exec)
    assert r_test is not None and r_test.route == "fast_local" and "ทดสอบ" in r_test.reply_text
    r_thanks = try_fast_route("ขอบคุณค่ะ", dry_run=True, tool_executor=fake_exec)
    assert r_thanks is not None and r_thanks.route == "fast_local" and "ยินดี" in r_thanks.reply_text
    r_time = try_fast_route("กี่โมงแล้ว", dry_run=True, tool_executor=fake_exec)
    assert r_time is not None and r_time.route == "fast_local" and "นาฬิกา" in r_time.reply_text
    r_date = try_fast_route("วันนี้วันอะไร", dry_run=True, tool_executor=fake_exec)
    assert r_date is not None and r_date.route == "fast_local" and "พ.ศ." in r_date.reply_text
    assert tool_calls == []

    # System check
    r_sys = try_fast_route("ตรวจสอบระบบ", dry_run=True, tool_executor=fake_exec)
    assert r_sys is not None and r_sys.route == "fast_local"
    assert tool_calls[-1][0] == "safety_status"

    # New hotkeys
    r_close_tab = try_fast_route("ปิดแท็บ", dry_run=True, tool_executor=fake_exec)
    assert r_close_tab is not None and tool_calls[-1] == ("keyboard_hotkey", {"keys": ["ctrl", "w"]}, True)
    r_refresh = try_fast_route("รีเฟรช", dry_run=True, tool_executor=fake_exec)
    assert r_refresh is not None and tool_calls[-1] == ("keyboard_hotkey", {"keys": ["f5"]}, True)

    # Web & search launcher (dry_run vs real)
    r_tt_dry = try_fast_route(
        "เปิด tiktok", dry_run=True, tool_executor=fake_exec, url_opener=opened_urls.append
    )
    assert r_tt_dry is not None and "จำลอง" in r_tt_dry.reply_text and opened_urls == []

    r_tt_real = try_fast_route(
        "เปิด tiktok", dry_run=False, tool_executor=fake_exec, url_opener=opened_urls.append
    )
    assert r_tt_real is not None and opened_urls[-1] == "https://www.tiktok.com"

    r_yt = try_fast_route(
        "เปิดคลิป youtube earring", dry_run=False, tool_executor=fake_exec, url_opener=opened_urls.append
    )
    assert r_yt is not None and "youtube.com/results?search_query=earring" in opened_urls[-1]

    r_gg = try_fast_route(
        "ค้นหา google python", dry_run=False, tool_executor=fake_exec, url_opener=opened_urls.append
    )
    assert r_gg is not None and "google.com/search?q=python" in opened_urls[-1]

    # Kill switch blocks real URL open
    safety.guard.trigger("test-lock")
    try:
        r_blk = try_fast_route(
            "เปิด youtube", dry_run=False, tool_executor=fake_exec, url_opener=opened_urls.append
        )
        assert r_blk is not None and r_blk.blocked_by_safety is True
    finally:
        safety.guard.unlock()

    # Window focus fast-path
    r_foc = try_fast_route(
        "สลับไปที่ chrome",
        dry_run=False,
        tool_executor=fake_exec,
        window_focuser=focused_hwnds.append,
    )
    assert r_foc is not None and r_foc.route == "fast_local"
    assert focused_hwnds == [222]

    # Missing window falls through to AI chat
    assert (
        try_fast_route(
            "สลับไปที่ nonexistent_app_xyz",
            dry_run=False,
            tool_executor=fake_exec,
            window_focuser=focused_hwnds.append,
        )
        is None
    )


def test_chat_bridge_coalesces_duplicate_pending_commands(tmp_path) -> None:
    bridge = VoiceChatBridge(bridge_dir=tmp_path / "dedupe_bridge")
    c1 = bridge.submit_command("เปิดโปรแกรมพิเศษให้หน่อย")
    c2 = bridge.submit_command("  เปิดโปรแกรมพิเศษให้หน่อย  ")
    assert c2.id == c1.id
    assert len(bridge.get_pending_commands()) == 1

    # Different command is appended normally
    c3 = bridge.submit_command("สรุปหน้าจอนี้ให้หน่อย")
    assert c3.id != c1.id
    assert len(bridge.get_pending_commands()) == 2


def test_play_mp3_bytes_resamples_float32_pads_and_uses_high_latency(monkeypatch) -> None:
    import numpy as np
    from voice.audio import play_mp3_bytes

    decode_calls: list[dict] = []
    play_calls: list[dict] = []

    class FakeSampleFormat:
        FLOAT32 = "FLOAT32"

    class FakeMiniaudio:
        SampleFormat = FakeSampleFormat

        @staticmethod
        def decode(data, **kwargs):
            decode_calls.append({"data": data, **kwargs})
            # 100 stereo frames of 0.5 float32
            return SimpleNamespace(
                samples=np.full(200, 0.5, dtype=np.float32),
                nchannels=2,
                sample_rate=44100,
            )

    class FakeSounddevice:
        @staticmethod
        def query_devices(kind=None):
            assert kind == "output"
            return {"default_samplerate": 44100.0, "max_output_channels": 2}

        @staticmethod
        def play(samples, **kwargs):
            play_calls.append({"samples": samples, **kwargs})

    monkeypatch.setitem(sys.modules, "miniaudio", FakeMiniaudio)
    monkeypatch.setitem(sys.modules, "sounddevice", FakeSounddevice)

    play_mp3_bytes(b"FAKE-MP3")

    assert len(decode_calls) == 1
    assert decode_calls[0]["output_format"] == "FLOAT32"
    assert decode_calls[0]["nchannels"] == 2
    assert decode_calls[0]["sample_rate"] == 44100

    assert len(play_calls) == 1
    call = play_calls[0]
    assert call["samplerate"] == 44100
    assert call["blocking"] is True
    assert call["latency"] == "high"
    assert call["blocksize"] == 2048
    padded = call["samples"]
    assert padded.dtype == np.float32
    lead_pad = int(44100 * 0.04)
    tail_pad = int(44100 * 0.08)
    assert padded.shape == (lead_pad + 100 + tail_pad, 2)
    assert float(np.max(np.abs(padded[:lead_pad]))) == 0.0
    assert float(np.max(np.abs(padded[-tail_pad:]))) == 0.0


def test_controller_speak_safe_serializes_and_manages_listener() -> None:
    import threading
    import time

    events: list[str] = []
    active_count = 0
    max_active = 0
    ev_lock = threading.Lock()

    class FakeListener:
        is_running = True

        def pause(self) -> None:
            events.append("pause")

        def resume(self) -> None:
            events.append("resume")

    def fake_speaker(text: str, **kwargs) -> str:
        nonlocal active_count, max_active
        with ev_lock:
            active_count += 1
            max_active = max(max_active, active_count)
            events.append(f"start:{text}")
        time.sleep(0.05)
        with ev_lock:
            events.append(f"end:{text}")
            active_count -= 1
        return "gtts_thai"

    ctrl = VoiceController(tts_engine="gtts_thai", speaker=fake_speaker)
    ctrl._listener = FakeListener()  # type: ignore[assignment]
    ctrl.post_tts_cooldown_s = 0.02

    t1 = threading.Thread(target=ctrl._speak_safe, args=("หนึ่ง",))
    t2 = threading.Thread(target=ctrl._speak_safe, args=("สอง",))
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)

    assert max_active == 1
    assert events.count("pause") == 2
    assert events.count("resume") == 2


def test_ruri_ai_wake_words_identity_and_self_window_skip() -> None:
    w1 = match_wake_word("รูริ เปิดยูทูบ")
    assert w1.matched is True
    assert w1.wake_word == "รูริ"
    assert w1.command_text == "เปิดยูทูบ"

    w2 = match_wake_word("Ruri AI, check status")
    assert w2.matched is True
    assert w2.wake_word == "ruri ai"
    assert w2.command_text == "check status"

    r_id = try_fast_route("เธอชื่ออะไร", dry_run=True)
    assert r_id is not None
    assert r_id.route == "fast_local"
    assert "รูริ" in r_id.reply_text

    windows = [
        SimpleNamespace(
            hwnd=1,
            title="Ruri AI — Desktop Assistant",
            process_name="pythonw.exe",
            bbox=(0, 0, 1000, 700),
            is_active=True,
        ),
        SimpleNamespace(
            hwnd=2,
            title="AI Eyes, Arms & Keyboard — Control Center",
            process_name="pythonw.exe",
            bbox=(0, 0, 1000, 700),
            is_active=False,
        ),
    ]
    assert find_chat_window(keyword="Ruri AI", preferred_hwnd=1, windows=windows) is None
    assert find_chat_window(keyword="AI Eyes", preferred_hwnd=2, windows=windows) is None


def test_build_release_zip_is_clean_and_complete(tmp_path) -> None:
    import importlib.util
    import zipfile
    from pathlib import Path

    project_root = Path(__file__).resolve().parents[1]
    script_path = project_root / "scripts" / "build_release.py"
    spec = importlib.util.spec_from_file_location("build_release", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    out_zip = mod.build_release_zip(project_root, output_zip=tmp_path / "ruri_test.zip", version="1.0.0")
    assert out_zip.is_file()
    with zipfile.ZipFile(out_zip, "r") as zf:
        names = set(zf.namelist())

    for required in (
        "Ruri-AI/Install_Ruri_AI.py",
        "Ruri-AI/Ruri_AI.pyw",
        "Ruri-AI/Install_Ruri_AI.bat",
        "Ruri-AI/Ruri_AI.bat",
        "Ruri-AI/README.md",
        "Ruri-AI/pyproject.toml",
        "Ruri-AI/assets/app_icon.ico",
    ):
        assert required in names, f"Missing {required} in release zip"

    for name in names:
        assert ".voice_bridge" not in name
        assert ".venv" not in name
        assert "__pycache__" not in name
        assert not name.endswith((".pyc", ".pyo"))
