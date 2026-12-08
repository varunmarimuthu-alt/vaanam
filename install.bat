@echo off
REM Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
setlocal EnableExtensions EnableDelayedExpansion
title Vaanam installer
REM ======================================================================
REM  Vaanam installer (text mode). The graphical install manager
REM  ("Install Vaanam.bat") collects your choices and runs this with options:
REM    install.bat --target "D:\Vaanam" --mode hybrid|offline|online
REM                [--python yes|no] [--models yes|no] [--no-desktop]
REM                [--import "D:\old WildSort folder"] [--quiet]
REM  Without options it asks its questions here.
REM  * Installs into the folder you choose (a drive other than C: is suggested).
REM  * Puts a private copy of Python inside that folder: nothing but shortcuts
REM    and the Settings > Apps entry goes on C:.
REM  * Run it again with a newer version to update in place.
REM  * Uninstall: Settings > Apps > Vaanam, Start menu > Vaanam > Uninstall Vaanam.
REM ======================================================================
set "SRC=%~dp0"
if "%SRC:~-1%"=="\" set "SRC=%SRC:~0,-1%"
set /p NEWVER=<"%SRC%\VERSION"
set "PYVER=3.12.10"
set "REGKEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Vaanam"
set "OLDKEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\WildSort"

set "TARGET=" & set "MODE=" & set "GETPY=ask" & set "MODELS=" & set "DESKARG=" & set "IMPORT=" & set "QUIET="
:args
if "%~1"=="" goto :args_done
if /i "%~1"=="--target" (set "TARGET=%~2" & shift & shift & goto :args)
if /i "%~1"=="--mode" (set "MODE=%~2" & shift & shift & goto :args)
if /i "%~1"=="--python" (set "GETPY=%~2" & shift & shift & goto :args)
if /i "%~1"=="--models" (set "MODELS=--%~2-models" & shift & shift & goto :args)
if /i "%~1"=="--import" (set "IMPORT=%~2" & shift & shift & goto :args)
if /i "%~1"=="--no-desktop" (set "DESKARG=--no-desktop" & shift & goto :args)
if /i "%~1"=="--quiet" (set "QUIET=--quiet" & shift & goto :args)
echo  Unknown option %~1 & shift & goto :args
:args_done
if "%MODELS%"=="--yes-models" set "MODELS=--models"
echo.
echo  Vaanam %NEWVER% installer
echo.

REM ---- check the release files against the signed list -----------------
if exist "%SRC%\installer\Verify-Release.ps1" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%SRC%\installer\Verify-Release.ps1" -Root "%SRC%"
  if errorlevel 1 (
    echo.
    echo  The release files do not match their signature ^(damaged or changed download^).
    echo  Download Vaanam again. Nothing was installed.
    if not defined QUIET pause
    exit /b 2
  )
)
if defined TARGET goto :check_target

REM ---- already installed? offer to update it -----------------------------
set "OLD="
for /f "tokens=2,*" %%a in ('reg query "%REGKEY%" /v InstallLocation 2^>nul ^| find "InstallLocation"') do set "OLD=%%b"
if not defined OLD for /f "tokens=2,*" %%a in ('reg query "%OLDKEY%" /v InstallLocation 2^>nul ^| find "InstallLocation"') do set "OLD=%%b"
if not defined OLD goto :ask_target
if not exist "%OLD%\VERSION" goto :ask_target
set /p OLDVER=<"%OLD%\VERSION"
echo  Version %OLDVER% is installed in %OLD%
choice /c YN /m " Update it to Vaanam %NEWVER% (settings and AI models are kept)"
if errorlevel 2 goto :ask_target
set "TARGET=%OLD%"
goto :copy

REM ---- choose the folder ------------------------------------------------
:ask_target
echo  Drives on this PC:
powershell -NoProfile -Command "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object { '    {0}  {1,7:N0} GB free   {2}' -f $_.DeviceID, ($_.FreeSpace/1GB), $_.VolumeName }"
set "BEST="
for /f %%d in ('powershell -NoProfile -Command "(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Where-Object { $_.DeviceID -ne 'C:' } | Sort-Object FreeSpace -Descending | Select-Object -First 1).DeviceID"') do set "BEST=%%d"
set "DEFAULT=C:\Vaanam"
if defined BEST set "DEFAULT=%BEST%\Vaanam"
echo.
echo  Space needed: Hybrid about 12 GB, Online only about 0.6 GB.
if not defined BEST echo  No drive other than C: was found, so C: is suggested.
set "TARGET="
set /p "TARGET= Install folder [%DEFAULT%]: "
if not defined TARGET set "TARGET=%DEFAULT%"

