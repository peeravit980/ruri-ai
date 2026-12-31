"""Lazy-loaded Voice Command & Response package for AI Eyes, Arms & Keyboard."""

from voice.chat_bridge import (
    VoiceChatBridge,
    VoiceCommandItem,
    VoiceReplyItem,
    get_voice_chat_bridge,
)
from voice.chat_sender import (
    ChatDispatchResult,
    ChatTargetConfig,
    DEFAULT_CHAT_COMMAND,
    DEFAULT_CHAT_NAME,
    send_command_to_chat,
)
from voice.fast_router import try_fast_route
from voice.wake import (
    DEFAULT_WAKE_WORDS,
    EMERGENCY_STOP_PHRASES,
    WakeMatchResult,
    is_emergency_stop,
    match_wake_word,
)

__all__ = [
    "ChatDispatchResult",
    "ChatTargetConfig",
    "DEFAULT_CHAT_COMMAND",
    "DEFAULT_CHAT_NAME",
    "DEFAULT_WAKE_WORDS",
    "EMERGENCY_STOP_PHRASES",
    "VoiceChatBridge",
    "VoiceCommandItem",
    "VoiceReplyItem",
    "WakeMatchResult",
    "get_voice_chat_bridge",
    "is_emergency_stop",
    "match_wake_word",
    "send_command_to_chat",
    "try_fast_route",
]
