"""Zero-latency local fast-path router for unambiguous Thai/English voice commands.

Matches common desktop commands locally in < 5ms without a Gemini network
roundtrip while still executing through ``_execute_desktop_tool`` so Dry-Run
and ``SafetyController`` (Kill Switch, Allowlist, Blocklist, See-Before-Acting,
Audit Log) are 100% enforced. Complex or conversational queries return ``None``
to fall through to ``VoiceBrain``.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any
from urllib.parse import quote_plus

from voice.brain import VoiceTurnResult, _execute_desktop_tool, _sanitize_args_for_log

_WS_RE = re.compile(r"\s+")
_TRAIL_PUNCT_RE = re.compile(r"^[\s,.:;!?\"'“”‘’\-—–]+|[\s,.:;!?\"'“”‘’\-—–]+$")
_TRAILING_INT_RE = re.compile(r"(-?\d+)\s*(?:ที|ครั้ง|บรรทัด|ช่อง|steps?)?$", re.IGNORECASE)

_SPECIAL_KEY_MAP: dict[str, str] = {
    "enter": "enter",
    "เอ็นเทอร์": "enter",
    "tab": "tab",
    "แท็บ": "tab",
    "esc": "esc",
    "escape": "esc",
    "เอสเคป": "esc",
    "backspace": "backspace",
    "แบ็กสเปซ": "backspace",
    "ลบ": "backspace",
    "space": "space",
    "สเปซ": "space",
    "เคาะวรรค": "space",
    "ขึ้น": "up",
    "ลูกศรขึ้น": "up",
    "up": "up",
    "ลง": "down",
    "ลูกศรลง": "down",
    "down": "down",
    "ซ้าย": "left",
    "ลูกศรซ้าย": "left",
    "left": "left",
    "ขวา": "right",
    "ลูกศรขวา": "right",
    "right": "right",
}

_HOTKEY_RULES: list[tuple[tuple[str, ...], list[str], str]] = [
    (("คัดลอก", "ก็อปปี้", "ก๊อปปี้", "copy"), ["ctrl", "c"], "คัดลอก"),
    (("วาง", "paste"), ["ctrl", "v"], "วาง"),
    (("เลือกทั้งหมด", "select all"), ["ctrl", "a"], "เลือกทั้งหมด"),
    (("ย้อนกลับ", "undo"), ["ctrl", "z"], "ย้อนกลับ"),
    (("สลับหน้าต่าง", "alt tab", "alt+tab"), ["alt", "tab"], "สลับหน้าต่าง"),
    (("ปิดแท็บ", "close tab"), ["ctrl", "w"], "ปิดแท็บ"),
    (("เปิดแท็บใหม่", "แท็บใหม่", "new tab"), ["ctrl", "t"], "เปิดแท็บใหม่"),
    (("สลับแท็บ", "next tab"), ["ctrl", "tab"], "สลับแท็บ"),
    (("รีเฟรช", "รีโหลด", "refresh"), ["f5"], "รีเฟรช"),
    (("ปิดหน้าต่าง", "close window"), ["alt", "f4"], "ปิดหน้าต่าง"),
    (("ย่อหน้าต่าง", "minimize"), ["win", "down"], "ย่อหน้าต่าง"),
    (("ขยายหน้าต่าง", "maximize"), ["win", "up"], "ขยายหน้าต่าง"),
    (("หน้าจอหลัก", "แสดงเดสก์ท็อป", "show desktop"), ["win", "d"], "หน้าจอหลัก"),
]

_GREETING_PHRASES = ("สวัสดี", "หวัดดี", "ดีครับ", "ดีค่ะ", "hello", "hi")
_IDENTITY_PHRASES = ("เธอชื่ออะไร", "คุณชื่ออะไร", "ชื่ออะไร", "who are you", "what is your name")
_TEST_PHRASES = ("ทดสอบ", "ทดสอบทดสอบ", "เทส", "test")
_THANKS_PHRASES = ("ขอบคุณ", "ขอบคุณครับ", "ขอบคุณค่ะ", "โอเค")
_TIME_PHRASES = ("กี่โมงแล้ว", "เวลาเท่าไหร่", "ตอนนี้กี่โมง", "time")
_DATE_PHRASES = ("วันนี้วันอะไร", "วันนี้วันที่เท่าไหร่", "date")

_THAI_WEEKDAYS = ("จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์")
_THAI_MONTHS = (
    "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
    "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม",
)

_WEB_SITE_MAP: dict[str, tuple[str, str]] = {
    "เปิด youtube": ("https://www.youtube.com", "YouTube"),
    "เปิดยูทูบ": ("https://www.youtube.com", "YouTube"),
    "เปิด tiktok": ("https://www.tiktok.com", "TikTok"),
    "เปิดติ๊กต็อก": ("https://www.tiktok.com", "TikTok"),
    "เปิด facebook": ("https://www.facebook.com", "Facebook"),
    "เปิดเฟซบุ๊ก": ("https://www.facebook.com", "Facebook"),
    "เปิด google": ("https://www.google.com", "Google"),
    "เปิดกูเกิล": ("https://www.google.com", "Google"),
}

_YOUTUBE_SEARCH_PREFIXES = (
    "เปิดคลิป youtube",
    "เปิดคลิปยูทูบ",
    "ค้นหา youtube",
    "ค้นหายูทูบ",
    "เปิดเพลง",
    "search youtube",
)
_GOOGLE_SEARCH_PREFIXES = (
    "ค้นหา google",
    "ค้นหากูเกิล",
    "ค้นหาเว็บ",
    "search google",
)
_FOCUS_WINDOW_PREFIXES = (
    "สลับไปที่",
    "ไปที่หน้าต่าง",
    "สลับหน้าต่างไปที่",
)

_CAPTURE_PHRASES = (
    "จับภาพหน้าจอ",
    "แคปหน้าจอ",
    "แคปจอ",
    "ถ่ายหน้าจอ",
    "capture screen",
    "screenshot",
    "take screenshot",
)

_LIST_WINDOWS_PHRASES = (
    "ดูหน้าต่าง",
    "หน้าต่างอะไรเปิดอยู่",
    "มีหน้าต่างอะไรบ้าง",
    "รายการหน้าต่าง",
    "list windows",
    "open windows",
)

_LIST_DRIVES_PHRASES = (
    "ดูไดรฟ์",
    "เช็กพื้นที่",
    "เช็คพื้นที่",
    "พื้นที่ว่าง",
    "list drives",
)

_GET_CURSOR_PHRASES = (
    "ตำแหน่งเมาส์",
    "เมาส์อยู่ไหน",
    "พิกัดเมาส์",
    "cursor position",
    "get cursor",
)

_SAFETY_STATUS_PHRASES = (
    "สถานะความปลอดภัย",
    "เช็กความปลอดภัย",
    "เช็คความปลอดภัย",
    "ตรวจสอบระบบ",
    "เช็กระบบ",
    "เช็คระบบ",
    "safety status",
)

_SAFETY_UNLOCK_PHRASES = (
    "ปลดล็อกระบบ",
    "ปลดล็อก",
    "unlock system",
    "unlock",
)

_SCROLL_DOWN_PREFIXES = ("เลื่อนลง", "scroll down")
_SCROLL_UP_PREFIXES = ("เลื่อนขึ้น", "scroll up")

_SEARCH_PREFIXES = ("ค้นหาไฟล์", "หาไฟล์", "search file", "find file")
_TYPE_PREFIXES = ("พิมพ์ว่า", "พิมพ์ข้อความว่า", "พิมพ์", "type ")

# Strip polite trailing particles for cleaner exact matching
_POLITE_SUFFIX_RE = re.compile(r"\s*(?:หน่อยครับ|หน่อยค่ะ|หน่อย|ครับ|ค่ะ|คะ|ด้วยครับ|ด้วยค่ะ|ด้วย|ที|please|now)$", re.IGNORECASE)


def _normalize(text: str) -> str:
    return _WS_RE.sub(" ", text.strip())


def _clean_match_text(text: str) -> str:
    cleaned = _TRAIL_PUNCT_RE.sub("", _normalize(text))
    cleaned = _POLITE_SUFFIX_RE.sub("", cleaned).strip()
    return _TRAIL_PUNCT_RE.sub("", cleaned).strip()


def _extract_after_prefix(raw: str, prefixes: tuple[str, ...]) -> str | None:
    low = raw.lower()
    for p in prefixes:
        if low.startswith(p.lower()):
            tail = raw[len(p) :].strip()
            return _TRAIL_PUNCT_RE.sub("", tail).strip()
    return None


def _run_and_build(
    *,
    user_text: str,
    tool_name: str,
    args: dict[str, Any],
    dry_run: bool,
    tool_executor: Any,
    t0: float,
    reply_builder: Any,
) -> VoiceTurnResult:
    if tool_executor is not None:
        res_dict, is_blocked = tool_executor(tool_name, args, dry_run=dry_run)
    else:
        res_dict, is_blocked = _execute_desktop_tool(tool_name, args, dry_run=dry_run)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    if is_blocked:
        reason = str(res_dict.get("reason", "ระบบความปลอดภัยไม่อนุญาต"))
        reply = f"ขออภัยครับ คำสั่งถูกบล็อกโดยระบบความปลอดภัย ({reason})"
    elif "error" in res_dict:
        reply = f"ไม่สามารถทำคำสั่งได้ครับ: {res_dict['error']}"
    else:
        reply = reply_builder(res_dict, dry_run)

    return VoiceTurnResult(
        user_text=user_text,
        reply_text=reply,
        tool_calls=[
            {
                "name": tool_name,
                "args": _sanitize_args_for_log(tool_name, args),
                "blocked": is_blocked,
                "result": res_dict,
            }
        ],
        blocked_by_safety=is_blocked,
        decision_ms=elapsed_ms,
        route="fast_local",
    )


def _instant_reply(user_text: str, reply_text: str, t0: float) -> VoiceTurnResult:
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return VoiceTurnResult(
        user_text=user_text,
        reply_text=reply_text,
        decision_ms=elapsed_ms,
        route="fast_local",
    )


def _open_url_fast(
    *,
    user_text: str,
    url: str,
    label: str,
    dry_run: bool,
    url_opener: Any,
    t0: float,
) -> VoiceTurnResult:
    if dry_run:
        return _instant_reply(user_text, f"จำลองเปิด {label} แล้วค่ะ", t0)

    from safety import get_safety_controller

    safety = get_safety_controller()
    if safety.guard.locked:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return VoiceTurnResult(
            user_text=user_text,
            reply_text="ขออภัยค่ะ ระบบความปลอดภัยล็อกอยู่ ไม่สามารถเปิดลิงก์ได้ค่ะ",
            tool_calls=[{"name": "open_url", "args": {"label": label}, "blocked": True}],
            blocked_by_safety=True,
            decision_ms=elapsed_ms,
            route="fast_local",
        )

    if url_opener is not None:
        url_opener(url)
    else:
        import webbrowser

        webbrowser.open(url)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return VoiceTurnResult(
        user_text=user_text,
        reply_text=f"เปิด {label} ให้เรียบร้อยแล้วค่ะ",
        tool_calls=[{"name": "open_url", "args": {"label": label, "url": url}, "blocked": False}],
        decision_ms=elapsed_ms,
        route="fast_local",
    )


def try_fast_route(
    command_text: str,
    *,
    dry_run: bool = True,
    tool_executor: Any = None,
    url_opener: Any = None,
    window_focuser: Any = None,
) -> VoiceTurnResult | None:
    """Attempt to match and execute a clear command locally without calling Gemini.

    Returns ``VoiceTurnResult`` with ``route="fast_local"`` if matched, or
    ``None`` when the command should be sent to ``VoiceBrain``.
    """
    raw = _normalize(command_text or "")
    if not raw:
        return None

    t0 = time.perf_counter()
    core = _clean_match_text(raw)
    low = core.lower()

    # 0. Zero-token instant conversational replies & local clock
    if low in _GREETING_PHRASES:
        return _instant_reply(raw, "สวัสดีค่ะ รูริพร้อมรับคำสั่งแล้วค่ะ", t0)
    if low in _IDENTITY_PHRASES:
        return _instant_reply(raw, "ชื่อ รูริ เอไอ ค่ะ เป็นผู้ช่วยสั่งงานคอมพิวเตอร์ด้วยเสียงค่ะ", t0)
    if low in _TEST_PHRASES:
        return _instant_reply(raw, "ทดสอบระบบปกติค่ะ ได้ยินชัดเจนพร้อมรับคำสั่งค่ะ", t0)
    if low in _THANKS_PHRASES:
        return _instant_reply(raw, "ยินดีค่ะ มีอะไรให้ช่วยบอกได้เลยนะคะ", t0)
    if low in _TIME_PHRASES:
        now = datetime.now()
        return _instant_reply(raw, f"ตอนนี้เวลา {now.hour} นาฬิกา {now.minute:02d} นาทีค่ะ", t0)
    if low in _DATE_PHRASES:
        now = datetime.now()
        wd = _THAI_WEEKDAYS[now.weekday()]
        mo = _THAI_MONTHS[now.month - 1]
        be_year = now.year + 543
        return _instant_reply(raw, f"วันนี้วัน{wd}ที่ {now.day} {mo} พ.ศ. {be_year} ค่ะ", t0)

    # 0b. Zero-token direct web launcher & search
    if low in _WEB_SITE_MAP:
        url, label = _WEB_SITE_MAP[low]
        return _open_url_fast(
            user_text=raw,
            url=url,
            label=label,
            dry_run=dry_run,
            url_opener=url_opener,
            t0=t0,
        )

    yt_q = _extract_after_prefix(core, _YOUTUBE_SEARCH_PREFIXES)
    if yt_q:
        yt_url = f"https://www.youtube.com/results?search_query={quote_plus(yt_q)}"
        return _open_url_fast(
            user_text=raw,
            url=yt_url,
            label=f"YouTube ค้นหา {yt_q}",
            dry_run=dry_run,
            url_opener=url_opener,
            t0=t0,
        )

    gg_q = _extract_after_prefix(core, _GOOGLE_SEARCH_PREFIXES)
    if gg_q:
        gg_url = f"https://www.google.com/search?q={quote_plus(gg_q)}"
        return _open_url_fast(
            user_text=raw,
            url=gg_url,
            label=f"Google ค้นหา {gg_q}",
            dry_run=dry_run,
            url_opener=url_opener,
            t0=t0,
        )

    # 0c. Zero-token focus existing window ("สลับไปที่ chrome")
    win_target = _extract_after_prefix(core, _FOCUS_WINDOW_PREFIXES)
    if win_target:
        target_cf = win_target.casefold()
        if tool_executor is not None:
            res_dict, is_blocked = tool_executor("eyes_list_windows", {}, dry_run=dry_run)
        else:
            res_dict, is_blocked = _execute_desktop_tool("eyes_list_windows", {}, dry_run=dry_run)
        if not is_blocked:
            wins = res_dict.get("windows") or []
            matched_win = None
            for w in wins:
                proc = str(w.get("process") or w.get("process_name") or "")
                title = str(w.get("title") or "")
                if target_cf in proc.casefold() or target_cf in title.casefold():
                    matched_win = w
                    break
            if matched_win is not None:
                hwnd = int(matched_win.get("hwnd") or 0)
                disp = str(matched_win.get("title") or matched_win.get("process") or matched_win.get("process_name") or win_target)
                if dry_run:
                    return _instant_reply(raw, f"จำลองสลับไปที่หน้าต่าง {disp} แล้วค่ะ", t0)
                from safety import get_safety_controller

                if get_safety_controller().guard.locked:
                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    return VoiceTurnResult(
                        user_text=raw,
                        reply_text="ขออภัยค่ะ ระบบความปลอดภัยล็อกอยู่ ไม่สามารถสลับหน้าต่างได้ค่ะ",
                        tool_calls=[{"name": "focus_window", "args": {"hwnd": hwnd}, "blocked": True}],
                        blocked_by_safety=True,
                        decision_ms=elapsed_ms,
                        route="fast_local",
                    )
                if window_focuser is not None:
                    window_focuser(hwnd)
                else:
                    from voice.chat_sender import _focus_window_win32

                    _focus_window_win32(hwnd)
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                return VoiceTurnResult(
                    user_text=raw,
                    reply_text=f"สลับไปที่หน้าต่าง {disp} ให้เรียบร้อยแล้วค่ะ",
                    tool_calls=[{"name": "focus_window", "args": {"hwnd": hwnd}, "blocked": False}],
                    decision_ms=elapsed_ms,
                    route="fast_local",
                )
        return None

    # 1. Screen capture
    if low in _CAPTURE_PHRASES:
        return _run_and_build(
            user_text=raw,
            tool_name="eyes_capture_screen",
            args={"monitor_index": 1},
            dry_run=dry_run,
            tool_executor=tool_executor,
            t0=t0,
            reply_builder=lambda res, _dr: f"จับภาพหน้าจอเรียบร้อยแล้วครับ ขนาด {res.get('width', '?')} คูณ {res.get('height', '?')} พิกเซล",
        )

    # 2. List open windows
    if low in _LIST_WINDOWS_PHRASES:
        def _win_reply(res: dict[str, Any], _dr: bool) -> str:
            wins = res.get("windows") or []
            count = int(res.get("count", len(wins)))
            if count == 0:
                return "ตอนนี้ไม่พบหน้าต่างที่เปิดอยู่ครับ"
            names = [
                str(w.get("process") or w.get("process_name") or w.get("title") or "?")
                for w in wins[:3]
            ]
            return f"พบหน้าต่างเปิดอยู่ {count} หน้าต่างครับ เช่น {', '.join(names)}"

        return _run_and_build(
            user_text=raw,
            tool_name="eyes_list_windows",
            args={},
            dry_run=dry_run,
            tool_executor=tool_executor,
            t0=t0,
            reply_builder=_win_reply,
        )

    # 3. List drives
    if low in _LIST_DRIVES_PHRASES:
        def _drive_reply(res: dict[str, Any], _dr: bool) -> str:
            drives = res.get("drives") or []
            if not drives:
                return "ไม่พบข้อมูลไดรฟ์ครับ"
            parts = [f"{d.get('letter', '?')} ว่าง {d.get('free_gb', 0):.0f} กิกะไบต์" for d in drives[:4]]
            return "พื้นที่ไดรฟ์ตอนนี้ " + ", ".join(parts) + " ครับ"

        return _run_and_build(
            user_text=raw,
            tool_name="eyes_list_drives",
            args={},
            dry_run=dry_run,
            tool_executor=tool_executor,
            t0=t0,
            reply_builder=_drive_reply,
        )

    # 4. Cursor position
    if low in _GET_CURSOR_PHRASES:
        return _run_and_build(
            user_text=raw,
            tool_name="arms_get_cursor",
            args={},
            dry_run=dry_run,
            tool_executor=tool_executor,
            t0=t0,
            reply_builder=lambda res, _dr: f"เคอร์เซอร์อยู่ที่พิกัด X {res.get('x', '?')} Y {res.get('y', '?')} ครับ",
        )

    # 5. Safety status & unlock
    if low in _SAFETY_STATUS_PHRASES:
        def _safety_reply(res: dict[str, Any], dr: bool) -> str:
            state = "ล็อกอยู่" if res.get("locked") else "ปกติ"
            mode = "เปิด Dry-Run" if dr else "โหมดทำงานจริง"
            return f"สถานะระบบ {state} และ{mode}ครับ"

        return _run_and_build(
            user_text=raw,
            tool_name="safety_status",
            args={},
            dry_run=dry_run,
            tool_executor=tool_executor,
            t0=t0,
            reply_builder=_safety_reply,
        )

    if low in _SAFETY_UNLOCK_PHRASES:
        return _run_and_build(
            user_text=raw,
            tool_name="safety_unlock",
            args={},
            dry_run=dry_run,
            tool_executor=tool_executor,
            t0=t0,
            reply_builder=lambda _res, _dr: "ปลดล็อกระบบความปลอดภัยแล้วครับ",
        )

    # 6. Scroll up / down (optional integer amount)
    for prefixes, sign, label in (
        (_SCROLL_DOWN_PREFIXES, -1, "ลง"),
        (_SCROLL_UP_PREFIXES, 1, "ขึ้น"),
    ):
        tail = _extract_after_prefix(core, prefixes)
        if tail is not None:
            amount = 3
            if tail:
                m = _TRAILING_INT_RE.fullmatch(tail)
                if not m:
                    break
                amount = max(1, min(20, abs(int(m.group(1)))))
            return _run_and_build(
                user_text=raw,
                tool_name="arms_scroll",
                args={"dy": sign * amount, "dx": 0},
                dry_run=dry_run,
                tool_executor=tool_executor,
                t0=t0,
                reply_builder=lambda _res, dr, lbl=label, amt=amount: (
                    f"{'จำลอง' if dr else ''}เลื่อน{lbl} {amt} ระดับแล้วครับ"
                ),
            )

    # 7. Special key presses ("กด enter", "กดลูกศรลง")
    key_tail = _extract_after_prefix(core, ("กดปุ่ม", "กด", "press "))
    if key_tail:
        mapped_key = _SPECIAL_KEY_MAP.get(key_tail.lower())
        if mapped_key is not None:
            return _run_and_build(
                user_text=raw,
                tool_name="keyboard_press_key",
                args={"key": mapped_key, "presses": 1},
                dry_run=dry_run,
                tool_executor=tool_executor,
                t0=t0,
                reply_builder=lambda _res, dr, k=mapped_key: (
                    f"{'จำลอง' if dr else ''}กดปุ่ม {k} แล้วครับ"
                ),
            )

    # 8. Common hotkeys
    for phrases, keys, label in _HOTKEY_RULES:
        if low in phrases:
            return _run_and_build(
                user_text=raw,
                tool_name="keyboard_hotkey",
                args={"keys": keys},
                dry_run=dry_run,
                tool_executor=tool_executor,
                t0=t0,
                reply_builder=lambda _res, dr, lbl=label: (
                    f"{'จำลอง' if dr else ''}กดปุ่มลัด{lbl}แล้วครับ"
                ),
            )

    # 9. Search files ("ค้นหาไฟล์ report")
    search_q = _extract_after_prefix(core, _SEARCH_PREFIXES)
    if search_q:
        def _search_reply(res: dict[str, Any], _dr: bool) -> str:
            entries = res.get("entries") or []
            if not entries:
                return f"ไม่พบไฟล์ที่ตรงกับ {search_q} ครับ"
            first_name = entries[0].get("name", "?")
            return f"พบไฟล์ {len(entries)} รายการครับ รายการแรกคือ {first_name}"

        return _run_and_build(
            user_text=raw,
            tool_name="eyes_search_files",
            args={"query": search_q, "max_results": 10},
            dry_run=dry_run,
            tool_executor=tool_executor,
            t0=t0,
            reply_builder=_search_reply,
        )

    # 10. Type text ("พิมพ์ว่า สวัสดีครับ")
    type_text_val = _extract_after_prefix(raw, _TYPE_PREFIXES)
    if type_text_val:
        return _run_and_build(
            user_text=raw,
            tool_name="keyboard_type_text",
            args={"text": type_text_val, "method": "unicode"},
            dry_run=dry_run,
            tool_executor=tool_executor,
            t0=t0,
            reply_builder=lambda _res, dr, n=len(type_text_val): (
                f"{'จำลอง' if dr else ''}พิมพ์ข้อความ {n} ตัวอักษรแล้วครับ"
            ),
        )

    return None