:check_target
set "TARGET=%TARGET:"=%"
if "%TARGET:~-1%"=="\" set "TARGET=%TARGET:~0,-1%"
if "%TARGET:~1,1%" neq ":" (
  echo  Please give a full path such as D:\Vaanam
  if defined QUIET exit /b 3
  goto :ask_target
)
if not exist "%TARGET:~0,2%\" (
  echo  Drive %TARGET:~0,2% not found.
  if defined QUIET exit /b 3
  goto :ask_target
)
if "%TARGET:~3%"=="" set "TARGET=%TARGET%\Vaanam"
if defined QUIET goto :subfolder
if /i "%TARGET:~0,2%"=="C:" if defined BEST (
  echo  You chose the C: drive although %BEST% is available.
  choice /c YN /m " Install on C: anyway"
  if errorlevel 2 goto :ask_target
)
:subfolder
REM a non-empty folder that is not Vaanam: install into a Vaanam subfolder
if exist "%TARGET%\*" if not exist "%TARGET%\VERSION" (
  dir /b /a "%TARGET%" 2>nul | findstr . >nul && set "TARGET=%TARGET%\Vaanam"
)
echo  Installing to %TARGET%

REM ---- copy the app ------------------------------------------------------
:copy
if /i "%SRC%"=="%TARGET%" goto :import
if not exist "%TARGET%" mkdir "%TARGET%" || (echo  Cannot create %TARGET% & (if not defined QUIET pause) & exit /b 1)
for %%f in (wildsort vaanam vanam config docs tests assets installer) do (
  if exist "%SRC%\%%f" robocopy "%SRC%\%%f" "%TARGET%\%%f" /MIR /NFL /NDL /NJH /NJS /NP >nul
)
robocopy "%SRC%" "%TARGET%" *.* /XD wildsort vaanam vanam config docs tests assets installer user_data .venv python .cache /NFL /NDL /NJH /NJS /NP >nul
if exist "%TARGET%\WildSort.bat" del /q "%TARGET%\WildSort.bat" >nul 2>&1
if exist "%TARGET%\wildsort.sh" del /q "%TARGET%\wildsort.sh" >nul 2>&1
if not exist "%TARGET%\setup.bat" (echo  Copy failed. & (if not defined QUIET pause) & exit /b 1)

REM ---- bring settings and AI models from an earlier installation ---------
:import
if not defined IMPORT goto :python
if /i "%IMPORT%"=="%TARGET%" goto :python
if not exist "%IMPORT%\user_data" goto :python
echo  Bringing settings, checklists, life list and AI models from %IMPORT% ...
robocopy "%IMPORT%\user_data" "%TARGET%\user_data" /E /XC /XN /XO /XD cache /NFL /NDL /NJH /NJS /NP >nul
echo  Done.

REM ---- private Python on the same drive ---------------------------------
:python
if exist "%TARGET%\python\python.exe" goto :setup
if exist "%TARGET%\.venv\Scripts\python.exe" goto :setup
if /i "%GETPY%"=="no" goto :setup
if /i "%GETPY%"=="yes" goto :getpy
echo.
echo  Recommended: Vaanam keeps its own copy of Python %PYVER% in %TARGET%\python
echo  (no admin rights, nothing installed on C:, removed again by uninstall).
choice /c YN /m " Download private Python now (about 14 MB)"
if errorlevel 2 goto :setup
:getpy
if not exist "%TARGET%\.cache" mkdir "%TARGET%\.cache"
echo  Downloading Python %PYVER% from python.org's NuGet package...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://www.nuget.org/api/v2/package/python/%PYVER%' -OutFile '%TARGET%\.cache\python.zip'; Expand-Archive -LiteralPath '%TARGET%\.cache\python.zip' -DestinationPath '%TARGET%\.cache\python_pkg' -Force"
if errorlevel 1 (
  echo  Download failed. Setup will look for a Python already installed on this PC instead.
  goto :setup
)
set "PYDIR="
for /f "delims=" %%p in ('dir /s /b "%TARGET%\.cache\python_pkg\python.exe" 2^>nul') do if not defined PYDIR set "PYDIR=%%~dpp"
if defined PYDIR robocopy "!PYDIR:~0,-1!" "%TARGET%\python" /E /NFL /NDL /NJH /NJS /NP >nul
rmdir /s /q "%TARGET%\.cache\python_pkg" >nul 2>&1
del /q "%TARGET%\.cache\python.zip" >nul 2>&1
if exist "%TARGET%\python\python.exe" (echo  Private Python ready.) else (echo  Could not unpack Python; setup will look for an installed one.)

REM ---- installation type -----------------------------------------------
:setup
set "MODEARG="
if defined MODE (
  set "MODEARG=--%MODE%"
  goto :run_setup
)
if exist "%TARGET%\user_data\install_mode.txt" goto :run_setup
echo.
echo  Installation type:
echo    1  Hybrid (recommended) - offline AI on this PC + cloud AI when you add a key.  About 12 GB.
echo       Works without internet; free; uses your NVIDIA / Intel Arc graphics.
echo    2  Online only - cloud AI (Gemini or Claude) only.  About 0.6 GB, quick to install.
echo       Needs internet and an AI key; the offline AI can be added later from inside the app.
choice /c 12 /m " Choose 1 or 2"
if errorlevel 2 (set "MODEARG=--online") else (set "MODEARG=--hybrid")

REM ---- install packages, shortcuts, Apps entry --------------------------
:run_setup
cd /d "%TARGET%"
call setup.bat %MODEARG% %MODELS% %DESKARG% %QUIET%
set "RC=%ERRORLEVEL%"
endlocal & exit /b %RC%
