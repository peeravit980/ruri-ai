"""Smart-App-Control-safe 1-click installer for Ruri AI (pure Python stdlib)."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def _pause_if_interactive(enabled: bool) -> None:
    if enabled:
        try:
            input("\nกด Enter เพื่อปิดหน้าต่างนี้...")
        except EOFError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Ruri AI Installer (Windows)")
    parser.add_argument("--no-launch", action="store_true", help="Do not launch Ruri AI after install.")
    parser.add_argument("--no-shortcut", action="store_true", help="Skip creating Desktop shortcut.")
    args = parser.parse_args()
    interactive = not (args.no_launch and args.no_shortcut)

    print("=" * 56)
    print("  Ruri AI - Desktop Assistant Installer (Windows)")
    print("=" * 56)
    print()

    if sys.version_info < (3, 11):
        print(f"[ERROR] ต้องใช้ Python 3.11 ขึ้นไป (พบ {sys.version.split()[0]})")
        print("ดาวน์โหลดได้ที่ https://www.python.org/downloads/")
        _pause_if_interactive(interactive)
        return 1

    root = Path(__file__).resolve().parent
    venv_dir = root / ".venv"
    venv_python = venv_dir / "Scripts" / "python.exe"
    venv_pythonw = venv_dir / "Scripts" / "pythonw.exe"

    if not venv_python.exists():
        print("[1/3] กำลังสร้าง Virtual Environment (.venv)...")
        rc = subprocess.call([sys.executable, "-m", "venv", str(venv_dir)], cwd=str(root))
        if rc != 0:
            print("[ERROR] สร้าง .venv ไม่สำเร็จ")
            _pause_if_interactive(interactive)
            return rc
    else:
        print("[1/3] พบ .venv อยู่แล้ว ข้ามขั้นตอนสร้างใหม่")

    print("[2/3] กำลังติดตั้งไลบรารีสำหรับ Ruri AI (อาจใช้เวลา 1-3 นาที)...")
    rc = subprocess.call([str(venv_python), "-m", "pip", "install", "-e", ".[voice,gui]"], cwd=str(root))
    if rc != 0:
        print("[ERROR] ติดตั้งแพ็กเกจไม่สำเร็จ กรุณาตรวจสอบอินเทอร์เน็ตแล้วลองใหม่")
        _pause_if_interactive(interactive)
        return rc

    if not args.no_shortcut:
        print('[3/3] กำลังสร้างทางลัด (Desktop Shortcut) "Ruri AI"...')
        rc = subprocess.call([str(venv_python), "-m", "app.shortcut"], cwd=str(root))
        if rc != 0:
            print("[WARN] สร้างทางลัดไม่สำเร็จ แต่ยังเปิดผ่าน Ruri_AI.pyw ได้ปกติ")
    else:
        print("[3/3] ข้ามการสร้างทางลัด (--no-shortcut)")

    print()
    print("=" * 56)
    print("  ติดตั้ง Ruri AI เสร็จเรียบร้อยแล้ว!")
    print('  เปิดใช้งานได้จากไอคอน "Ruri AI" บน Desktop หรือ Ruri_AI.pyw')
    print("=" * 56)

    if not args.no_launch:
        launcher = venv_pythonw if venv_pythonw.exists() else venv_python
        subprocess.Popen([str(launcher), "-m", "app"], cwd=str(root), close_fds=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
