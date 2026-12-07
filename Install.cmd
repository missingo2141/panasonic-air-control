@echo off
cd /d "%~dp0"
py -3.12 --version >nul 2>&1
if errorlevel 1 (
 echo Install Python 3.12 from https://www.python.org/downloads/windows/ then run this again.
 pause
 exit /b 1
)
py -3.12 -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Shortcuts.ps1"
if errorlevel 1 goto fail
echo Installed. Use Panasonic Air Control on your desktop.
pause
exit /b 0
:fail
echo Installation failed. Please copy the error above.
pause
exit /b 1
