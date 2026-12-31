"""Screen and region capture utilities backed by mss and Pillow."""

from __future__ import annotations

import base64
import io
from datetime import datetime, timezone
from pathlib import Path

import mss
from PIL import Image
from pydantic import BaseModel


class MonitorInfo(BaseModel):
    """Metadata describing a connected display monitor (or index 0 = all monitors)."""

    index: int
    left: int
    top: int
    width: int
    height: int


class CaptureResult(BaseModel):
    """Result payload returned from a screenshot or region capture."""

    width: int
    height: int
    monitor_index: int | None
    bbox: tuple[int, int, int, int]
    saved_path: str | None = None
    base64_png: str | None = None
    timestamp_utc: str


def _encode_png(img: Image.Image, save_path: str | Path | None, as_base64: bool) -> tuple[str | None, str | None]:
    saved_str: str | None = None
    b64_str: str | None = None

    if save_path is not None:
        out_path = Path(save_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, format="PNG")
        saved_str = str(out_path)

    if as_base64:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64_str = base64.b64encode(buf.getvalue()).decode("ascii")

    return saved_str, b64_str


def list_monitors() -> list[MonitorInfo]:
    """List available monitors via mss (index 0 represents the combined virtual desktop)."""
    with mss.MSS() as sct:
        return [
            MonitorInfo(
                index=idx,
                left=int(mon["left"]),
                top=int(mon["top"]),
                width=int(mon["width"]),
                height=int(mon["height"]),
            )
            for idx, mon in enumerate(sct.monitors)
        ]


def capture_screen(
    monitor_index: int = 1,
    save_path: str | Path | None = None,
    as_base64: bool = False,
) -> CaptureResult:
    """Capture a full monitor (default index 1 = primary monitor; 0 = all monitors)."""
    with mss.MSS() as sct:
        if monitor_index < 0 or monitor_index >= len(sct.monitors):
            raise ValueError(
                f"Invalid monitor_index={monitor_index}; available range is 0..{len(sct.monitors) - 1}."
            )
        monitor = sct.monitors[monitor_index]
        raw = sct.grab(monitor)

    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    saved_str, b64_str = _encode_png(img, save_path, as_base64)
    left = int(monitor["left"])
    top = int(monitor["top"])
    width = int(raw.width)
    height = int(raw.height)

    from safety import get_safety_controller

    get_safety_controller().policy.record_see("capture_screen")

    return CaptureResult(
        width=width,
        height=height,
        monitor_index=monitor_index,
        bbox=(left, top, left + width, top + height),
        saved_path=saved_str,
        base64_png=b64_str,
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
    )


def capture_region(
    left: int,
    top: int,
    width: int,
    height: int,
    save_path: str | Path | None = None,
    as_base64: bool = False,
) -> CaptureResult:
    """Capture a rectangular region in virtual screen coordinates."""
    if width <= 0 or height <= 0:
        raise ValueError(f"Region width and height must be positive, got width={width}, height={height}.")

    region = {"left": int(left), "top": int(top), "width": int(width), "height": int(height)}
    with mss.MSS() as sct:
        raw = sct.grab(region)

    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    saved_str, b64_str = _encode_png(img, save_path, as_base64)

    from safety import get_safety_controller

    get_safety_controller().policy.record_see("capture_region")

    return CaptureResult(
        width=int(raw.width),
        height=int(raw.height),
        monitor_index=None,
        bbox=(int(left), int(top), int(left) + int(raw.width), int(top) + int(raw.height)),
        saved_path=saved_str,
        base64_png=b64_str,
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
    )
