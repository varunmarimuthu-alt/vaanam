@echo off
REM Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Vaanam is not installed yet. Running setup first...
  call setup.bat || exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m wildsort
