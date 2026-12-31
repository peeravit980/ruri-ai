@echo off
setlocal
chcp 65001 >nul
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" -m app
    exit /b 0
)
call "%~dp0Install_Ruri_AI.bat"
