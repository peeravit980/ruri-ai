# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs, collect_submodules

datas = [("assets/app_icon.ico", "assets")]
binaries = []
hiddenimports = [
    "miniaudio",
    "_miniaudio",
    "cffi",
    "gtts",
    "edge_tts",
    "speech_recognition",
    "mss",
    "PIL",
    "win32com.client",
    "pythoncom",
    "pywintypes",
    "google.genai",
    "pydantic",
]

datas += collect_data_files("sounddevice")
binaries += collect_dynamic_libs("sounddevice")

for pkg in ("miniaudio", "uiautomation"):
    pkg_datas, pkg_bins, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_bins
    hiddenimports += pkg_hidden

for mod_pkg in ("voice", "app.qt_app", "eyes", "arms", "keyboard", "safety", "bridge"):
    hiddenimports += collect_submodules(mod_pkg)

excludes = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.Qt3DCore",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.QtMultimedia",
    "PySide6.QtCharts",
    "PySide6.QtPdf",
    "pytest",
    "tkinter",
]

a = Analysis(
    ["src/app/desktop_entry.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="RuriAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=["assets/app_icon.ico"],
)
