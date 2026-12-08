@echo off
REM Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
setlocal EnableExtensions EnableDelayedExpansion
title Vaanam setup
cd /d "%~dp0"

REM ======================================================================
REM  Vaanam setup / in-place update for Windows.
REM  Safe to run again after every update: it only installs what changed.
REM  Everything stays inside this folder (.venv = Python packages,
REM  user_data = your settings, AI models and logs).
REM  Options:  setup.bat --force      reinstall all Python packages
REM            setup.bat --cpu        never use a GPU build (NVIDIA CUDA / Intel XPU)
REM            setup.bat --md6        also install MegaDetector V6 (PytorchWildlife)
REM            setup.bat --hybrid     offline AI on this PC + cloud AI (recommended; --full is the same)
REM            setup.bat --offline    offline only: offline AI, cloud AI switched off
REM            setup.bat --online     online only: cloud AI, no offline AI (~0.6 GB instead of ~12 GB)
REM            setup.bat --add-offline   add the offline AI to an online-only installation
REM            setup.bat --quiet --models --no-models --no-desktop   (used by the install manager)
REM  Without a mode option the type chosen at installation is kept.
REM ======================================================================
set "CUDA_INDEX=https://download.pytorch.org/whl/cu128"
set "CUDA_OLD_INDEX=https://download.pytorch.org/whl/cu126"
set "CPU_INDEX=https://download.pytorch.org/whl/cpu"
set "XPU_INDEX=https://download.pytorch.org/whl/xpu"
set "FORCE=0" & set "CPUONLY=0" & set "MD6=0" & set "MODE=" & set "QUIET=0" & set "MODELS=ask" & set "DESKTOP=1"
for %%a in (%*) do (
  if /i "%%a"=="--force" set "FORCE=1"
  if /i "%%a"=="--cpu" set "CPUONLY=1"
  if /i "%%a"=="--md6" set "MD6=1"
  if /i "%%a"=="--online" set "MODE=online"
  if /i "%%a"=="--offline" set "MODE=offline"
  if /i "%%a"=="--hybrid" set "MODE=hybrid"
  if /i "%%a"=="--full" set "MODE=hybrid"
  if /i "%%a"=="--add-offline" set "MODE=hybrid"
  if /i "%%a"=="--quiet" set "QUIET=1"
  if /i "%%a"=="--models" set "MODELS=yes"
  if /i "%%a"=="--no-models" set "MODELS=no"
  if /i "%%a"=="--no-desktop" set "DESKTOP=0"
)
if not exist "user_data" mkdir "user_data"
if not defined MODE if exist "user_data\install_mode.txt" set /p MODE=<"user_data\install_mode.txt"
for /f "tokens=* delims= " %%m in ("%MODE%") do set "MODE=%%m"
if /i "%MODE%"=="full" set "MODE=hybrid"
if /i not "%MODE%"=="online" if /i not "%MODE%"=="offline" set "MODE=hybrid"
>"user_data\install_mode.txt" echo %MODE%
set "WS_MODE=%MODE%"

if exist "update.new.bat" move /y "update.new.bat" "update.bat" >nul
REM keep downloads and temporary files on this drive, not on C:
set "PIP_CACHE_DIR=%CD%\.cache\pip"
set "TEMP=%CD%\.cache\tmp"
set "TMP=%CD%\.cache\tmp"
if not exist "%TEMP%" mkdir "%TEMP%"
set /p APPVER=<VERSION
echo.
echo  Vaanam %APPVER% setup  -  %MODE% installation
echo  Folder: %CD%
echo.

