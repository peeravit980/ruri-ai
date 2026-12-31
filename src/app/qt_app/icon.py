"""Generate and locate the custom AI Control Center application icon."""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw


def get_icon_path() -> Path:
    """Return path to ``assets/app_icon.ico`` in dev, frozen, and wheel modes."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        return base / "assets" / "app_icon.ico"
    dev_root = Path(__file__).resolve().parents[3]
    dev_ico = dev_root / "assets" / "app_icon.ico"
    if dev_ico.exists() or (dev_root / "pyproject.toml").is_file():
        return dev_ico
    return Path.home() / ".ruri_ai" / "app_icon.ico"


def generate_app_icon(ico_path: Path | None = None) -> Path:
    """Render a crisp 256x256 dark-indigo AI Eye & Waveform icon and save multi-size .ico."""
    target = Path(ico_path) if ico_path is not None else get_icon_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    size = 512  # Supersampled for crisp anti-aliasing
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark obsidian background with subtle indigo border
    margin = 24
    draw.rounded_rectangle(
        (margin, margin, size - margin, size - margin),
        radius=116,
        fill=(15, 17, 26, 255),
        outline=(99, 102, 241, 220),
        width=12,
    )

    # Inner ambient radial glow
    cx, cy = size // 2, size // 2
    for r, alpha in ((170, 26), (138, 36), (108, 48)):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(99, 102, 241, alpha))

    # Stylized AI eye outer almond arc (cyan -> indigo feel)
    eye_w, eye_h = 330, 186
    top_pts = []
    bot_pts = []
    steps = 48
    for i in range(steps + 1):
        t = -1.0 + 2.0 * (i / steps)
        x = cx + t * (eye_w / 2)
        y_off = (1.0 - t * t) * (eye_h / 2)
        top_pts.append((x, cy - y_off))
        bot_pts.append((x, cy + y_off))
    eye_poly = top_pts + list(reversed(bot_pts))
    draw.polygon(eye_poly, fill=(24, 30, 48, 255), outline=(34, 211, 238, 255))
    draw.line(top_pts, fill=(34, 211, 238, 255), width=14, joint="curve")
    draw.line(bot_pts, fill=(99, 102, 241, 255), width=14, joint="curve")

    # Iris ring
    iris_r = 74
    draw.ellipse((cx - iris_r, cy - iris_r, cx + iris_r, cy + iris_r), fill=(30, 41, 69, 255), outline=(34, 211, 238, 255), width=12)

    # Voice waveform bars inside the iris
    bar_specs = [
        (-36, 28, (129, 140, 248, 255)),
        (-18, 52, (34, 211, 238, 255)),
        (0, 72, (241, 245, 249, 255)),
        (18, 50, (34, 211, 238, 255)),
        (36, 26, (129, 140, 248, 255)),
    ]
    for dx, h, color in bar_specs:
        bw = 10
        x0 = cx + dx - bw // 2
        y0 = cy - h // 2
        draw.rounded_rectangle((x0, y0, x0 + bw, y0 + h), radius=5, fill=color)

    # Corner neural spark dots
    for angle_deg in (45, 135, 225, 315):
        rad = math.radians(angle_deg)
        px = cx + math.cos(rad) * 184
        py = cy + math.sin(rad) * 184
        draw.ellipse((px - 8, py - 8, px + 8, py + 8), fill=(34, 211, 238, 190))

    icon_256 = img.resize((256, 256), Image.Resampling.LANCZOS)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    icon_256.save(target, format="ICO", sizes=sizes)
    return target


if __name__ == "__main__":
    out = generate_app_icon()
    print(f"Generated icon: {out}")
