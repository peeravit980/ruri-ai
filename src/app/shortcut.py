"""Create a Windows Desktop shortcut for Ruri AI safely (supports Thai Desktop paths)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from app.qt_app.icon import generate_app_icon, get_icon_path


def create_desktop_shortcut(name: str = "Ruri AI") -> Path:
    """Create ``<Desktop>/<name>.lnk`` launching ``pythonw.exe -m app``.

    Writes the shortcut in ``%TEMP%`` first (pure ASCII path) and moves it via
    PowerShell ``Move-Item`` so non-ASCII Windows Desktop paths (e.g. Thai
    ``เดสก์ท็อป``) work reliably with COM ``WScript.Shell``.
    """
    if sys.platform != "win32":
        raise RuntimeError("Desktop shortcut creation is only supported on Windows.")

    ico_path = get_icon_path()
    if not ico_path.exists():
        ico_path = generate_app_icon(ico_path)

    py_exe = Path(sys.executable).resolve()
    pythonw = py_exe.with_name("pythonw.exe")
    target_exe = pythonw if pythonw.exists() else py_exe
    work_dir = Path.home()

    tmp_lnk = Path(tempfile.gettempdir()) / f"{name}.lnk"
    # Escape single quotes for PowerShell literal strings
    def _ps(val: str) -> str:
        return val.replace("'", "''")

    ps_script = (
        "$ErrorActionPreference = 'Stop'; "
        f"$tmp = '{_ps(str(tmp_lnk))}'; "
        "$ws = New-Object -ComObject WScript.Shell; "
        "$lnk = $ws.CreateShortcut($tmp); "
        f"$lnk.TargetPath = '{_ps(str(target_exe))}'; "
        "$lnk.Arguments = '-m app'; "
        f"$lnk.WorkingDirectory = '{_ps(str(work_dir))}'; "
        f"$lnk.IconLocation = '{_ps(str(ico_path))}'; "
        "$lnk.Description = 'Ruri AI - Voice & Desktop Assistant'; "
        "$lnk.Save(); "
        "$desktop = [Environment]::GetFolderPath('Desktop'); "
        f"$dest = Join-Path $desktop '{_ps(name)}.lnk'; "
        "Move-Item -LiteralPath $tmp -Destination $dest -Force; "
        "Write-Output $dest"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        capture_output=True,
        text=True,
        check=True,
    )
    created = proc.stdout.strip().splitlines()[-1].strip()
    return Path(created)


def main() -> None:
    lnk_path = create_desktop_shortcut()
    print(f"Created shortcut: {lnk_path}")


if __name__ == "__main__":
    main()
