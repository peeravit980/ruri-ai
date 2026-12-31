"""Modular page widgets for the PySide6 AI Control Center."""

from app.qt_app.pages.arms_page import ArmsPage
from app.qt_app.pages.bridge_page import BridgePage
from app.qt_app.pages.eyes_page import EyesPage
from app.qt_app.pages.files_page import FilesPage
from app.qt_app.pages.keyboard_page import KeyboardPage
from app.qt_app.pages.safety_page import SafetyPage
from app.qt_app.pages.voice_page import VoicePage

__all__ = [
    "VoicePage",
    "EyesPage",
    "FilesPage",
    "ArmsPage",
    "KeyboardPage",
    "SafetyPage",
    "BridgePage",
]
