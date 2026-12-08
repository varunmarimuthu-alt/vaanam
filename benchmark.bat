@echo off
REM Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
REM Measure where the time goes on this PC (nothing is sorted or changed).
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (echo Vaanam is not installed in this folder. & pause & exit /b 1)
set "FOLDER=%~1"
if "%FOLDER%"=="" set /p "FOLDER=Folder with RAW photos to test: "
if "%FOLDER%"=="" exit /b 1
"%PY%" -m wildsort benchmark "%FOLDER%" -n 50
echo.
pause
