"""Windowless Smart-App-Control-safe launcher for Ruri AI."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent
    venv_pythonw = root / ".venv" / "Scripts" / "pythonw.exe"
    if venv_pythonw.exists():
        subprocess.Popen([str(venv_pythonw), "-m", "app"], cwd=str(root), close_fds=True)
        return 0

    installer = root / "Install_Ruri_AI.py"
    py_exe = Path(sys.executable)
    console_py = py_exe.with_name("python.exe")
    runner = console_py if console_py.exists() else py_exe
    subprocess.Popen([str(runner), str(installer)], cwd=str(root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
