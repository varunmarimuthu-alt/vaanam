@echo off
REM Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
setlocal EnableExtensions
REM ======================================================================
REM  Uninstall Vaanam. Your photos are never touched.
REM  Also reachable from Settings > Apps > Vaanam and the Start menu.
REM ======================================================================
if /i not "%~1"=="--run" (
  REM run from a temporary copy so the install folder can be deleted completely
  copy /y "%~f0" "%TEMP%\vaanam_uninstall.bat" >nul
  cd /d "%TEMP%"
  "%TEMP%\vaanam_uninstall.bat" --run "%~dp0."
)
set "TARGET=%~f2"
title Uninstall Vaanam
echo.
if not exist "%TARGET%\wildsort\__init__.py" (
  echo  This does not look like a Vaanam folder: %TARGET%
  echo  Nothing was removed.
  pause & exit /b 1
)
set /p VER=<"%TARGET%\VERSION"
echo  This removes Vaanam %VER% from %TARGET%
echo  Your photos are NOT touched. Small "_Vaanam logs" folders inside your photo
echo  folders stay; you can delete them yourself if you like.
echo.
choice /c YN /m " Uninstall Vaanam"
if errorlevel 2 exit /b 0

set "KEEP=N"
if not exist "%TARGET%\user_data" goto :remove
echo.
echo  Keep your settings, species checklists and downloaded AI models (user_data, several GB)?
echo  Keeping them means a later reinstall into the same folder does not download them again.
choice /c YN /m " Keep user_data"
if errorlevel 2 (set "KEEP=N") else (set "KEEP=Y")

:remove
echo  Closing Vaanam if it is running...
powershell -NoProfile -Command "Get-Process pythonw,python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '%TARGET%\*' } | Stop-Process -Force" >nul 2>&1
echo  Removing shortcuts and the Apps entry...
powershell -NoProfile -Command "foreach($n in 'Vaanam','Vanam','WildSort'){ Remove-Item -Force -ErrorAction SilentlyContinue ([Environment]::GetFolderPath('Desktop')+'\'+$n+'.lnk'); Remove-Item -Recurse -Force -ErrorAction SilentlyContinue ([Environment]::GetFolderPath('Programs')+'\'+$n) }" >nul 2>&1
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Vaanam" /f >nul 2>&1
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Vanam" /v InstallLocation 2>nul | find /i "%TARGET%" >nul && reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Vanam" /f >nul 2>&1
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\WildSort" /v InstallLocation 2>nul | find /i "%TARGET%" >nul && reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\WildSort" /f >nul 2>&1
echo  Removing program files...
if "%KEEP%"=="Y" (
  for /d %%d in ("%TARGET%\*") do if /i not "%%~nxd"=="user_data" rmdir /s /q "%%d"
  del /f /q "%TARGET%\*" >nul 2>&1
) else (
  rmdir /s /q "%TARGET%"
)
echo.
if "%KEEP%"=="Y" (
  echo  Vaanam is uninstalled. Kept: %TARGET%\user_data
) else (
  if exist "%TARGET%" (
    echo  Some files could not be removed ^(still in use?^). Delete %TARGET% by hand after a restart.
  ) else (
    echo  Vaanam is uninstalled.
  )
)
pause
endlocal
