"""Standalone entrypoint script used by PyInstaller."""

from __future__ import annotations

from app.qt_app import run_qt_app

if __name__ == "__main__":
    run_qt_app()