REM ---- 1. find Python 3.10 - 3.13 -------------------------------------
if exist ".venv\Scripts\python.exe" goto :have_venv
set "PY="
if exist "python\python.exe" (
  set "PY="%CD%\python\python.exe""
  goto :make_venv
)
for %%v in (3.12 3.13 3.11 3.10) do (
  if not defined PY (
    py -%%v -c "import sys" >nul 2>&1 && set "PY=py -%%v"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo  Python 3.10-3.13 was not found.
  echo  Run install.bat and let it download a private Python, or install Python 3.12
  echo  from https://www.python.org/downloads/windows/ and run setup.bat again.
  pause & exit /b 1
)
:make_venv
echo  [1/5] Creating private Python environment with %PY% ...
%PY% -m venv .venv
if not exist ".venv\Scripts\python.exe" (
  %PY% -m ensurepip >nul 2>&1
  %PY% -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (echo  Could not create .venv & pause & exit /b 1)

:have_venv
set "VPY=%CD%\.venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip --quiet --disable-pip-version-check

REM ---- 2. PyTorch (GPU build if an NVIDIA card is present) -------------
if "%MODE%"=="online" (
  echo  [2/5] Online only - offline AI ^(PyTorch^) not installed.
  goto :packages
)
set "NEED_TORCH=1"
"%VPY%" -c "import torch" >nul 2>&1 && set "NEED_TORCH=0"
if "%FORCE%"=="1" set "NEED_TORCH=1"
if "%NEED_TORCH%"=="1" (
  set "INDEX=%CPU_INDEX%"
  if "%CPUONLY%"=="0" (
    REM NVIDIA: newest CUDA build for RTX 20-series and newer - compute capability 7 or more, incl. RTX 50 -
    REM the previous build for older cards - GTX 900 and 10-series - or when the driver cannot tell
    where nvidia-smi >nul 2>&1 && (
      set "CAPMAJOR="
      for /f "tokens=1 delims=." %%c in ('nvidia-smi --query-gpu^=compute_cap --format^=csv^,noheader 2^>nul') do echo %%c| findstr /r /x "[0-9][0-9]*" >nul && if not defined CAPMAJOR set "CAPMAJOR=%%c"
      set "INDEX=%CUDA_OLD_INDEX%"
      if defined CAPMAJOR if !CAPMAJOR! GEQ 7 set "INDEX=%CUDA_INDEX%"
      if defined CAPMAJOR (echo        NVIDIA graphics card, compute capability !CAPMAJOR!.x) else (echo        NVIDIA graphics card, model not reported - using the most compatible build)
    )
    if "!INDEX!"=="%CPU_INDEX%" (
      REM Intel Arc graphics / Core Ultra processors with Arc graphics: PyTorch "XPU" build
      powershell -NoProfile -Command "(Get-CimInstance Win32_VideoController).Name" 2>nul | findstr /i /c:"Arc" >nul && set "INDEX=%XPU_INDEX%"
    )
  )
  echo  [2/5] Installing PyTorch from !INDEX! ^(large download, first time only^) ...
  "%VPY%" -m pip install --upgrade torch torchvision --index-url !INDEX! --disable-pip-version-check
  if errorlevel 1 (echo  PyTorch install failed. & pause & exit /b 1)
) else (
  echo  [2/5] PyTorch already installed - skipped.
)

:packages
REM ---- 3. app packages, only when the package lists (or the mode) changed ---
REM (no exclamation marks in Python code here: delayed expansion would eat them)
"%VPY%" -c "import hashlib,os;m=os.environ['WS_MODE'];d=open(r'requirements-core.txt','rb').read()+(b'' if m=='online' else open(r'requirements-offline.txt','rb').read())+(b'online' if m=='online' else b'full');print(hashlib.sha256(d).hexdigest())" >".venv\reqhash.tmp"
set "REQHASH="
set /p REQHASH=<".venv\reqhash.tmp"
if not defined REQHASH set "REQHASH=unknown"
set "OLDHASH="
if exist ".venv\requirements.sha256" set /p OLDHASH=<.venv\requirements.sha256
if "%FORCE%"=="1" set "OLDHASH="
if not "%REQHASH%"=="%OLDHASH%" (
  echo  [3/5] Installing / updating app packages ...
  if not "%MODE%"=="online" (
    "%VPY%" -m pip install --upgrade -r requirements-core.txt -r requirements-offline.txt --disable-pip-version-check
  ) else (
    "%VPY%" -m pip install --upgrade -r requirements-core.txt --disable-pip-version-check
  )
  if errorlevel 1 (echo  ERROR: package install failed - see the messages above. & pause & exit /b 1)
  if not "%REQHASH%"=="unknown" >".venv\requirements.sha256" echo %REQHASH%
) else (
  echo  [3/5] App packages unchanged - skipped.
)

if "%MODE%"=="online" goto :check
REM ---- 3a. optional: MegaDetector V6 (Microsoft PytorchWildlife)
if "%MD6%"=="1" (
  echo        Installing PytorchWildlife for MegaDetector V6 ...
  "%VPY%" -m pip install --upgrade PytorchWildlife --disable-pip-version-check
)

REM ---- 3b. some packages pull in the CPU-only PyTorch: put the GPU build back
if "%CPUONLY%"=="0" (
  where nvidia-smi >nul 2>&1 && (
    "%VPY%" -c "import torch,sys;sys.exit(0 if torch.cuda.is_available() else 1)" >nul 2>&1 || (
      echo        Restoring the NVIDIA GPU build of PyTorch ...
      set "GPUIDX=%CUDA_OLD_INDEX%"
      for /f "tokens=1 delims=." %%c in ('nvidia-smi --query-gpu^=compute_cap --format^=csv^,noheader 2^>nul') do echo %%c| findstr /r /x "[0-9][0-9]*" >nul && if %%c GEQ 7 set "GPUIDX=%CUDA_INDEX%"
      "%VPY%" -m pip install --force-reinstall --no-deps torch torchvision --index-url !GPUIDX! --disable-pip-version-check
    )
  )
)

:check
REM ---- 3c. the packages Vaanam needs must import - otherwise stop with a clear error
"%VPY%" -c "import PySide6, rawpy, PIL, numpy, requests, exifread" >".venv\import-check.txt" 2>&1
if errorlevel 1 (
  type ".venv\import-check.txt"
  echo  ERROR: Vaanam's packages are not installed correctly. Run the installer again.
  del ".venv\requirements.sha256" >nul 2>&1
  pause & exit /b 1
)
if not "%MODE%"=="online" (
  "%VPY%" -c "import torch, bioclip" >".venv\import-check.txt" 2>&1
  if errorlevel 1 (
    type ".venv\import-check.txt"
    echo  ERROR: the offline AI packages ^(PyTorch, BioCLIP^) are not installed correctly. Run the installer again.
    del ".venv\requirements.sha256" >nul 2>&1
    pause & exit /b 1
  )
)
REM ---- 3d. check that the installed packages work together (report only)
"%VPY%" -m pip check >".venv\pip-check.txt" 2>&1
if errorlevel 1 (
  echo        Note: pip reports package conflicts ^(details in .venv\pip-check.txt^).
  echo        Vaanam usually still works; run  setup.bat --force  if something fails to start.
) else (
  echo        Package check: OK
)

REM ---- 4. user data + shortcut -----------------------------------------
REM (0.19.3: each path in brackets - in PowerShell a comma binds tighter than +, so before this the
REM  desktop and Start-menu paths ran together into one bad path and no shortcut was made)
copy /y "config\species_filter_example.txt" "user_data\species_filter_example.txt" >nul
copy /y "config\species_list_example.csv" "user_data\species_list_example.csv" >nul
echo  [4/5] Shortcuts and Windows "Apps" entry ...
set "ICO=%CD%\user_data\branding\logo.ico"
".venv\Scripts\python.exe" -m wildsort make-icon >nul 2>&1
if not exist "%ICO%" set "ICO=%CD%\assets\vaanam.ico"
set "DESK=([Environment]::GetFolderPath('Desktop')+'\Vaanam.lnk'),"
if "%DESKTOP%"=="0" set "DESK="
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$w=New-Object -ComObject WScript.Shell; $sm=[Environment]::GetFolderPath('Programs')+'\Vaanam';" ^
  "New-Item -ItemType Directory -Force $sm | Out-Null;" ^
  "foreach($p in @(%DESK% ($sm+'\Vaanam.lnk'))){" ^
  " $s=$w.CreateShortcut($p); $s.TargetPath='%CD%\.venv\Scripts\pythonw.exe'; $s.Arguments='-m wildsort';" ^
  " $s.WorkingDirectory='%CD%'; $s.Description='Vaanam wildlife RAW sorter'; $s.IconLocation='%ICO%,0'; $s.Save() };" ^
  "$v=$w.CreateShortcut($sm+'\Vaanam Viewer.lnk'); $v.TargetPath='%CD%\.venv\Scripts\pythonw.exe'; $v.Arguments='-m wildsort view';" ^
  " $v.WorkingDirectory='%CD%'; $v.Description='Fast RAW viewer'; $v.IconLocation='%ICO%,0'; $v.Save();" ^
  "$u=$w.CreateShortcut($sm+'\Uninstall Vaanam.lnk'); $u.TargetPath='%CD%\uninstall.bat'; $u.WorkingDirectory='%CD%'; $u.Save()" >nul 2>&1
set "REGKEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Vaanam"
reg add "%REGKEY%" /v DisplayName /d "Vaanam" /f >nul
reg add "%REGKEY%" /v DisplayVersion /d "%APPVER%" /f >nul
reg add "%REGKEY%" /v Publisher /d "Vaanam" /f >nul
reg add "%REGKEY%" /v InstallLocation /d "%CD%" /f >nul
reg add "%REGKEY%" /v UninstallString /d "\"%CD%\uninstall.bat\"" /f >nul
reg add "%REGKEY%" /v DisplayIcon /d "%ICO%" /f >nul
reg add "%REGKEY%" /v NoModify /t REG_DWORD /d 1 /f >nul
reg add "%REGKEY%" /v NoRepair /t REG_DWORD /d 1 /f >nul
REM earlier names (WildSort before 0.13, Vanam 0.13-0.15): if this folder was that installation, remove
REM its old Apps entry and shortcuts so only Vaanam is listed
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "foreach($n in 'WildSort','Vanam'){ $k='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\'+$n;" ^
  " if((Test-Path $k) -and ((Get-ItemProperty $k).InstallLocation -eq '%CD%')){" ^
  "  Remove-Item $k -Recurse -Force;" ^
  "  Remove-Item -Force -ErrorAction SilentlyContinue ([Environment]::GetFolderPath('Desktop')+'\'+$n+'.lnk');" ^
  "  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue ([Environment]::GetFolderPath('Programs')+'\'+$n) } }" >nul 2>&1

REM ---- 5. offline AI models (once) -------------------------------------
if "%MODE%"=="online" (
  echo  [5/5] Online only - no offline AI models. Add them any time: in Vaanam, Recognition ^>
  echo        "Install offline AI", or run  setup.bat --add-offline
  goto :done
)
if exist "user_data\models\.ready-0.2" (
  echo  [5/5] Offline AI models already downloaded - skipped.
  goto :done
)
echo.
echo  [5/5] Offline AI models + MegaDetector ^(about 5 GB the first time; only MegaDetector
echo        ^(~300 MB^) if you already have the 0.1 models^).
if "%MODELS%"=="yes" goto :get_models
if "%MODELS%"=="no" (
  echo        Skipped. They will download the first time you use the offline AI.
  goto :done
)
choice /c YN /m "       Download them now"
if errorlevel 2 (
  echo        Skipped. They will download the first time you use Offline or Hybrid.
  goto :done
)

:get_models
"%VPY%" -m wildsort prepare
if errorlevel 1 (
  echo  ERROR: the offline AI models could not be downloaded ^(see above^). Vaanam is installed; the models
  echo         download the first time you identify photos, or run the installer again.
  pause & exit /b 1
)

:done
"%VPY%" -m wildsort version >".venv\installed_version.txt"
echo.
echo  Done. Start Vaanam from the Start menu or the desktop shortcut ^(or with Vaanam.bat^).
echo.
if "%QUIET%"=="0" pause
exit /b 0
endlocal
