@echo off
REM Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Vaanam is not installed yet. Running setup first...
  call setup.bat || exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m wildsort
