# Ruri AI — Windows Voice & Desktop Assistant

ผู้ช่วย AI สั่งงานคอมพิวเตอร์ด้วยเสียงภาษาไทยและอังกฤษ (Native Qt6 UI, ไม่ต้องใช้ API Key ในโหมดพื้นฐาน)

## ดาวน์โหลดและติดตั้ง (Download & Install)

### ⭐ วิธีที่ 1: ติดตั้ง 1 บรรทัดผ่าน `pip` (แนะนำ — ไม่ติด Windows Smart App Control 100%)

ต้องมี **Python 3.11+** (https://www.python.org/downloads/ — ติ๊กถูก **"Add python.exe to PATH"**)

เปิด **PowerShell** หรือ **Terminal** แล้ววางคำสั่งนี้:

```powershell
pip install "ai-eyes-arms-legs[voice,gui] @ https://github.com/peeravit980/ruri-ai/releases/download/v1.0.0/ai_eyes_arms_legs-1.0.0-py3-none-any.whl"
python -m app.shortcut
pythonw -m app
```

> วิธีนี้รันผ่าน `pythonw.exe` ที่เซ็นชื่อดิจิทัลโดย Python Software Foundation โดยตรง และไม่ติดป้าย Mark of the Web จึงผ่าน **Windows 11 Smart App Control** ได้โดยไม่ต้องปิดระบบความปลอดภัย

### วิธีที่ 2: ไฟล์อื่นในหน้า Release v1.0.0

- **หน้า Release v1.0.0:** https://github.com/peeravit980/ruri-ai/releases/tag/v1.0.0
- **Wheel (`.whl`):** https://github.com/peeravit980/ruri-ai/releases/download/v1.0.0/ai_eyes_arms_legs-1.0.0-py3-none-any.whl
- **ZIP (ไม่ติด Smart App Control เมื่อเปิดไฟล์ `.py` / `.pyw`):** https://github.com/peeravit980/ruri-ai/releases/download/v1.0.0/Ruri-AI-v1.0.0-Windows.zip
  - แตกไฟล์แล้วดับเบิลคลิก **`Install_Ruri_AI.py`** (ติดตั้ง + สร้างไอคอน **`Ruri AI`** บน Desktop) และเปิดครั้งต่อไปด้วย **`Ruri_AI.pyw`** หรือไอคอนบน Desktop (เลี่ยง `.bat` ที่ติดป้าย Mark of the Web)
- **Standalone `.exe` (`RuriAI.exe`):** https://github.com/peeravit980/ruri-ai/releases/download/v1.0.0/RuriAI.exe (ใช้ได้เฉพาะเครื่องที่ปิด Smart App Control — เนื่องจากเป็นไฟล์ `.exe` ที่ไม่ได้เซ็นชื่อเชิงพาณิชย์)

## ความสามารถหลัก (Features)

- **สั่งงานด้วยเสียง & คำปลุก (Wake Words):** `รูริ`, `รูริ เอไอ`, `Ruri AI`, `เอไอ`, `Hey AI`
- **โหมดประหยัดโทเค็น (Zero-API Fast-Path):**
  - ทักทาย/ถามชื่อ/ทดสอบไมค์/ถามเวลา-วันที่ พ.ศ./ตรวจสอบระบบ (`0 Token`)
  - คีย์ลัดแท็บและหน้าต่าง (ปิดแท็บ, แท็บใหม่, สลับแท็บ, รีเฟรช, ย่อ/ขยาย, หน้าจอหลัก)
  - เปิดเว็บ & ค้นหา YouTube / Google ตรงในเครื่อง (`เปิด youtube`, `เปิด tiktok`, `ค้นหา google ...`)
  - สลับหน้าต่างที่เปิดอยู่ (`สลับไปที่ chrome`)
- **เสียงพูดภาษาไทยฟรี & ลื่นไหล:** `gtts_thai` (`th-TH-GoogleFemale`) และ `edge_thai` เล่นผ่าน `miniaudio` + `sounddevice` (44.1 kHz stereo, ลดแล็กและเสียงสะท้อน)
- **มองเห็นหน้าจอ & ควบคุมอย่างปลอดภัย:** จับภาพหน้าจอ, UI Tree, ค้นหาไฟล์, เมาส์, คีย์บอร์ดไทย/อังกฤษ (Unicode-safe)
- **เชื่อมต่อ AI Chat (MCP Bridge) & Gemini API (ทางเลือก):** ใส่ `GEMINI_API_KEY` ได้ใน `▸ ตั้งค่าขั้นสูง` หากต้องการใช้โหมด Gemini API โดยตรง
- **ย่อหน้าต่างเล็กได้ถึง `360 × 300` px:** ซ่อนแถบเมนูซ้ายอัตโนมัติ (กด `☰` เพื่อเปิด/ปิด) และซ่อนลง System Tray ได้

---

## ความต้องการของระบบ (Requirements)

- **Windows 10 / 11** (64-bit)
- **Python 3.11 ขึ้นไป** (ดาวน์โหลดจาก https://www.python.org/downloads/ และติ๊กถูก **"Add python.exe to PATH"**)
- อินเทอร์เน็ต (สำหรับเสียงพูดภาษาไทย `gTTS` / `google_free` STT และการติดตั้งครั้งแรก)

---

## วิธีติดตั้งและเปิดใช้งาน (1-Click Setup)

1. แตกไฟล์ ZIP นี้ไปยังโฟลเดอร์ที่ต้องการ (เช่น `C:\Apps\Ruri-AI`)
2. ดับเบิลคลิก **`Install_Ruri_AI.bat`** (หรือ **`Ruri_AI.bat`** ก็ได้ ระบบจะติดตั้งให้อัตโนมัติในครั้งแรก)
   - สร้าง `.venv` และติดตั้งแพ็กเกจทั้งหมดให้เอง
   - สร้างไอคอนทางลัด **`Ruri AI`** บนหน้าจอ Desktop ให้อัตโนมัติ
3. ครั้งต่อไปดับเบิลคลิกไอคอน **`Ruri AI`** บน Desktop หรือไฟล์ **`Ruri_AI.bat`** เพื่อเปิดแอปได้เลย

> หากต้องการใช้หน้าต่าง Tkinter เดิม: รัน `.venv\Scripts\pythonw.exe -m app --tk`

---

## ความปลอดภัย (Safety First)

- ค่าเริ่มต้นเปิดโหมด **`Dry-Run`** (จำลองการทำงานก่อนคลิกหรือพิมพ์จริง) — เมื่อพร้อมใช้งานจริงจึงค่อยปิด `Dry-Run` ในแต่ละหน้า
- **ปุ่มหยุดฉุกเฉิน (Emergency Kill Switch):** กด **`Ctrl + Alt + Shift + Esc`** หรือพูด **`"หยุดฉุกเฉิน"`** / **`"ล็อกระบบ"`** เพื่อหยุดการทำงานทั้งหมดทันที
- บล็อกหน้าต่างสำคัญอัตโนมัติ (Task Manager, Registry, Password Manager, ธนาคาร ฯลฯ) และบันทึก Audit Log โดยไม่เก็บข้อความอ่อนไหว

---

## การสร้างไฟล์แจกจ่ายใหม่ (For Developers)

```powershell
.\.venv\Scripts\python.exe scripts\build_release.py
```

จะได้ไฟล์ `release\Ruri-AI-v1.0.0-Windows.zip` ที่สะอาด ไม่มี `.venv`, `.voice_bridge`, แคช หรือข้อมูลส่วนตัวติดไปด้วย
