@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe control.py %*
if errorlevel 1 pause
