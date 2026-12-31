@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================================
echo   Ruri AI - Desktop Assistant Installer (Windows)
echo ========================================================
echo.

set "PY_CMD="
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
    if %errorlevel%==0 set "PY_CMD=py -3"
)

if "%PY_CMD%"=="" (
    where python >nul 2>&1
    if %errorlevel%==0 (
        python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
        if %errorlevel%==0 set "PY_CMD=python"
    )
)

if "%PY_CMD%"=="" (
    echo [ERROR] ไม่พบ Python 3.11 ขึ้นไปในเครื่องนี้
    echo [ERROR] Python 3.11 or newer was not found on this PC.
    echo.
    echo กรุณาดาวน์โหลดและติดตั้ง Python จาก:
    echo   https://www.python.org/downloads/
    echo (ติ๊กถูก "Add python.exe to PATH" ระหว่างติดตั้ง)
    echo.
    pause
    exit /b 1
)

echo [1/4] ตรวจพบ Python: %PY_CMD%

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [2/4] กำลังสร้าง Virtual Environment (.venv)...
    %PY_CMD% -m venv "%~dp0.venv"
    if errorlevel 1 (
        echo [ERROR] สร้าง .venv ไม่สำเร็จ
        pause
        exit /b 1
    )
) else (
    echo [2/4] พบ .venv อยู่แล้ว ข้ามขั้นตอนสร้างใหม่
)

echo [3/4] กำลังติดตั้งไลบรารีสำหรับ Ruri AI (อาจใช้เวลา 1-3 นาที)...
"%~dp0.venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    echo [ERROR] อัปเดต pip ไม่สำเร็จ
    pause
    exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m pip install -e ".[voice,gui]"
if errorlevel 1 (
    echo [ERROR] ติดตั้งแพ็กเกจไม่สำเร็จ กรุณาตรวจสอบอินเทอร์เน็ตแล้วลองใหม่
    pause
    exit /b 1
)

echo [4/4] กำลังสร้างทางลัด (Desktop Shortcut) "Ruri AI"...
"%~dp0.venv\Scripts\python.exe" -m app.shortcut

echo.
echo ========================================================
echo   ติดตั้ง Ruri AI เสร็จเรียบร้อยแล้ว!
echo   สามารถเปิดใช้งานได้จากไอคอน "Ruri AI" บน Desktop
echo   หรือดับเบิลคลิกไฟล์ Ruri_AI.bat
echo ========================================================
echo.

choice /c YN /n /m "ต้องการเปิด Ruri AI ตอนนี้เลยหรือไม่? [Y/N]: "
if errorlevel 2 goto :done
call "%~dp0Ruri_AI.bat"

:done
exit /b 0
