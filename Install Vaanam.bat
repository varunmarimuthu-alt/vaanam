@echo off
REM Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
title Vaanam install manager - this window closes by itself
cd /d "%~dp0"
REM Graphical install manager; falls back to the text installer if it cannot start.
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0installer\InstallManager.ps1"
if errorlevel 1 (
  echo.
  echo  The graphical install manager could not start - using the text installer instead.
  echo.
  call "%~dp0install.bat"
)
