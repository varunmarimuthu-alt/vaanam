@echo off
REM Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
setlocal EnableExtensions
cd /d "%~dp0"
REM ======================================================================
REM  Update Vaanam in place from a new release zip.
REM    update.bat "C:\Users\you\Downloads\Vaanam-0.2.0.zip"
REM  (or drag the zip onto this file).
REM  Keeps user_data (settings, AI models, logs) and .venv (packages);
REM  setup.bat then installs only what the new version changed.
REM ======================================================================
if "%~1"=="" (
  echo Drag the new Vaanam zip onto update.bat, or run:  update.bat path\to\Vaanam-x.y.z.zip
  pause & exit /b 1
)
if not exist "%~1" (echo File not found: %~1 & pause & exit /b 1)
tasklist /fi "imagename eq pythonw.exe" | find /i "pythonw.exe" >nul && (
  echo Please close Vaanam before updating, then press a key.
  pause >nul
)
set /p OLDVER=<VERSION
set "TMPDIR=%TEMP%\vaanam_update_%RANDOM%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath '%~1' -DestinationPath '%TMPDIR%' -Force" || (echo Could not open the zip. & pause & exit /b 1)

set "SRC=%TMPDIR%"
if not exist "%SRC%\VERSION" for /d %%d in ("%TMPDIR%\*") do if exist "%%d\VERSION" set "SRC=%%d"
if not exist "%SRC%\VERSION" (echo That zip does not look like a Vaanam release. & pause & exit /b 1)
set /p NEWVER=<"%SRC%\VERSION"
echo Updating Vaanam %OLDVER% -^> %NEWVER%

REM code folders are mirrored (old files removed); root files copied; user_data and .venv never touched
for %%f in (wildsort vaanam vanam config docs tests assets installer) do (
  if exist "%SRC%\%%f" robocopy "%SRC%\%%f" "%CD%\%%f" /MIR /NFL /NDL /NJH /NJS /NP >nul
)
robocopy "%SRC%" "%CD%" *.* /XD wildsort vaanam vanam config docs tests assets installer user_data .venv python .cache /XF update.bat /NFL /NDL /NJH /NJS /NP >nul
REM this script cannot overwrite itself while running; setup.bat swaps it in
if exist "%SRC%\update.bat" copy /y "%SRC%\update.bat" "update.new.bat" >nul
rmdir /s /q "%TMPDIR%" >nul 2>&1

REM hand over to setup.bat (no "call": control does not come back here)
setup.bat
